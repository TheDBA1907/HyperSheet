"""Pyodide'i (Python'un tarayicida calisan surumu) HP'ye bir kez indirir.

HyperSheet kullanicinin tarayicisinda calisir; tarayici Pyodide dosyalarini HyperSheet
sunucusundan (app/static/pyodide/) alir. Bu dosyalar kullanici verisi degildir; git'e
konmaz (~27 MB), bu aracla indirilir:

    python -m app.tools.fetch_pyodide

GitHub'daki Pyodide surum paketinden yalnizca gereken dosyalar alinir; Pyodide'de olmayan
saf Python paketleri (openpyxl, et_xmlfile, python-multipart, xlrd) PyPI'dan indirilir.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

VERSION = "314.0.8"
URL = f"https://github.com/pyodide/pyodide/releases/download/{VERSION}/pyodide-{VERSION}.tar.bz2"
PACKAGES = ["numpy", "duckdb", "fastapi"]                       # Pyodide paketleri (bagimliliklariyla)
PURE_WHEELS = ["openpyxl==3.1.5", "et_xmlfile==2.0.0", "python-multipart==0.0.32", "xlrd==2.0.1"]   # xlrd: .xls
CORE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]

TARGET = Path(__file__).resolve().parents[1] / "static" / "pyodide"


def main() -> None:
    dest = TARGET / VERSION
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "pyodide.tar.bz2"
        print(f"İndiriliyor: {URL} (~340 MB, bir kez)")
        urllib.request.urlretrieve(URL, archive)
        with tarfile.open(archive, "r:bz2") as tar:
            lock = json.load(tar.extractfile("pyodide/pyodide-lock.json"))["packages"]
            need, stack = set(), list(PACKAGES)
            while stack:
                name = stack.pop()
                key = next((k for k in (name, name.replace("-", "_"), name.replace("_", "-")) if k in lock), None)
                if key is None or key in need:
                    continue
                need.add(key)
                stack += lock[key].get("depends", [])
            files = CORE + [lock[k]["file_name"] for k in sorted(need)]
            for name in files:
                member = tar.getmember(f"pyodide/{name}")
                with tar.extractfile(member) as src, open(dest / name, "wb") as out:
                    shutil.copyfileobj(src, out)
                print(f"  {name}")
    subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "-q", "-d", str(dest), *PURE_WHEELS], check=True)
    wheels = sorted(p.name for p in dest.glob("*.whl")
                    if p.name.lower().startswith(("openpyxl-", "et_xmlfile-", "python_multipart-", "xlrd-")))
    (TARGET / "manifest.json").write_text(json.dumps(
        {"version": VERSION, "packages": PACKAGES, "wheels": wheels}, indent=1), encoding="utf-8")
    size = sum(p.stat().st_size for p in dest.iterdir()) / 1e6
    print(f"Tamam: {dest} ({size:.0f} MB), manifest.json yazıldı.")


if __name__ == "__main__":
    main()
