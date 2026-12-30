import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app

app = create_local_app()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    return TestClient(app)


def excel_bytes():
    wb = Workbook()
    ws = wb.active
    ws.title = "Veri"
    ws.append(["Bölge", "Senaryo", "Gelir", "Gider"])
    ws.append(["Ege", "Bütçe", 100, 60])
    ws.append(["Ege", "Gerçek", 90, 50])
    ws.append(["Marmara", "Bütçe", 200, 120])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def import_file(client, name="test"):
    r = client.post("/api/v1/hyper/import/preview", files={"file": ("veri.xlsx", excel_bytes())})
    assert r.status_code == 200
    p = r.json()
    r = client.post("/api/v1/hyper/import/commit", json={
        "upload_id": p["upload_id"], "sheet": p["sheet"], "name": name,
        "columns": [{"name": c["name"], "role": c["role"]} for c in p["columns"]],
    })
    assert r.status_code == 200, r.text
    return r.json()


def pivot(client, **body):
    r = client.post("/api/v1/hyper/files/test/pivot", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_import_and_pivot(client):
    stats = import_file(client)
    assert stats["cells"] == 6
    assert [f["name"] for f in client.get("/api/v1/hyper/files").json()] == ["test"]
    p = pivot(client, rows=["Bölge"], columns=["Measures"], filters={"Senaryo": ["Bütçe"]})
    assert p["values"] == [[100, 60], [200, 120]]


def test_duplicate_name_needs_overwrite(client):
    import_file(client)
    r = client.post("/api/v1/hyper/import/preview", files={"file": ("veri.xlsx", excel_bytes())})
    p = r.json()
    body = {"upload_id": p["upload_id"], "sheet": p["sheet"], "name": "test",
            "columns": [{"name": c["name"], "role": c["role"]} for c in p["columns"]]}
    assert client.post("/api/v1/hyper/import/commit", json=body).status_code == 409
    assert client.post("/api/v1/hyper/import/commit", json={**body, "overwrite": True}).status_code == 200


def test_write_cells(client):
    import_file(client)
    ege_butce_gelir = {"Bölge": "Ege", "Senaryo": "Bütçe", "Measures": "Gelir"}
    marmara_gercek_gelir = {"Bölge": "Marmara", "Senaryo": "Gerçek", "Measures": "Gelir"}  # bos hucre
    r = client.post("/api/v1/hyper/files/test/cells", json={"cells": [
        {"coords": ege_butce_gelir, "value": "1.250,5"},   # Turkce bicim
        {"coords": marmara_gercek_gelir, "value": 0},      # gercek sifir
    ]})
    assert r.status_code == 200, r.text
    assert r.json()["values"] == [1250.5, 0]
    p = pivot(client, rows=["Bölge"], columns=["Senaryo"], filters={"Measures": ["Gelir"]})
    assert p["values"] == [[1250.5, 90], [200, 0]]

    # Bos deger = hucreyi temizle (0 degil)
    r = client.post("/api/v1/hyper/files/test/cells", json={"cells": [{"coords": marmara_gercek_gelir, "value": ""}]})
    assert r.json()["values"] == [None]
    p = pivot(client, rows=["Bölge"], columns=["Senaryo"], filters={"Measures": ["Gelir"]})
    assert p["values"][1] == [200, None]


def test_write_rejects_bad_input(client):
    import_file(client)
    coords = {"Bölge": "Ege", "Senaryo": "Bütçe", "Measures": "Gelir"}
    r = client.post("/api/v1/hyper/files/test/cells", json={"cells": [{"coords": coords, "value": "abc"}]})
    assert r.status_code == 400 and "Sayı değil" in r.json()["detail"]
    r = client.post("/api/v1/hyper/files/test/cells", json={"cells": [{"coords": {"Bölge": "Ege"}, "value": 1}]})
    assert r.status_code == 400 and "eksik boyut" in r.json()["detail"]
    r = client.post("/api/v1/hyper/files/yok/cells", json={"cells": [{"coords": coords, "value": 1}]})
    assert r.status_code == 404
    # Hicbir sey degismedi
    p = pivot(client, rows=["Bölge"], filters={"Senaryo": ["Bütçe"], "Measures": ["Gelir"]})
    assert p["values"] == [[100], [200]]


def test_bad_file_names(client):
    assert client.get("/api/v1/hyper/files/..%2F..%2Fetc/model").status_code in (400, 404)
    assert client.get("/api/v1/hyper/files/a;b/model").status_code == 400


def test_concurrent_writes_do_not_conflict(client):
    from concurrent.futures import ThreadPoolExecutor

    import_file(client)
    coords = {"Bölge": "Ege", "Senaryo": "Bütçe", "Measures": "Gelir"}

    def write(i):
        return client.post("/api/v1/hyper/files/test/cells", json={"cells": [{"coords": coords, "value": i}]}).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(write, range(40)))
    assert codes == [200] * 40
    p = pivot(client, rows=["Bölge"], filters={"Senaryo": ["Bütçe"], "Measures": ["Gelir"]})
    assert p["values"][0][0] in range(40)  # tek hucre, cift kayit yok


def test_formula_api(client):
    import_file(client)
    r = client.post("/api/v1/hyper/files/test/formulas",
                    json={"dimension": "Measures", "name": "Kâr", "expression": "=Gelir - Gider"})
    assert r.status_code == 200, r.text
    assert r.json()["formulas"] == {"Measures": {"Kâr": "Gelir - Gider"}}
    model = client.get("/api/v1/hyper/files/test/model").json()
    assert model["formulas"] == {"Measures": {"Kâr": "Gelir - Gider"}}
    assert "Kâr" in [d for d in model["dimensions"] if d["name"] == "Measures"][0]["members"]
    p = pivot(client, rows=["Bölge"], columns=["Measures"], filters={"Senaryo": ["Bütçe"]})
    assert [row[-1] for row in p["values"]] == [40, 80]

    bad = client.post("/api/v1/hyper/files/test/formulas", json={"dimension": "Measures", "name": "X", "expression": "Gelir - Vergi"})
    assert bad.status_code == 400 and "Bilinmeyen ad" in bad.json()["detail"]
    w = client.post("/api/v1/hyper/files/test/cells", json={"cells": [
        {"coords": {"Bölge": "Ege", "Senaryo": "Bütçe", "Measures": "Kâr"}, "value": 1}]})
    assert w.status_code == 400 and "hesaplanır" in w.json()["detail"]
    w = client.post("/api/v1/hyper/files/test/cells", json={"cells": [
        {"coords": {"Bölge": "Ege", "Senaryo": "Bütçe", "Measures": "Gelir"}, "value": "=A1+B1"}]})
    assert w.status_code == 400 and "Hücreye formül yazılmaz" in w.json()["detail"]

    d = client.delete("/api/v1/hyper/files/test/formulas", params={"dimension": "Measures", "member": "Kâr"})
    assert d.status_code == 200 and d.json()["formulas"] == {}


def test_formats_api(client):
    import_file(client)
    body = {"members": {"Measures": {"Gelir": "center"}}, "dims": {"Bölge": "right"}}
    r = client.put("/api/v1/hyper/files/test/formats", json=body)
    assert r.status_code == 200 and r.json() == {**body, "numbers": {}}
    assert client.get("/api/v1/hyper/files/test/model").json()["formats"] == {**body, "numbers": {}}
    bad = client.put("/api/v1/hyper/files/test/formats", json={"dims": {"Bölge": "justify"}})
    assert bad.status_code == 400
    # sayı biçimi ölçüye bağlı; "general" kaydedilmez
    nums = {**body, "numbers": {"Measures": {"Gelir": "pct1", "Gider": "general"}}}
    r = client.put("/api/v1/hyper/files/test/formats", json=nums)
    assert r.json()["numbers"] == {"Measures": {"Gelir": "pct1"}}
    assert client.put("/api/v1/hyper/files/test/formats", json={"numbers": {"Measures": {"Gelir": "xyz"}}}).status_code == 400


def test_layout_is_saved_with_the_file(client):
    import_file(client)
    assert client.get("/api/v1/hyper/files/test/model").json()["layout"] is None
    layout = {"rows": ["Senaryo"], "columns": ["Measures"], "filterDims": ["Bölge"], "filters": {"Bölge": ["Ege"]}}
    r = client.put("/api/v1/hyper/files/test/layout", json=layout)
    assert r.status_code == 200
    assert client.get("/api/v1/hyper/files/test/model").json()["layout"] == layout
    bad = client.put("/api/v1/hyper/files/test/layout", json={"rows": ["Yok"]})
    assert bad.status_code == 400 and "Bilinmeyen boyut" in bad.json()["detail"]


def test_export_xlsx(client):
    from openpyxl import load_workbook

    import_file(client)
    client.post("/api/v1/hyper/files/test/formulas", json={"dimension": "Measures", "name": "Kâr", "expression": "Gelir - Gider"})
    r = client.post("/api/v1/hyper/files/test/export",
                    json={"rows": ["Bölge"], "columns": ["Senaryo", "Measures"], "filters": {}})
    assert r.status_code == 200, r.text
    assert "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.active
    assert ws["A1"].value == "test"
    # Basliklar: satir 5 senaryo (birlesik), satir 6 olculer
    assert ws["B5"].value == "Bütçe" and ws["E5"].value == "Gerçek"
    assert [ws.cell(row=6, column=c).value for c in range(2, 5)] == ["Gelir", "Gider", "ƒ Kâr"]
    assert "B5:D5" in [str(m) for m in ws.merged_cells.ranges]
    # Veriler: Ege Bütçe 100 / 60 / 40 ; Marmara Gerçek bos (veri yok)
    assert ws["A7"].value == "Ege" and [ws.cell(row=7, column=c).value for c in range(2, 5)] == [100, 60, 40]
    assert ws["A8"].value == "Marmara" and ws["E8"].value is None
    assert ws["D7"].font.italic is True
    assert ws.freeze_panes == "B7"


def test_insert_and_delete_members_api(client):
    import_file(client)
    r = client.post("/api/v1/hyper/files/test/members", json={"dimension": "Bölge", "name": "Akdeniz", "before": "Marmara"})
    assert r.status_code == 200 and r.json()["members"] == ["Ege", "Akdeniz", "Marmara"]
    dup = client.post("/api/v1/hyper/files/test/members", json={"dimension": "Bölge", "name": "ege"})
    assert dup.status_code == 400
    u = client.get("/api/v1/hyper/files/test/members/usage", params={"dimension": "Bölge", "member": "Ege"}).json()
    assert u["cells"] == 4 and u["last_member"] is False
    d = client.delete("/api/v1/hyper/files/test/members", params={"dimension": "Bölge", "member": "Ege"})
    assert d.status_code == 200 and d.json()["deleted_cells"] == 4
    assert d.json()["members"] == ["Akdeniz", "Marmara"]
    p = pivot(client, rows=["Bölge"], filters={"Measures": ["Gelir"]})
    assert p["values"] == [[None], [200]]  # Akdeniz bos, Ege silindi
    client.post("/api/v1/hyper/files/test/formulas", json={"dimension": "Measures", "name": "Kâr", "expression": "Gelir - Gider"})
    blocked = client.delete("/api/v1/hyper/files/test/members", params={"dimension": "Measures", "member": "Gider"})
    assert blocked.status_code == 400 and "formüllerde kullanılıyor" in blocked.json()["detail"]
    f = client.delete("/api/v1/hyper/files/test/members", params={"dimension": "Measures", "member": "Kâr"})
    assert f.status_code == 200 and "Kâr" not in f.json()["members"]
