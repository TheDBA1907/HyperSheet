"""Untangle Data from upload to Workbench sheet, with the demo file (samples/untangle_demo.csv)."""
import datetime as dt
from decimal import Decimal as D
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import untangle_view, workbench
from app.services.untangle import clean_csv
from tests.test_untangle import EXAMPLE, EXAMPLE_ANSWERS
from tests.test_workbench_exact import excel_values

DEMO = Path(__file__).resolve().parents[2] / "samples" / "untangle_demo.csv"
ACCEPT = {"total_difference:7:Tutar:-100.00": "accept"}
API = "/api/v1/hyper/untangle"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    return TestClient(create_local_app())


def upload(client, data=None, name="untangle_demo.csv"):
    r = client.post(API, files={"file": (name, DEMO.read_bytes() if data is None else data)})
    assert r.status_code == 200, r.text
    return r.json()


def test_demo_file_is_the_example():
    assert DEMO.read_text(encoding="utf-8") == EXAMPLE


def test_one_question_at_a_time_to_the_sheet(client, tmp_path):
    s = upload(client)
    assert (s["file"], s["rows"], s["remaining"], s["ready"]) == ("untangle_demo.csv", 6, 5, False)
    all_answers, given = {**EXAMPLE_ANSWERS, **ACCEPT}, {}
    while s["question"]:
        q = s["question"]
        assert any(r["affected"] for r in q["rows"]) and q["options"]
        given[q["id"]] = all_answers[q["id"]]
        s = client.post(f"{API}/{s['upload_id']}", json={"answers": given, "sha256": s["sha256"]}).json()
    assert list(given)[-1] == list(ACCEPT)[0] and s["ready"] and "sheet" not in s

    s = client.post(f"{API}/{s['upload_id']}", json={"answers": given, "sha256": s["sha256"], "sheet": True}).json()
    clean = clean_csv(DEMO, all_answers, s["sha256"])
    table = [clean.headers, *clean.rows]
    cells, formats = s["sheet"]["cells"], s["sheet"]["formats"]
    assert workbench.table_from_cells(cells, formats) == table          # the sheet
    workbench.write_xlsx(cells, tmp_path / "s.xlsx", "s", formats)
    assert excel_values(tmp_path / "s.xlsx") == table                   # saved and read back
    assert table[1] == ["12345678901234567890", "IŞIK", "120.001", dt.date(2026, 4, 3), D("1234.56")]

    rep = s["report"]
    assert rep["rows"] == {"before": 6, "after": 4, "blank_removed": 1, "total_rows_removed": 1}
    assert rep["totals"][0]["before"] == "5.037,12" and rep["totals"][0]["after"] == "2.568,56"
    check = rep["total_rows"][0]["columns"][0]
    assert check["difference"] == "-100,00" and "6. satır" in check["cause"]

    assert client.delete(f"{API}/{s['upload_id']}").status_code == 200
    assert not list((tmp_path / "uploads").iterdir())


def test_rows_beside_the_question(client):
    s = upload(client, "Ad;Tutar\n".encode() + b"A;1\n" * 10 + b"Toplam;10\n")
    rows = s["question"]["rows"]
    assert [r["line"] for r in rows] == [7, 8, 9, 10, 11, 12] and [r["affected"] for r in rows] == [False] * 5 + [True]
    s = upload(client, "Tarih\n".encode() + b"03.04.2026\n" * 80)
    assert len(s["question"]["rows"]) == 50 and s["question"]["more"] == 30


def test_refused(client):
    assert client.post(API, files={"file": ("a.xlsx", b"PK")}).status_code == 400
    assert client.post(API, files={"file": ("a.csv", b"")}).status_code == 400
    s = upload(client)
    url = f"{API}/{s['upload_id']}"
    assert client.post(url, json={"sha256": s["sha256"], "sheet": True}).status_code == 400      # questions are open
    assert client.post(url, json={"answers": {"x": "y"}, "sha256": s["sha256"]}).status_code == 400


def test_a_cell_that_would_change_stops_the_sheet(monkeypatch):
    monkeypatch.setattr(workbench, "_typed", lambda value: ("1", None))
    with pytest.raises(untangle_view.UntangleError):
        untangle_view.step(DEMO, "x.csv", {**EXAMPLE_ANSWERS, **ACCEPT}, clean_csv(DEMO).report["sha256"], sheet=True)
