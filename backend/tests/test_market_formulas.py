from datetime import date

import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app

app = create_local_app()
from app.services import market_feed as mf
from app.storage import formula as fx
from app.storage.hyperfile import HyperFile, HyperFileError


def test_tokenize_market_codes_after_member_names():
    names = {"gelir": 1, "usdtry": 2}
    market = frozenset({"USDTRY", "EURTRY"})
    # a member with the same name wins
    assert fx.tokenize("Gelir / USDTRY", names, market) == [["ref", 1], ["op", "/"], ["ref", 2]]
    tokens = fx.tokenize("Gelir / eurtry", names, market)
    assert tokens == [["ref", 1], ["op", "/"], ["mkt", "EURTRY"]]
    assert fx.tokenize("[EURTRY] * 2", names, market)[0] == ["mkt", "EURTRY"]
    assert fx.render(tokens, lambda mid: "Gelir") == "Gelir / EURTRY"
    with pytest.raises(fx.FormulaError, match="Bilinmeyen ad"):
        fx.tokenize("Gelir / GBPTRY", names, market)


def test_evaluate_market_value_and_missing_value():
    node = fx.parse([["num", 100.0], ["op", "/"], ["mkt", "USDTRY"]])
    assert fx.evaluate(node, lambda r: None, lambda c: 50.0) == 2.0
    assert fx.evaluate(node, lambda r: None, lambda c: None) is None   # no data, not 0
    assert fx.evaluate(node, lambda r: None) is None


def test_hyperfile_formula_with_market_value(tmp_path):
    f = HyperFile.create(tmp_path / "t.hyper")
    f.add_dimension("Bölge", ["Ege", "Marmara"])
    f.add_dimension("Measures", ["Gelir"])
    f.set_cells([({"Bölge": "Ege", "Measures": "Gelir"}, 1000.0), ({"Bölge": "Marmara", "Measures": "Gelir"}, 3000.0)])
    with pytest.raises(HyperFileError, match="Bilinmeyen ad"):
        f.set_formula("Measures", "Gelir USD", "Gelir / USDTRY")   # no market codes given
    f.market_codes = frozenset({"USDTRY"})
    f.market_value = {"USDTRY": 50.0}.get
    f.set_formula("Measures", "Gelir USD", "Gelir / USDTRY")
    assert f.formulas()["Measures"]["Gelir USD"] == "Gelir / USDTRY"
    assert f.market_codes_used() == {"USDTRY"}
    p = f.pivot(rows=["Bölge"], columns=["Measures"])
    assert p["values"] == [[1000.0, 20.0], [3000.0, 60.0]]
    total = f.pivot(rows=[], columns=["Measures"])
    assert total["values"] == [[4000.0, 80.0]]       # aggregated first, then divided
    assert f.get_cell({"Bölge": "Ege", "Measures": "Gelir USD"}) == 20.0
    f.close()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    fake = {
        "USDTRY": {"last": 50.0, "date": "2026-12-01", "ch_1d": 0.05, "ch_1m": 1.95, "ch_ytd": 18.44},
        "GOLDGRAMTRY": {"last": 5946.87, "date": "2026-12-02", "ch_1d": 0.53, "ch_1m": None, "ch_ytd": None},
        "US10Y": {"error": "FRED unreachable"},
    }
    monkeypatch.setattr(mf, "quotes", lambda codes, refresh=False, today=None: {
        "fetched_at": "x", "quotes": {c: fake.get(c, {"error": "?"}) for c in codes}})
    return TestClient(app)


def test_copy_market_data_to_sheet_and_use_it_in_formulas(client):
    r = client.post("/api/v1/market/to-sheet", json={
        "codes": ["USDTRY", "GOLDGRAMTRY", "US10Y", "NOPE"], "name": "Piyasa", "lang": "tr"})
    assert r.status_code == 200, r.text
    assert r.json() == {"name": "Piyasa", "instruments": 3, "cells": 6}

    model = client.get("/api/v1/hyper/files/Piyasa/model").json()
    dims = {d["name"]: d["members"] for d in model["dimensions"]}
    assert set(dims) == {"Araç", "Measures"}
    assert dims["Araç"] == ["USD/TRY", "Gram altın (TL)", "ABD 10 yıllık faiz"]
    assert dims["Measures"] == ["Son", "1G", "1A", "Yılbaşı"]
    assert model["measure_dimension"] == "Measures"
    assert model["layout"]["rows"] == ["Araç"]

    p = client.post("/api/v1/hyper/files/Piyasa/pivot", json={"rows": ["Araç"], "columns": ["Measures"]}).json()
    assert p["values"][0] == [50.0, 0.05, 1.95, 18.44]
    assert p["values"][1] == [5946.87, 0.53, None, None]   # no data stays empty
    assert p["values"][2] == [None, None, None, None]

    # same name again: 409 unless overwrite
    assert client.post("/api/v1/market/to-sheet", json={"codes": ["USDTRY"], "name": "Piyasa"}).status_code == 409
    r = client.post("/api/v1/market/to-sheet", json={"codes": ["USDTRY"], "name": "Piyasa", "overwrite": True, "lang": "en"})
    assert r.status_code == 200 and r.json()["instruments"] == 1

    # a market code inside a formula of the new file
    r = client.post("/api/v1/hyper/files/Piyasa/formulas",
                    json={"dimension": "Measure", "name": "Gold in USD", "expression": "Last * GOLDGRAMTRY / USDTRY"})
    assert r.status_code == 200, r.text
    p = client.post("/api/v1/hyper/files/Piyasa/pivot", json={"rows": ["Instrument"], "columns": ["Measure"]}).json()
    assert p["column_headers"][-1] == ["Gold in USD"]
    assert p["values"][0][-1] == pytest.approx(50.0 * 5946.87 / 50.0)


def test_to_sheet_needs_codes_and_a_safe_name(client):
    assert client.post("/api/v1/market/to-sheet", json={"codes": [], "name": "x"}).status_code == 400
    assert client.post("/api/v1/market/to-sheet", json={"codes": ["USDTRY"], "name": "../x"}).status_code == 400
