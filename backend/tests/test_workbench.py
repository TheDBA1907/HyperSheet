"""Workbench: kullanicinin HyperSheet'te yazdigi tablo, Excel dosyasi gibi ice aktarilir."""
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app
from app.services import workbench

GRID = [
    ["Kalem", "Marmara", "Ege", ""],
    ["Gelir", "1.000", "800,5", ""],
    ["Gider", "600", "500", ""],
    ["Kâr", "=B2-B3", "=C2-C3", ""],
    ["", "", "", ""],
]


def test_cell_value():
    assert workbench.cell_value("") is None and workbench.cell_value("  ") is None
    assert workbench.cell_value("1.234,56") == pytest.approx(1234.56)
    assert workbench.cell_value("1234.5") == pytest.approx(1234.5)
    assert workbench.cell_value("42") == 42
    assert workbench.cell_value("%18") == pytest.approx(0.18)
    assert workbench.cell_value("=B2-B3") == "=B2-B3"
    assert workbench.cell_value("Ocak") == "Ocak"
    assert workbench.cell_value("2026 Bütçe") == "2026 Bütçe"


def test_write_xlsx(tmp_path):
    path = tmp_path / "w.xlsx"
    assert workbench.write_xlsx(GRID, path, "Bütçe") == (4, 3)
    ws = load_workbook(path)["Bütçe"]
    assert ws["B2"].value == 1000 and ws["C2"].value == pytest.approx(800.5)
    assert ws["B4"].value == "=B2-B3"
    with pytest.raises(ValueError):
        workbench.write_xlsx([["", ""], [None]], tmp_path / "e.xlsx")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    return TestClient(create_local_app())


def test_workbench_to_model_via_xray(client):
    r = client.post("/api/v1/hyper/import/workbench", json={"name": "Bütçe 2027", "rows": GRID})
    assert r.status_code == 200, r.text
    prev = r.json()
    assert prev["from_workbench"] and prev["suggested_name"] == "Bütçe 2027"
    x = client.post("/api/v1/hyper/import/xray", json={"upload_id": prev["upload_id"]})
    assert x.status_code == 200, x.text
    c = client.post("/api/v1/hyper/import/xray/commit", json={
        "upload_id": prev["upload_id"], "name": "Bütçe 2027", "column_dimension": "bölge"})
    assert c.status_code == 200, c.text
    model = client.get("/api/v1/hyper/files/Bütçe 2027/model").json()
    names = [d["name"] for d in model["dimensions"]]
    assert "Bölge" in names
    p = client.post("/api/v1/hyper/files/Bütçe 2027/pivot", json={"rows": [names[-1]], "columns": ["Bölge"]}).json()
    rows = {h[0]: v for h, v in zip(p["row_headers"], p["values"])}
    assert rows["Gelir"] == [pytest.approx(1000), pytest.approx(800.5)] or rows["Gelir"][:2] == [pytest.approx(1000), pytest.approx(800.5)]
    assert rows["Kâr"][0] == pytest.approx(400)


def test_empty_workbench(client):
    r = client.post("/api/v1/hyper/import/workbench", json={"rows": [["", ""]]})
    assert r.status_code == 400 and "empty" in r.json()["detail"]


def test_long_budget_is_a_grid_not_a_list(client):
    """10+ kalem, sütunlarda aylar: düz liste değil, çapraz tablo (bütçe) sayılmalı."""
    months = ["Ocak 2026", "Şubat 2026", "Mart 2026"]
    rows = [["Kalem", *months]]
    for i in range(1, 11):
        rows.append([f"Gider {i}", "10", "20", "30"])
    rows.append(["Toplam gider", *[f"=SUM({c}2:{c}11)" for c in "BCD"]])
    rows.append(["Gelir", "500", "600", "700"])
    rows.append(["Kâr", *[f"={c}13-{c}12" for c in "BCD"]])
    p = client.post("/api/v1/hyper/import/workbench", json={"rows": rows}).json()
    x = client.post("/api/v1/hyper/import/xray", json={"upload_id": p["upload_id"]}).json()
    assert [m["kind"] for m in x["models"]] == ["grid"]
