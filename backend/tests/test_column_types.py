"""Import Data File: a type for each column, and how each measure totals."""
import json

import pytest
from openpyxl import Workbook, load_workbook

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import import_service as svc
from app.storage.hyperfile import HyperFile
from fastapi.testclient import TestClient


def make_xlsx(path, rows, formats=None):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    for col, fmt in (formats or {}).items():
        for cell in ws[col][1:]:
            cell.number_format = fmt
    wb.save(path)
    return path


def load(path, target, **change):
    """Import with the guesses, as the window does; change = {column: {"role" | "type" | "total": ...}}"""
    cols = {c["name"]: {**c, **change.get(c["name"], {})} for c in svc.preview(path)["columns"]}
    stats = svc.import_to_hyper(
        path, target, {n: c["role"] for n, c in cols.items()},
        types={n: c["type"] for n, c in cols.items()},
        totals={n: c["total"] for n, c in cols.items() if c["role"] == "measure"})
    return stats, HyperFile.open(target)


# The numbers of the real case: three channels with 7.92 each showed 23.75 in the group row
SALES = [["Yıl", "Kanal", "Net Satış", "Brüt Kâr", "Brüt Marj %", "Birim Fiyat"],
         [2022, "Bayi", 1000, 100, 10, 5], [2022, "Online", 3000, 150, 5, 7], [2023, "Bayi", 500, 50, 10, 9]]


def test_types_are_guessed(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx",
                  [["Müşteri", "Bölge", "Gün", "Tutar", "Fiyat (TL)", "İskonto", "Adet"],
                   [123, "Ege", "03.04.2026", 10.5, 4, 0.08, 3]],
                  {"A": "00000", "D": "[$€-2] #,##0.00", "F": "0.0%"})
    cols = {c["name"]: c for c in svc.preview(p)["columns"]}
    assert {n: (c["role"], c["type"], c["total"]) for n, c in cols.items()} == {
        "Müşteri": ("dimension", "text", "sum"), "Bölge": ("dimension", "text", "sum"),
        "Gün": ("dimension", "date", "sum"), "Tutar": ("measure", "currency", "sum"),
        "Fiyat (TL)": ("measure", "currency", "sum"), "İskonto": ("measure", "percent", "average"),
        "Adet": ("measure", "number", "sum")}
    assert cols["Müşteri"]["samples"] == ["00123"]
    assert cols["Tutar"]["samples"] == ["€10.5"]
    assert cols["İskonto"]["samples"] == ["8%"]
    assert cols["Gün"]["samples_by_type"]["text"] == ["03.04.2026"]


def test_text_keeps_codes(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Kod", "Adet"], [123, 1], [7, 2]], {"A": "00000"})
    with load(p, tmp_path / "a.hyper")[1] as f:
        assert f.members("Kod") == ["00123", "00007"]
    c = tmp_path / "b.csv"
    c.write_text("Sürüm,Adet\n1.10,1\n1.1,2\n", encoding="utf-8")
    with load(c, tmp_path / "b.hyper", Sürüm={"role": "dimension", "type": "text"})[1] as f:
        assert f.members("Sürüm") == ["1.10", "1.1"]


def test_date_is_day_first_unless_the_column_proves_otherwise(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Gün", "US", "Adet"], ["03.04.2026", "03/04/2026", 1],
                                        ["25.04.2026", "03/25/2026", 1]])
    with load(p, tmp_path / "a.hyper")[1] as f:
        assert f.members("Gün") == ["2026-04-03", "2026-04-25"]
        assert f.members("US") == ["2026-03-04", "2026-03-25"]


def test_day_and_month_without_a_year_stay_as_written(tmp_path):
    c = tmp_path / "a.csv"
    c.write_text("Gün,Adet\n13.04,1\n03.04,2\n", encoding="utf-8")
    stats, f = load(c, tmp_path / "a.hyper", Gün={"role": "dimension", "type": "date"})
    with f:
        assert f.members("Gün") == ["13.04", "03.04"]
    assert stats["unread_dates"] == 2


def test_sum_average_and_no_total(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", SALES)
    with load(p, tmp_path / "a.hyper", **{"Birim Fiyat": {"total": "none"}})[1] as f:
        f.set_formula("Measures", "Marj", "Brüt Kâr / Net Satış")
        f.set_formula("Measures", "Zam", "Birim Fiyat + 1")
        out = f.pivot(rows=["Yıl", "Kanal"], columns=["Measures"])
        names = [h[0] for h in out["column_headers"]]
        y2022, y2023 = (dict(zip(names, v)) for v in out["row_subtotals"][0]["values"])
        assert y2022 == {"Net Satış": 4000, "Brüt Kâr": 250, "Brüt Marj %": 7.5, "Birim Fiyat": None,
                         "Marj": 0.0625, "Zam": None}
        assert (y2023["Brüt Marj %"], y2023["Birim Fiyat"], y2023["Zam"]) == (10, 9, 10)
        assert out["values"][1][names.index("Birim Fiyat")] == 7        # the cells themselves are shown
        # the measure only in Filters, and not placed at all
        assert f.pivot(rows=["Yıl"], filters={"Measures": ["Brüt Marj %"]})["values"] == [[7.5], [10]]
        assert f.pivot(rows=["Yıl"], filters={"Measures": ["Net Satış"]})["values"] == [[4000], [500]]
        assert f.pivot(rows=["Yıl"], filters={"Measures": ["Zam"]})["values"] == [[None], [10]]
        f.rename_member("Measures", "Brüt Marj %", "Marj %")
        assert f.totals() == {"Marj %": "average", "Birim Fiyat": "none"}


def test_average_is_of_the_file_rows_also_after_undo(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Bölge", "Ürün", "Oran %"], ["Ege", "A", 10], ["Ege", "A", 20],
                                        ["Ege", "A", 30], ["Ege", "B", 40]])
    with load(p, tmp_path / "a.hyper")[1] as f:
        cell = {"Bölge": "Ege", "Ürün": "A", "Measures": "Oran %"}

        def total():
            return f.pivot(rows=["Bölge"], columns=["Measures"])["values"]
        assert f.get_cell(cell) == 20 and total() == [[25]]     # (10+20+30+40)/4, not (20+40)/2
        f.set_cell(cell, None)
        assert f.get_cell(cell) is None and total() == [[40]]
        f.set_cell(cell, 20)
        assert total() == [[25]]


def test_no_total_with_different_values_for_one_cell(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Bölge", "Fiyat"], ["Ege", 5], ["Ege", 6], ["Van", 7], ["Van", 7]])
    stats, f = load(p, tmp_path / "a.hyper", Fiyat={"total": "none"})
    with f:
        assert f.pivot(rows=["Bölge"], columns=["Measures"])["values"] == [[None], [7]]
    assert stats["no_total_conflicts"] == 1


def test_shown_as_percent_and_currency_without_changing_the_value(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", [["Bölge", "Marj %", "İndirim", "Tutar", "Fiyat"], ["Ege", 7.92, 0.05, 1.5, 2]],
                  {"C": "0.0%", "D": '#,##0.00 "₺"', "E": '"$"#,##0'})
    with load(p, tmp_path / "a.hyper")[1] as f:
        assert json.loads(f.get_meta("formats"))["numbers"]["Measures"] == {
            "Marj %": "pctv", "İndirim": "pct1", "Tutar": "try2", "Fiyat": "usd"}
        assert f.pivot(rows=["Bölge"], columns=["Measures"])["values"] == [[7.92, 0.05, 1.5, 2]]
    c = tmp_path / "b.csv"
    c.write_text("Bölge;Tutar\nEge;₺1.234,50\n", encoding="utf-8")
    with load(c, tmp_path / "b.hyper")[1] as f:
        assert json.loads(f.get_meta("formats"))["numbers"]["Measures"] == {"Tutar": "try2"}


def test_wrong_type_for_the_role(tmp_path):
    p = make_xlsx(tmp_path / "a.xlsx", SALES)
    with pytest.raises(svc.ExcelImportError, match="tip"):
        svc.import_to_hyper(p, tmp_path / "a.hyper", {"Net Satış": "measure"}, types={"Net Satış": "date"})


def test_window_to_export(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "w")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "u")
    client = TestClient(create_local_app())
    data = make_xlsx(tmp_path / "a.xlsx", SALES).read_bytes()
    p = client.post("/api/v1/hyper/import/preview", files={"file": ("a.xlsx", data)}).json()
    r = client.post("/api/v1/hyper/import/commit", json={
        "upload_id": p["upload_id"], "sheet": p["sheet"], "name": "t",
        "columns": [{k: c[k] for k in ("name", "role", "type", "total")} for c in p["columns"]]})
    assert r.status_code == 200, r.text
    model = client.get("/api/v1/hyper/files/t/model").json()
    assert model["totals"] == {"Brüt Marj %": "average"}
    assert client.put("/api/v1/hyper/files/t/formats", json=model["formats"]).status_code == 200
    x = client.post("/api/v1/hyper/files/t/export", json={"rows": ["Yıl"], "columns": ["Measures"]})
    (tmp_path / "x.xlsx").write_bytes(x.content)
    cells = [c for ws in load_workbook(tmp_path / "x.xlsx") for row in ws.iter_rows() for c in row]
    assert any(c.value == 7.5 and c.number_format == '0.00"%"' for c in cells)
