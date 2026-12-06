"""Takvim (1990-2040) ve 'Link to calendar': Ocak … Aralık + yil -> tarih."""
import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import xray_import
from app.storage import datelevels
from app.storage.hyperfile import HyperFile, HyperFileError
from tests.test_excel_xray import messy_workbook, save


def test_calendar_counts():
    c = {x["level"]: x["count"] for x in datelevels.calendar_counts()}
    assert c["Year"] == 51 and c["Month"] == 612 and c["Date"] == 18628


def test_month_parsing():
    assert datelevels.month_of("Ocak") == (None, 1)
    assert datelevels.month_of("AĞUSTOS") == (None, 8)
    assert datelevels.month_of("Aralık 2025") == (2025, 12)
    assert datelevels.month_of("2026-03") == (2026, 3)
    assert datelevels.month_of("03.2026") == (2026, 3)
    assert datelevels.month_of("Mar") == (None, 3)
    assert datelevels.month_of("Yıllık") is None
    with pytest.raises(ValueError):
        datelevels.month_links(["Ocak", "Şubat"], None)          # yil yok
    with pytest.raises(ValueError):
        datelevels.month_links(["Ocak", "Toplam"], 2026)         # ay olmayan eleman
    with pytest.raises(ValueError):
        datelevels.month_links(["Ocak"], 1985)                   # takvimin disi


def test_link_budget_months(tmp_path):
    src = save(messy_workbook(), tmp_path / "b.xlsx")
    out = tmp_path / "b.hyper"
    xray_import.import_grid(src, out, "Bölge")
    with HyperFile.open(out) as f:
        assert f.calendar_candidates() == ["Ay"] and f.date_dimensions() == []
        before = f.pivot(rows=["Kalem"], columns=["Bölge"])
        links = f.link_to_calendar("Ay", 2026)
        assert links["Ocak"] == "2026-01-01" and links["Aralık"] == "2026-12-01"
        assert f.date_dimensions() == ["Ay"] and f.date_grain("Ay") == "Month"
        assert [lv["level"] for lv in f.date_levels("Ay")] == ["Year", "Half", "Quarter", "Month"]
        assert f.members("Ay")[0] == "2026-01-01"
        # toplamlar degismez; ceyrege gore toplanir
        assert f.pivot(rows=["Kalem"], columns=["Bölge"]) == before
        q = f.pivot(rows=["Kalem"], columns=["Ay › Quarter"], filters={"Bölge": ["Marmara"]})
        assert q["column_headers"] == [["2026 Q1"], ["2026 Q2"], ["2026 Q3"], ["2026 Q4"]]
        gelir = dict(zip([h[0] for h in q["row_headers"]], q["values"]))["Gelir"]
        assert gelir[0] == pytest.approx(sum(1000 + 10 * m for m in range(3)))
        # layout: 'Ay' filtresi Month seviyesine tasindi
        import json
        layout = json.loads(f.get_meta("layout"))
        assert "Ay" not in layout["filterDims"] and "Ay › Month" in layout["filterDims"]
        with pytest.raises(HyperFileError):
            f.link_to_calendar("Bölge", 2026)


def test_api(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path)
    src = save(messy_workbook(), tmp_path / "b.xlsx")
    xray_import.import_grid(src, tmp_path / "b.hyper", "Bölge")
    c = TestClient(create_local_app())
    assert c.get("/api/v1/hyper/calendar").json()["start"] == "1990-01-01"
    assert c.get("/api/v1/hyper/files/b/model").json()["calendar_candidates"] == ["Ay"]
    r = c.post("/api/v1/hyper/files/b/dimensions/Ay/link-calendar", json={"year": 2026})
    assert r.status_code == 200 and r.json()["linked"] == 12
    m = c.get("/api/v1/hyper/files/b/model").json()
    assert m["calendar_candidates"] == [] and m["date_dimensions"][0]["grain"] == "Month"
    bad = c.post("/api/v1/hyper/files/b/dimensions/Bölge/link-calendar", json={"year": 2026})
    assert bad.status_code == 400


def test_period_parsing():
    assert datelevels.period_of("2026 Q1") == ("Quarter", 2026, 1)
    assert datelevels.period_of("Q3 2025") == ("Quarter", 2025, 3)
    assert datelevels.period_of("2026 H2") == ("Half", 2026, 2)
    assert datelevels.period_of("2026 H3") is None
    assert datelevels.period_of("Ocak 2026") == ("Month", 2026, 1)
    links, grain = datelevels.period_links(["2026 Q1", "2026 Q2"], None)
    assert grain == "Quarter" and links["2026 Q2"] == "2026-04-01"
    with pytest.raises(ValueError):
        datelevels.period_links(["2026 Q1", "Ocak 2026"], None)        # karisik


def _workbench_model(c, rows, column_dimension):
    p = c.post("/api/v1/hyper/import/workbench", json={"name": "Plan", "rows": rows}).json()
    assert c.post("/api/v1/hyper/import/xray", json={"upload_id": p["upload_id"]}).status_code == 200
    r = c.post("/api/v1/hyper/import/xray/commit", json={
        "upload_id": p["upload_id"], "name": "Plan", "column_dimension": column_dimension})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "w")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "u")
    return TestClient(create_local_app())


def test_workbench_months_from_calendar_link_by_themselves(client):
    months = ["Ocak 2026", "Şubat 2026", "Mart 2026", "Nisan 2026"]
    rows = [["Kalem"] + months, ["Gelir", "100", "200", "300", "400"], ["Gider", "50", "60", "70", "80"]]
    out = _workbench_model(client, rows, "ay")
    assert out["calendar_linked"] == ["Ay"]
    m = client.get("/api/v1/hyper/files/Plan/model").json()
    assert m["date_dimensions"][0]["grain"] == "Month"
    p = client.post("/api/v1/hyper/files/Plan/pivot", json={"rows": ["Kalem"], "columns": ["Ay › Quarter"]}).json()
    assert p["column_headers"] == [["2026 Q1"], ["2026 Q2"]]
    gelir = dict(zip([h[0] for h in p["row_headers"]], p["values"]))["Gelir"]
    assert gelir == [600, 400]


def test_workbench_quarters_link_as_quarters(client):
    rows = [["Kalem", "2026 Q1", "2026 Q2", "2026 Q3"], ["Gelir", "10", "20", "30"]]
    out = _workbench_model(client, rows, "Çeyrek")
    assert out["calendar_linked"] == ["Çeyrek"]
    m = client.get("/api/v1/hyper/files/Plan/model").json()
    dd = m["date_dimensions"][0]
    assert dd["grain"] == "Quarter" and [lv["level"] for lv in dd["levels"]] == ["Year", "Half", "Quarter"]


def test_months_without_year_wait_for_link(client):
    rows = [["Kalem", "Ocak", "Şubat"], ["Gelir", "1", "2"]]
    out = _workbench_model(client, rows, "Ay")
    assert out["calendar_linked"] == []
    assert client.get("/api/v1/hyper/files/Plan/model").json()["calendar_candidates"] == ["Ay"]


def test_xray_asks_year_and_links(client, tmp_path):
    from tests.test_excel_xray import messy_workbook, save
    src = save(messy_workbook(), tmp_path / "Bütçe 2025.xlsx")
    with open(src, "rb") as fh:
        up = client.post("/api/v1/hyper/import/preview", files={"file": ("Bütçe 2025.xlsx", fh)}).json()
    x = client.post("/api/v1/hyper/import/xray", json={"upload_id": up["upload_id"]}).json()
    grid = [m for m in x["models"] if m["kind"] == "grid"][0]
    assert grid["calendar"] == {"needs_year": True, "year": 2025}
    r = client.post("/api/v1/hyper/import/xray/commit", json={
        "upload_id": up["upload_id"], "name": "B", "column_dimension": "Bölge", "year": 2025}).json()
    assert r["calendar_linked"] == ["Ay"]
    m = client.get("/api/v1/hyper/files/B/model").json()
    assert m["date_dimensions"][0]["name"] == "Ay" and m["date_dimensions"][0]["grain"] == "Month"
