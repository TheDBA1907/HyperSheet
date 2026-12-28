"""Workbench: no row and no digit is lost between the sheet and the file made from it."""
import datetime as dt
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import workbench
from app.services.import_service import read_sheet

LONG = "12345678901234567890"

HEADERS = ["Hesap No", "2026", "Kalem", "Tarih", "Tutar", "Oran", "Not"]
ROWS = [
    [LONG, "00123", "120.001", dt.date(2026, 4, 3), D("1234.56"), D("0.125"), "=A1+1"],
    ["00123", "1.234,56", "1,5", dt.datetime(2026, 4, 3, 14, 30), D("1234"), D("1.234"), "%18"],
    ["TR33 0006 1005 1978 6457 8413 26", "IŞIK", "ışık", dt.datetime(2026, 4, 3, 14, 30, 5), None, D("-0.5"), "₺5"],
    ["5", "(5)", "1e5", dt.date(1850, 1, 2), D("100.00"), D("1234567890.12345"), "iki\nsatır"],
]


def excel_values(path):
    """Values as saved in the file, numbers as Decimal, dates by their own format."""
    ws = load_workbook(path).worksheets[0]
    out = []
    for row in ws.iter_rows():
        line = []
        for c in row:
            v = c.value
            if isinstance(v, (int, float)):
                v = D(repr(v))
            elif isinstance(v, dt.datetime) and "hh" not in c.number_format:
                v = v.date()
            line.append(v)
        out.append(line)
    return out


def test_cells_say_exactly_what_the_table_says():
    cells, formats = workbench.cells_from_table(HEADERS, ROWS)
    assert all(isinstance(v, str) for row in cells for v in row)
    assert workbench.table_from_cells(cells, formats) == [HEADERS, *ROWS]
    assert cells[1][:5] == [LONG, "00123", "120.001", "03.04.2026", "1234,56"]
    assert formats["1,6"] == "text"         # =A1+1 in a CSV is a text, never a formula
    assert formats["1,2"] == "text" and formats["1,3"] == "date" and formats["1,4"] == "dec2"


def test_saved_file_equals_the_table(tmp_path):
    cells, formats = workbench.cells_from_table(HEADERS, ROWS)
    workbench.write_xlsx(cells, tmp_path / "t.xlsx", "T", formats)
    expected = [HEADERS, *[list(r) for r in ROWS]]
    expected[4][3] = "02.01.1850"       # Excel has no dates before 1900: kept as text
    assert excel_values(tmp_path / "t.xlsx") == expected
    assert load_workbook(tmp_path / "t.xlsx")["T"]["G2"].data_type == "s"       # not "f" (formula)


def test_more_than_5000_rows_and_200_columns(tmp_path):
    rows = [["Sıra", "Tutar"], *[[str(i), f"{i},25"] for i in range(1, 12_001)]]
    assert workbench.write_xlsx(rows, tmp_path / "r.xlsx") == (12_001, 2)
    _, _, _, back = read_sheet(tmp_path / "r.xlsx")
    assert len(back) == 12_000 and back[-1] == [12_000, 12_000.25]
    assert workbench.write_xlsx([[f"S{i}" for i in range(300)]], tmp_path / "c.xlsx") == (1, 300)


def test_too_big_is_refused_not_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(workbench, "MAX_ROWS", 2)
    with pytest.raises(ValueError, match="3 rows"):
        workbench.write_xlsx([["a"], ["b"], ["c"]], tmp_path / "x.xlsx")


def test_typed_codes_keep_their_digits():
    assert workbench.cell_value(LONG) == LONG and workbench.cell_value("00123") == "00123"
    assert workbench.cell_value("1.234.567.890,12") == 1234567890.12
    assert workbench.cell_value("1000000000000000000000") == 10**21     # every digit is still there


def test_amount_with_too_many_digits_is_refused(tmp_path):
    with pytest.raises(ValueError, match="B2"):
        workbench.write_xlsx([["a", "b"], ["x", "12.345.678.901.234.567,89"]], tmp_path / "x.xlsx")


def test_make_a_model_keeps_codes_dates_and_totals(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    client = TestClient(create_local_app())
    cells, formats = workbench.cells_from_table(
        ["Referans", "Kalem Kodu", "Tarih", "Tutar"],
        [[LONG, "120.001", dt.date(2026, 4, 3), D("1234.56")], ["00123", "120.002", dt.date(2026, 5, 3), D("100")]])
    prev = client.post("/api/v1/hyper/import/workbench", json={"name": "T", "rows": cells, "formats": formats}).json()
    roles = [{"name": c["name"], "role": c["role"]} for c in prev["columns"]]
    assert [c["role"] for c in roles] == ["dimension", "dimension", "dimension", "measure"]
    r = client.post("/api/v1/hyper/import/commit", json={"upload_id": prev["upload_id"], "name": "T", "columns": roles})
    assert r.status_code == 200, r.text
    members = {d["name"]: d["members"] for d in client.get("/api/v1/hyper/files/T/model").json()["dimensions"]}
    assert set(members["Referans"]) == {LONG, "00123"} and set(members["Kalem Kodu"]) == {"120.001", "120.002"}
    assert set(members["Tarih"]) == {"2026-04-03", "2026-05-03"}
