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
