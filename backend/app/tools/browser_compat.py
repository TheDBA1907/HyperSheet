"""Eski .hyper dosyalarini tarayicida da acilabilir hale getirir.

DuckDB 2.0'in varsayilan depolama surumuyle yazilmis kitaplar tarayicidaki DuckDB'de
(duckdb-wasm) acilmaz. Bu arac kitabi uyumlu surumle yeniden yazar; aslinin bir yedegi
<ad>.hyper.bak olarak yanina birakilir.

Kullanim:  python -m app.tools.browser_compat workbooks/*.hyper
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import duckdb

from app.storage.hyperfile import STORAGE_COMPATIBILITY


def convert(path: Path) -> str:
    path = Path(path)
    tmp = path.with_name(path.name + ".compat")
    for p in (tmp, Path(str(tmp) + ".wal")):
        p.unlink(missing_ok=True)
    con = duckdb.connect()
    try:
        con.execute(f"ATTACH '{path.as_posix()}' AS src (READ_ONLY)")
        con.execute(f"ATTACH '{tmp.as_posix()}' AS dst (STORAGE_VERSION '{STORAGE_COMPATIBILITY}')")
        con.execute("COPY FROM DATABASE src TO dst")
        con.execute("CHECKPOINT dst")
        con.execute("DETACH dst")
        con.execute("DETACH src")
    finally:
        con.close()
    backup = path.with_name(path.name + ".bak")
    shutil.copy2(path, backup)
    tmp.replace(path)
    Path(str(tmp) + ".wal").unlink(missing_ok=True)
    return str(backup)


if __name__ == "__main__":
    files = [Path(a) for a in sys.argv[1:]]
    if not files:
        print(__doc__)
        sys.exit(1)
    for f in files:
        try:
            print(f"{f}: tamam (yedek: {convert(f)})")
        except Exception as error:   # bir dosya bozuksa digerleri devam etsin
            print(f"{f}: HATA {error}")
