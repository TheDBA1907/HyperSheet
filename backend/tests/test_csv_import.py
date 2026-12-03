"""CSV aktarma: Turkce / Ingilizce bicim, kodlama, ayrac."""
import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app

app = create_local_app()
from app.services import import_service
from app.storage.hyperfile import HyperFile

TR_CSV = "Bölge;Ay;Gelir;Kod\nEge;Ocak;1.234,50;0012\nMarmara;Ocak;2.000;0013\nEge;Şubat;10,25;0012\n"
EN_CSV = 'Region,Month,Revenue\nEge,Jan,"1,234.50"\nMarmara,Jan,2000\nEge,Feb,10.25\n'


def _write(tmp_path, name, text, encoding="utf-8"):
    p = tmp_path / name
    p.write_bytes(text.encode(encoding))
    return p


def test_turkish_csv_cp1254(tmp_path):
    p = _write(tmp_path, "tr.csv", TR_CSV, "cp1254")
    headers, rows = import_service.read_csv(p)
    assert headers == ["Bölge", "Ay", "Gelir", "Kod"]
    assert rows[0] == ["Ege", "Ocak", 1234.5, "0012"]
    assert rows[1][2] == 2000.0
    assert rows[2][1] == "Şubat" and rows[2][2] == 10.25


def test_english_csv_utf8_bom(tmp_path):
    p = _write(tmp_path, "en.csv", "﻿" + EN_CSV)
    headers, rows = import_service.read_csv(p)
    assert headers == ["Region", "Month", "Revenue"]
    assert [r[2] for r in rows] == [1234.5, 2000.0, 10.25]


def test_tab_separated(tmp_path):
    p = _write(tmp_path, "t.tsv", "A\tB\nx\t1.5\ny\t2\n")
    headers, rows = import_service.read_csv(p)
    assert headers == ["A", "B"] and rows == [["x", 1.5], ["y", 2.0]]


def test_preview_and_import_csv(tmp_path):
    p = _write(tmp_path, "abc_satis.csv", TR_CSV)
    pv = import_service.preview(p)
    assert pv["source"] == "csv" and pv["sheets"] == ["satis"]
    roles = {c["name"]: c["role"] for c in pv["columns"]}
    assert roles["Gelir"] == "measure" and roles["Bölge"] == "dimension"
    assert roles["Kod"] == "dimension"            # 0012 metin
    out = tmp_path / "s.hyper"
    stats = import_service.import_to_hyper(p, out, {"Bölge": "dimension", "Ay": "dimension", "Gelir": "measure"})
    assert stats["cells"] == 3
    with HyperFile.open(out) as f:
        piv = f.pivot(rows=["Bölge"], columns=[])
        totals = dict(zip([h[0] for h in piv["row_headers"]], [v[0] for v in piv["values"]]))
        assert totals["Ege"] == pytest.approx(1244.75)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    return TestClient(app)


def test_csv_upload_and_commit(client):
    r = client.post("/api/v1/hyper/import/preview", files={"file": ("satis.csv", TR_CSV.encode("cp1254"))})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "csv" and body["suggested_name"] == "satis"
    cols = [{"name": c["name"], "role": c["role"]} for c in body["columns"]]
    r = client.post("/api/v1/hyper/import/commit", json={"upload_id": body["upload_id"], "name": "satis", "columns": cols})
    assert r.status_code == 200, r.text


def test_xray_refuses_csv(client):
    r = client.post("/api/v1/hyper/import/preview", files={"file": ("satis.csv", TR_CSV.encode())})
    r = client.post("/api/v1/hyper/import/xray", json={"upload_id": r.json()["upload_id"]})
    assert r.status_code == 400


def test_unsupported_extension(client):
    r = client.post("/api/v1/hyper/import/preview", files={"file": ("x.pdf", b"%PDF")})
    assert r.status_code == 400
