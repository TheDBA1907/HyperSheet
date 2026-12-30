"""Kolon isimleri ilk satırda değilse: tahmin, kullanıcının seçimi ve aktarma."""
import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import import_service as svc
from app.storage.hyperfile import HyperFile

REPORT = [["5 Yıllık Yönetici Özeti"], ["2022-2026, bin TL"], [], ["Hazırlayan:", "Finans"],
          ["Kalem", "Yıl", "Satış", "Oran"], ["A", 2022, 100, 0.05], ["B", 2022, 250, 0.1], ["A", 2023, 300, 0.2]]


def xlsx(path, rows, fmt=None):
    wb = Workbook()
    for r, row in enumerate(rows, start=1):
        for c, v in enumerate(row, start=1):
            cell = wb.active.cell(r, c, v)
            if isinstance(v, float) and fmt:
                cell.number_format = fmt
    wb.save(path)
    return path


def test_names_below_a_title_are_found_and_imported(tmp_path):
    path = xlsx(tmp_path / "a.xlsx", REPORT, "0.0%")
    p = svc.preview(path)
    assert p["header_row"] == 5
    assert [(c["name"], c["role"], c["type"]) for c in p["columns"]] == [
        ("Kalem", "dimension", "text"), ("Yıl", "dimension", "number"), ("Satış", "measure", "number"), ("Oran", "measure", "percent")]
    assert [r["row"] for r in p["top_rows"]] == [1, 2, 4, 5, 6, 7, 8]
    assert p["top_rows"][3] == {"row": 5, "text": "Kalem · Yıl · Satış · Oran"}
    svc.import_to_hyper(path, tmp_path / "a.hyper", {c["name"]: c["role"] for c in p["columns"]}, header_row=5)
    with HyperFile.open(tmp_path / "a.hyper") as f:
        assert f.members("Kalem") == ["A", "B"]         # nothing from the title rows
        assert f.pivot(rows=["Kalem"], filters={"Measures": ["Satış"]})["values"] == [[400], [250]]


@pytest.mark.parametrize("rows, expected", [
    ([["Şehir", "Satış"], ["Van", 1], ["Muş", 2]], 1),
    ([[], [], ["Şehir", "Satış"], ["Van", 1], ["Muş", 2]], 3),
    ([["Rapor"], ["Kalem", 2022, 2023], ["Kira", 5, 6], ["Su", 7, 8]], 2),          # years as names
    ([["Not", "x"], ["a", 1, 2, 3], ["b", 1, 2, 3], ["c", 1, 2, 3]], 1),            # no row of names: as before
    ([["Şehir", None, "Satış"], ["Van", "x", 1], ["Muş", "y", 2]], 1),              # one name is missing
    ([["Ad"], ["Ali"], ["Veli"]], 1),
    ([["Rapor"], ["a", "b"]], 1),                                                    # nothing below it
])
def test_guess(tmp_path, rows, expected):
    assert svc.preview(xlsx(tmp_path / "a.xlsx", rows))["header_row"] == expected


def test_an_empty_sheet(tmp_path):
    p = svc.preview(xlsx(tmp_path / "a.xlsx", []))
    assert p["header_row"] is None and p["top_rows"] == [] and p["columns"] == []


@pytest.mark.parametrize("sep, comma", [(";", True), (",", False)])
def test_csv_with_a_title_above(tmp_path, sep, comma):
    path = tmp_path / "a.csv"
    lines = ["Satış raporu", "", sep.join(["Şehir", "Tutar"]), sep.join(["Van", "1234,5" if comma else "1234.5"]), sep.join(["Muş", "10"])]
    path.write_text("\n".join(lines), encoding="utf-8")
    p = svc.preview(path)
    assert p["header_row"] == 3 and [c["name"] for c in p["columns"]] == ["Şehir", "Tutar"]
    svc.import_to_hyper(path, tmp_path / "a.hyper", {"Şehir": "dimension", "Tutar": "measure"}, header_row=3)
    with HyperFile.open(tmp_path / "a.hyper") as f:
        assert f.pivot(rows=["Şehir"])["values"] == [[1234.5], [10]]


def test_the_user_picks_another_row(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "w")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "u")
    client = TestClient(create_local_app())
    rows = [["Bölge", "Tutar"], ["Eski", 1], ["Şehir", "Ciro"], ["Van", 10], ["Muş", 20]]
    buf = io.BytesIO(xlsx(tmp_path / "a.xlsx", rows).read_bytes())
    p = client.post("/api/v1/hyper/import/preview", files={"file": ("a.xlsx", buf)}).json()
    assert p["header_row"] == 1
    again = {"upload_id": p["upload_id"], "sheet": p["sheet"]}
    q = client.post("/api/v1/hyper/import/preview", data={**again, "header_row": 3}).json()
    assert q["header_row"] == 3 and [c["name"] for c in q["columns"]] == ["Şehir", "Ciro"]
    done = client.post("/api/v1/hyper/import/commit", json={
        **again, "name": "a", "header_row": 3,
        "columns": [{"name": "Şehir", "role": "dimension"}, {"name": "Ciro", "role": "measure"}]})
    assert done.status_code == 200, done.text
    table = client.post("/api/v1/hyper/files/a/pivot", json={"rows": ["Şehir"], "columns": ["Measures"]}).json()
    assert table["row_headers"] == [["Van"], ["Muş"]] and table["grand_total"]["values"] == [[30]]
