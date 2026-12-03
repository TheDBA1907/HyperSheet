"""Tarih hiyerarsisi: Year > Half > Quarter > Month > Week > Date (saklanmaz, tarihlerden cikar)."""
import datetime as dt

import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import import_service
from app.storage import datelevels
from app.storage.hyperfile import HyperFile

DATES = ["2025-12-30", "2026-01-02", "2026-01-05", "2026-02-27", "2026-04-01", "2026-07-15"]


def _rows(p):
    return {tuple(h): v for h, v in zip(p["row_headers"], p["values"])}


@pytest.fixture
def book(tmp_path):
    f = HyperFile.create(tmp_path / "s.hyper")
    f.add_dimension("Tarih", DATES)
    f.add_dimension("Ürün", ["Laptop", "Mouse"])
    f.add_dimension("Ölçü", ["Adet", "Tutar"])
    for i, d in enumerate(DATES, start=1):
        f.set_cells([({"Tarih": d, "Ürün": "Laptop", "Ölçü": "Adet"}, i),
                     ({"Tarih": d, "Ürün": "Laptop", "Ölçü": "Tutar"}, i * 100),
                     ({"Tarih": d, "Ürün": "Mouse", "Ölçü": "Adet"}, 10)])
    f.set_formula("Ölçü", "Ortalama", "Tutar / Adet")
    yield f
    try:
        f.close()
    except Exception:
        pass   # test closed it already


def test_labels():
    d = dt.date(2026, 2, 27)
    assert [datelevels.key_label(d, lv)[1] for lv in datelevels.LEVELS] == \
        ["2026", "2026 H1", "2026 Q1", "Şubat 2026", "2026 W09"]
    assert datelevels.key_label(dt.date(2025, 12, 30), "Week")[1] == "2026 W01"   # ISO hafta
    assert datelevels.is_date_dimension(DATES) and not datelevels.is_date_dimension(["Ocak"])
    assert datelevels.is_date_dimension(DATES + ["(Boş)"]) and not datelevels.is_date_dimension(["(Boş)"])
    ordered, _ = datelevels.level_members([(1, "2026-03-01"), (2, "(Boş)"), (3, "2025-01-01")], "Year")
    assert [label for _, label in ordered] == ["2025", "2026", "(Boş)"]


def test_text_dates_become_iso():
    assert import_service.to_member("02.01.2026") == "2026-01-02"
    assert import_service.to_member("2/1/2026") == "2026-01-02"
    assert import_service.to_member("31.02.2026") == "31.02.2026"


def test_levels_in_pivot(book):
    assert book.date_dimensions() == ["Tarih"]
    assert book.axis_members("Tarih › Quarter") == ["2025 Q4", "2026 Q1", "2026 Q2", "2026 Q3"]
    p = book.pivot(rows=["Tarih › Year"], columns=["Ölçü"], filters={"Ürün": "Laptop"})
    assert _rows(p)[("2026",)][:2] == [2 + 3 + 4 + 5 + 6, (2 + 3 + 4 + 5 + 6) * 100]
    h = _rows(book.pivot(rows=["Tarih › Half"], columns=["Ürün"], filters={"Ölçü": "Adet"}))
    assert h[("2026 H1",)] == [2 + 3 + 4 + 5, 40] and h[("2026 H2",)] == [6, 10]


def test_nested_levels_only_existing(book):
    p = book.pivot(rows=["Tarih › Year", "Tarih › Month"], columns=["Ürün"], filters={"Ölçü": "Adet"})
    assert p["row_headers"] == [["2025", "Aralık 2025"], ["2026", "Ocak 2026"], ["2026", "Şubat 2026"],
                                ["2026", "Nisan 2026"], ["2026", "Temmuz 2026"]]
    assert _rows(p)[("2026", "Ocak 2026")] == [5, 20]


def test_level_filter_and_formula(book):
    p = book.pivot(rows=["Ürün"], columns=["Ölçü"], filters={"Tarih › Month": ["Ocak 2026"]})
    laptop = _rows(p)[("Laptop",)]
    assert laptop[0] == 5 and laptop[1] == 500 and laptop[2] == pytest.approx(100)
    q = _rows(book.pivot(rows=["Tarih › Quarter"], columns=["Ölçü"], filters={"Ürün": "Laptop"}))
    assert q[("2026 Q1",)][2] == pytest.approx(100)          # Ortalama = Tutar / Adet, toplamdan


def test_api_model_has_date_levels(tmp_path, monkeypatch, book):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path)
    book.close()
    c = TestClient(create_local_app())
    m = c.get("/api/v1/hyper/files/s/model").json()
    levels = m["date_dimensions"][0]["levels"]
    assert [lv["level"] for lv in levels] == ["Year", "Half", "Quarter", "Month", "Week", "Date"]
    assert levels[3]["name"] == "Tarih › Month" and levels[5]["name"] == "Tarih"
    r = c.post("/api/v1/hyper/files/s/pivot", json={"rows": ["Tarih › Week"], "columns": ["Ürün"],
                                                    "filters": {"Ölçü": ["Adet"]}})
    assert r.status_code == 200 and r.json()["row_headers"][0] == ["2026 W01"]


def test_layout_with_date_level_is_saved(tmp_path, monkeypatch, book):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path)
    book.close()
    c = TestClient(create_local_app())
    r = c.put("/api/v1/hyper/files/s/layout", json={"rows": ["Tarih › Quarter"], "columns": ["Ürün"],
                                                     "filterDims": ["Tarih › Year"], "filters": {"Tarih › Year": ["2026"]}})
    assert r.status_code == 200, r.text
    assert c.get("/api/v1/hyper/files/s/model").json()["layout"]["rows"] == ["Tarih › Quarter"]
