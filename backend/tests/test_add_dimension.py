"""Kitaba sonradan boyut eklemek: 'Bölge ekle' -> tablo ve formüller her bölgede çalışır."""
import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.storage.hyperfile import HyperFile


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path)
    f = HyperFile.create(tmp_path / "plan.hyper")
    f.add_dimension("Ay", ["Ocak", "Şubat"])
    f.add_dimension("Kalem", ["Gelir", "Gider"])
    f.set_cells([({"Ay": "Ocak", "Kalem": "Gelir"}, 100), ({"Ay": "Ocak", "Kalem": "Gider"}, 60),
                 ({"Ay": "Şubat", "Kalem": "Gelir"}, 120), ({"Ay": "Şubat", "Kalem": "Gider"}, 70)])
    f.set_formula("Kalem", "Kâr", "Gelir - Gider")
    f.set_meta("measure_dimension", "Kalem")
    f.close()
    return TestClient(create_local_app())


def _pivot(c, **body):
    p = c.post("/api/v1/hyper/files/plan/pivot", json=body).json()
    return {tuple(h): v for h, v in zip(p["row_headers"], p["values"])}


def test_copy_to_every_region(client):
    r = client.post("/api/v1/hyper/files/plan/dimensions",
                    json={"name": "Bölge", "members": ["Marmara", "Ege", "Akdeniz"], "existing": "copy"})
    assert r.status_code == 200, r.text
    t = _pivot(client, rows=["Kalem"], columns=["Bölge"], filters={"Ay": ["Ocak"]})
    assert t[("Gelir",)] == [100, 100, 100] and t[("Kâr",)] == [40, 40, 40]
    # bir bölgeyi değiştir: yalnız o bölge ve toplam değişir
    client.post("/api/v1/hyper/files/plan/cells", json={"cells": [
        {"coords": {"Ay": "Ocak", "Kalem": "Gelir", "Bölge": "Ege"}, "value": 150}]})
    t = _pivot(client, rows=["Kalem"], columns=["Bölge"], filters={"Ay": ["Ocak"]})
    assert t[("Kâr",)] == [40, 90, 40]
    assert _pivot(client, rows=["Kalem"], columns=["Ay"])[("Gelir",)][0] == 350


def test_existing_numbers_to_first_member(client):
    client.post("/api/v1/hyper/files/plan/dimensions",
                json={"name": "Senaryo", "members": ["Bütçe", "Gerçekleşen"], "existing": "first"})
    t = _pivot(client, rows=["Kalem"], columns=["Senaryo"], filters={"Ay": ["Ocak"]})
    assert t[("Gelir",)] == [100, None] and t[("Kâr",)][0] == 40


def test_bad_requests(client):
    url = "/api/v1/hyper/files/plan/dimensions"
    assert client.post(url, json={"name": "Bölge", "members": []}).status_code == 400
    assert client.post(url, json={"name": "Kalem", "members": ["x"]}).status_code == 400
    assert client.post(url, json={"name": "B", "members": ["a", "A"]}).status_code == 400
