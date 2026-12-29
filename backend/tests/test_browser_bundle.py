"""Tarayicida calisan arka ucun kodu: /browser/app.zip gereken her dosyayi icermeli."""
import io
import zipfile

from fastapi.testclient import TestClient

from app.main import BROWSER_CODE, app


def test_browser_code_zip():
    r = TestClient(app, client=("127.0.0.1", 50000)).get("/browser/app.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = set(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    assert set(BROWSER_CODE) <= names
    assert "app/browser/__init__.py" in names and "app/api/v1/__init__.py" in names
    # sunucuya ozgu kod tarayiciya gitmez
    assert not any(n.startswith(("app/db/", "app/core/")) or n.endswith("main.py") for n in names)


def test_runtime_imports_without_pyodide():
    from app.browser import runtime
    assert runtime.WORKBOOKS.as_posix() == "/hs/workbooks"



def test_server_never_takes_user_data():
    """Veri sunucuya hic gelmez: sunucuda kitap / ice aktarma / disa aktarma kapisi yok."""
    client = TestClient(app, client=("127.0.0.1", 50000))
    assert client.get("/api/v1/hyper/files").status_code == 404
    assert client.post("/api/v1/hyper/import/preview", files={"file": ("a.csv", b"x;y\n1;2\n")}).status_code == 404
    assert client.post("/api/v1/hyper/import/commit", json={}).status_code == 404
    assert client.post("/api/v1/excel/upload", files={"file": ("a.xlsx", b"x")}).status_code == 404
    assert client.post("/api/v1/market/to-sheet", json={"codes": ["USDTRY"], "name": "x"}).status_code in (404, 405)
    # piyasa verisi (kullanici verisi degil) ve uygulamanin kendisi sunucuda
    assert client.get("/api/v1/market/catalog").status_code == 200
    assert client.get("/browser/app.zip").status_code == 200


def test_local_app_has_user_data_routes(tmp_path, monkeypatch):
    from app.api.v1 import hyper as hyper_api
    from app.local_app import create_local_app
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path)
    client = TestClient(create_local_app())
    assert client.get("/api/v1/hyper/files").status_code == 200
    assert client.post("/api/v1/market/to-sheet", json={"codes": [], "name": "x"}).status_code == 400


def test_bundle_has_every_app_module_it_imports():
    """Tarayiciya giden kod, import ettigi her app.* modulunu de icermeli (yoksa motor acilmaz)."""
    import ast
    from pathlib import Path
    from app.main import BROWSER_CODE
    root = Path(__file__).resolve().parents[1]
    bundled = {p.replace("/", ".")[:-3] for p in BROWSER_CODE}
    missing = set()
    for p in BROWSER_CODE:
        tree = ast.parse((root / p).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app"):
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names if a.name.startswith("app")]
            for n in names:
                if n in bundled or not (root / (n.replace(".", "/") + ".py")).exists():
                    continue
                missing.add(n)
    assert not missing, missing
