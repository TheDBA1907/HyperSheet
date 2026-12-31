"""HyperSheet arka ucu, kullanicinin tarayicisinda (Pyodide).

Kural: kullanici verisi sunucuya hic gelmez (kararlar/veri-kullanicida-kalir.md).
Bu yuzden ayni FastAPI kodu tarayicida calisir; arayuzun /api/v1/hyper/... istekleri
aga cikmadan buradaki `request()` fonksiyonuna gelir.

  * Kitaplar ve yuklenen dosyalar tarayicinin bellegindeki dosya sisteminde durur
    (/hs/workbooks, /hs/uploads). Sayfa kapaninca silinir; kalici kopya kullanicinin
    diskindedir (File -> Save).
  * Pyodide'de is parcacigi yok: senkron FastAPI uc noktalari dogrudan calistirilir.
  * Piyasa verisi kullanici verisi degildir: degerleri arayuz sunucudan alip `set_market_quotes`
    ile buraya verir. SQL Server tarayicidan baglanamaz (soket yok).
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import quote

WORKBOOKS = Path("/hs/workbooks")
UPLOADS = Path("/hs/uploads")

_market_quotes: dict[str, dict] = {}


def _patch_threadpool() -> None:
    """Pyodide'de thread yok: senkron uc noktalari ayni yerde calistir."""
    import fastapi.concurrency
    import fastapi.routing
    import starlette.concurrency

    async def run_in_threadpool(func, *args, **kwargs):
        return func(*args, **kwargs)

    starlette.concurrency.run_in_threadpool = run_in_threadpool
    fastapi.concurrency.run_in_threadpool = run_in_threadpool
    fastapi.routing.run_in_threadpool = run_in_threadpool
    try:
        import fastapi.dependencies.utils as dep_utils
        dep_utils.run_in_threadpool = run_in_threadpool
    except (ImportError, AttributeError):
        pass


def _patch_market() -> None:
    """Piyasa degerleri: sunucudan arayuzun getirdigi son degerler (ag istegi yok)."""
    from app.services import market_feed

    def quotes(codes, refresh=False, today=None):
        return {"fetched_at": None, "quotes": {c: _market_quotes[c] for c in codes if c in _market_quotes}}

    market_feed.quotes = quotes


def _patch_sql() -> None:
    from app.services import sql_source

    def run_query(*args, **kwargs):
        raise sql_source.SqlSourceError(
            "SQL Server tarayıcıdan bağlanamıyor (veri sunucuya gitmesin diye HyperSheet artık tarayıcıda çalışıyor). "
            "Şimdilik sorgu sonucunu CSV olarak kaydedip Data Source → Excel or CSV file ile alın.")

    sql_source.run_query = run_query


_app = None


def start() -> str:
    global _app
    WORKBOOKS.mkdir(parents=True, exist_ok=True)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    _patch_threadpool()
    import app.api.v1.hyper as hyper_api
    from app.local_app import create_local_app
    _patch_market()
    _patch_sql()
    hyper_api.WORKBOOKS_DIR = WORKBOOKS
    hyper_api.UPLOADS_DIR = UPLOADS
    _app = create_local_app()
    import duckdb
    return f"Python {sys.version.split()[0]}, DuckDB {duckdb.__version__}"


def set_market_quotes(quotes: dict) -> int:
    """Add / refresh market values (from the server; not user data)."""
    _market_quotes.update({k: v for k, v in quotes.items() if isinstance(v, dict)})
    return len(_market_quotes)


def set_usd_months(months: dict) -> bool:
    """Average TCMB dollar rate of each month (not user data); True when something is new."""
    from app.services import market_feed
    return market_feed.set_usd_rates(months)


def formula_codes() -> list[str]:
    from app.services import market_feed
    return sorted(market_feed.formula_codes())


async def request(method: str, path: str, query: str, headers: list, body) -> tuple[int, list, bytes]:
    """Bir HTTP istegini dogrudan ASGI ile uygulamaya ver; (durum, basliklar, govde) dondur."""
    body = bytes(body) if body is not None else b""
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method.upper(), "scheme": "http", "path": path, "raw_path": quote(path).encode("ascii"),
        "query_string": query.encode("latin-1"), "root_path": "",
        "headers": [(str(k).lower().encode("latin-1"), str(v).encode("latin-1")) for k, v in headers],
        "client": ("browser", 0), "server": ("browser", 80),
    }
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    status = 500
    out_headers: list = []
    chunks: list[bytes] = []

    async def send(message):
        nonlocal status, out_headers
        if message["type"] == "http.response.start":
            status = message["status"]
            out_headers = [(k.decode("latin-1"), v.decode("latin-1")) for k, v in message.get("headers", [])]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await _app(scope, receive, send)
    return status, out_headers, b"".join(chunks)


# --------------------------------------------------------------------------- dosyalar (File menusu)

def put_workbook(name: str, data) -> str:
    """Kullanicinin sectigi dosyayi bellekteki kitap klasorune koy. Ad: dosya adi (uzantisiz)."""
    import app.api.v1.hyper as hyper_api
    path = hyper_api._hyper_path(name)
    for p in (path, Path(str(path) + ".wal")):
        p.unlink(missing_ok=True)
    path.write_bytes(bytes(data))
    return path.stem


def get_workbook(name: str) -> bytes:
    """Kaydetmek icin kitabin baytlari (her istek sonunda CHECKPOINT yapildigi icin tek dosya)."""
    import app.api.v1.hyper as hyper_api
    path = hyper_api._hyper_path(name)
    if Path(str(path) + ".wal").exists():
        from app.storage.hyperfile import HyperFile
        HyperFile.open(path).close()           # WAL'i birlestir
    return path.read_bytes()


def rename_workbook(old: str, new: str) -> str:
    import app.api.v1.hyper as hyper_api
    src, dst = hyper_api._hyper_path(old), hyper_api._hyper_path(new)
    if src != dst:
        dst.unlink(missing_ok=True)
        src.rename(dst)
    return dst.stem


def drop_workbook(name: str) -> None:
    import app.api.v1.hyper as hyper_api
    path = hyper_api._hyper_path(name)
    for p in (path, Path(str(path) + ".wal")):
        p.unlink(missing_ok=True)
