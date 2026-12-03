"""Rontgenden ice aktarma: dagnik butceden duzgun bir .hyper dosyasi cikmali."""
import io

import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app

app = create_local_app()
from app.services import xray_import
from app.storage.hyperfile import HyperFile
from tests.test_excel_xray import AYLAR, BOLGELER, messy_workbook, save


def _rows(pivot):
    return {h[0]: v for h, v in zip(pivot["row_headers"], pivot["values"])}


def test_import_grid_from_messy_budget(tmp_path):
    src = save(messy_workbook(), tmp_path / "b.xlsx")
    out = tmp_path / "b.hyper"
    r = xray_import.import_grid(src, out, "Bölge")
    assert r["dimensions"] == ["Ay", "Bölge", "Kalem"]
    assert r["inputs"] == ["Gelir", "Gider"]
    assert r["formulas"] == {"Kâr": "Gelir - Gider", "Kâr Marjı": "Kâr / Gelir"}
    assert r["cells"] == 12 * 5 * 2
    assert any("Mart!C6" in n for n in r["notes"])

    with HyperFile.open(out) as f:
        assert f.members("Ay") == AYLAR
        assert f.members("Bölge") == BOLGELER
        # Mart!C6'daki elle yazilmis 412.000 yerine formul: Gelir - Gider
        mart = _rows(f.pivot(rows=["Kalem"], columns=["Bölge"], filters={"Ay": ["Mart"]}))
        assert mart["Kâr"][1] == pytest.approx(400)
        # Yillik!D4'te Temmuz eksikti; HyperSheet toplami 12 ayin hepsini toplar
        yil = _rows(f.pivot(rows=["Kalem"], columns=["Bölge"]))
        assert yil["Gelir"][2] == pytest.approx(sum(1000 + 10 * m + 2 for m in range(12)))
        assert yil["Kâr Marjı"][0] == pytest.approx(yil["Kâr"][0] / yil["Gelir"][0])
        assert '"filterDims": ["Ay"]' in f.get_meta("layout")


def test_column_dimension_name_required(tmp_path):
    src = save(messy_workbook(), tmp_path / "b.xlsx")
    with pytest.raises(xray_import.XrayImportError):
        xray_import.import_grid(src, tmp_path / "x.hyper", "  ")
    with pytest.raises(xray_import.XrayImportError):
        xray_import.import_grid(src, tmp_path / "y.hyper", "Ay")      # Ay boyutuyla ayni ad


def test_column_dimension_capitalized(tmp_path):
    src = save(messy_workbook(), tmp_path / "b.xlsx")
    r = xray_import.import_grid(src, tmp_path / "b.hyper", "bölge")
    assert r["dimensions"] == ["Ay", "Bölge", "Kalem"]
    assert xray_import._capitalize("il") == "İl"
    assert xray_import._capitalize("ırmak") == "Irmak"
    assert xray_import._capitalize("Şube") == "Şube"


def test_translate():
    labels = {4: "Gelir", 5: "Gider", 6: "Kâr", 7: "Kâr Marjı"}
    assert xray_import.translate("=B4-B5", 6, 2, labels) == "Gelir - Gider"
    assert xray_import.translate("=IF(B4=0,0,B6/B4)", 7, 2, labels) == "Kâr / Gelir"
    assert xray_import.translate("=IFERROR(B6/B4,0)", 7, 2, labels) == "Kâr / Gelir"
    assert xray_import.translate("=(B4-B5)*1.18", 6, 2, labels) == "(Gelir - Gider) * 1.18"
    assert xray_import.translate("=SUM(B4:B5)", 6, 2, labels) is None       # islev
    assert xray_import.translate("=C4-B5", 6, 2, labels) is None            # baska sutun
    assert xray_import.translate("=Ocak!B4-B5", 6, 2, labels) is None       # baska sayfa


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    return TestClient(app)


def _upload(client):
    buf = io.BytesIO()
    messy_workbook().save(buf)
    r = client.post("/api/v1/hyper/import/preview", files={"file": ("butce.xlsx", buf.getvalue())})
    assert r.status_code == 200, r.text
    return r.json()["upload_id"]


def test_xray_commit_endpoint(client):
    body = {"upload_id": _upload(client), "name": "butce", "column_dimension": "Bölge"}
    r = client.post("/api/v1/hyper/import/xray/commit", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["file"] == "butce"
    model = client.get("/api/v1/hyper/files/butce/model").json()
    assert model["formulas"] == {"Kalem": {"Kâr": "Gelir - Gider", "Kâr Marjı": "Kâr / Gelir"}}
    assert model["layout"]["columns"] == ["Bölge"]

    body["upload_id"] = _upload(client)
    r = client.post("/api/v1/hyper/import/xray/commit", json=body)
    assert r.status_code == 409
    r = client.post("/api/v1/hyper/import/xray/commit", json={**body, "overwrite": True})
    assert r.status_code == 200, r.text


def test_xray_reports_grid_index(client):
    r = client.post("/api/v1/hyper/import/xray", json={"upload_id": _upload(client)})
    grid = next(m for m in r.json()["models"] if m["kind"] == "grid")
    assert grid["index"] == 0
