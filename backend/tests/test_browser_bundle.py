"""Tarayicida calisan arka ucun kodu: /browser/app.zip gereken her dosyayi icermeli."""
import io
import zipfile

from fastapi.testclient import TestClient

from app.main import BROWSER_CODE, app


def test_browser_code_zip():
    r = TestClient(app).get("/browser/app.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = set(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    assert set(BROWSER_CODE) <= names
    assert "app/browser/__init__.py" in names and "app/api/v1/__init__.py" in names
    # sunucuya ozgu kod tarayiciya gitmez
    assert not any(n.startswith(("app/db/", "app/core/")) or n.endswith("main.py") for n in names)


def test_runtime_imports_without_pyodide():
    from app.browser import runtime
    assert runtime.WORKBOOKS.as_posix() == "/hs/workbooks"
