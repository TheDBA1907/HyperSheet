"""Kitaplar diskte istenen klasorde: Open, Save as, son acilanlar, klasor gezgini."""
import os

import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.main import app
from app.services import workbook_registry
from tests.test_hyper_api import import_file


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Belgeler" / "Bütçe").mkdir(parents=True)
    (home / ".gizli").mkdir()
    outside = tmp_path / "disari"
    outside.mkdir()
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", home / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setenv("HYPERSHEET_ROOTS", str(home))
    return TestClient(app), home, outside


def test_import_registers_and_model_has_id(env):
    client, home, _ = env
    body = import_file(client)
    assert len(body["id"]) == 12
    model = client.get(f"/api/v1/hyper/files/{body['id']}/model").json()
    assert model["name"] == "test" and model["id"] == body["id"]
    assert model["folder"] == str((home / "workbooks").resolve())
    # eski usul ad ile de acilir
    assert client.get("/api/v1/hyper/files/test/model").status_code == 200


def test_save_as_open_and_recent(env):
    client, home, _ = env
    first = import_file(client)
    folder = home / "Belgeler" / "Bütçe"
    r = client.post(f"/api/v1/hyper/files/{first['id']}/save-as", json={"folder": str(folder), "name": "Bütçe 2027"})
    assert r.status_code == 200, r.text
    copy = r.json()
    assert copy["path"] == str((folder / "Bütçe 2027.hyper").resolve()) and copy["id"] != first["id"]
    # kopyaya yazilan, asli degistirmez
    client.post(f"/api/v1/hyper/files/{copy['id']}/formulas",
                json={"dimension": "Ölçü", "name": "Kâr", "expression": "Gelir - Gider"})
    assert client.get(f"/api/v1/hyper/files/{copy['id']}/model").json()["formulas"]
    assert not client.get(f"/api/v1/hyper/files/{first['id']}/model").json()["formulas"]
    # son acilanlar: en son kaydedilen basta
    names = [f["name"] for f in client.get("/api/v1/hyper/files").json()]
    assert names[:2] == ["Bütçe 2027", "test"]
    # ayni ada ikinci kez: 409, overwrite ile olur
    r = client.post(f"/api/v1/hyper/files/{first['id']}/save-as", json={"folder": str(folder), "name": "Bütçe 2027"})
    assert r.status_code == 409
    r = client.post(f"/api/v1/hyper/files/{first['id']}/save-as",
                    json={"folder": str(folder), "name": "Bütçe 2027", "overwrite": True})
    assert r.status_code == 200
    # listeden dusmus bir dosyayi diskten ac
    workbook_registry.forget(folder / "Bütçe 2027.hyper")
    r = client.post("/api/v1/hyper/files/open", json={"path": str(folder / "Bütçe 2027.hyper")})
    assert r.status_code == 200 and r.json()["id"] == copy["id"]


def test_save_as_refuses_bad_targets(env):
    client, home, outside = env
    first = import_file(client)
    url = f"/api/v1/hyper/files/{first['id']}/save-as"
    assert client.post(url, json={"folder": str(outside), "name": "x"}).status_code == 403
    assert client.post(url, json={"folder": str(home / "yok"), "name": "x"}).status_code == 400
    assert client.post(url, json={"folder": str(home), "name": "../x"}).status_code == 400
    assert client.post(url, json={"folder": str(home / "workbooks"), "name": "test"}).status_code == 400


def test_open_refuses_bad_files(env):
    client, home, outside = env
    (home / "not.txt").write_text("x")
    (home / "sahte.hyper").write_bytes(b"bu bir duckdb dosyasi degil")
    import_file(client)
    (outside / "d.hyper").write_bytes((home / "workbooks" / "test.hyper").read_bytes())
    assert client.post("/api/v1/hyper/files/open", json={"path": str(home / "not.txt")}).status_code == 400
    assert client.post("/api/v1/hyper/files/open", json={"path": str(home / "sahte.hyper")}).status_code == 400
    assert client.post("/api/v1/hyper/files/open", json={"path": str(outside / "d.hyper")}).status_code == 403
    assert client.post("/api/v1/hyper/files/open", json={"path": str(home / "yok.hyper")}).status_code == 404


def test_browse(env):
    client, home, outside = env
    import_file(client)
    (home / "Belgeler" / "not.txt").write_text("x")
    r = client.get("/api/v1/hyper/browse", params={"path": str(home)})
    assert r.status_code == 200, r.text
    b = r.json()
    assert [d["name"] for d in b["dirs"]] == ["Belgeler", "workbooks"]      # gizli klasor yok
    assert b["parent"] is None                                               # kokun ustune cikilmaz
    r = client.get("/api/v1/hyper/browse", params={"path": str(home / "workbooks")}).json()
    assert [f["name"] for f in r["files"]] == ["test"] and r["parent"] == str(home.resolve())
    r = client.get("/api/v1/hyper/browse", params={"path": str(home / "Belgeler")}).json()
    assert r["files"] == []                                                  # .txt gosterilmez
    assert client.get("/api/v1/hyper/browse", params={"path": str(outside)}).status_code == 403
    assert client.get("/api/v1/hyper/browse", params={"path": "/etc"}).status_code == 403


def test_browse_default_falls_back_to_allowed_root(env, monkeypatch):
    client, home, outside = env
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", outside / "workbooks")    # izinli kokun disinda
    (outside / "workbooks").mkdir()
    r = client.get("/api/v1/hyper/browse")
    assert r.status_code == 200
    roots = [x["path"] for x in r.json()["roots"]]
    assert roots == [str(home.resolve()), str((outside / "workbooks").resolve())]   # varsayilan klasor hep izinli
