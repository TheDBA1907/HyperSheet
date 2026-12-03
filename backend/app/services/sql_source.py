"""SQL Server'dan sorguyla veri alma (tek seferlik).

Kullanici sunucu / veritabani / kullanici / sifre ve bir SELECT sorgusu verir.
Sonuc, yuklenen Excel / CSV gibi bir "yukleme" olarak kaydedilir (JSON satirlari)
ve ayni ice aktarma ekranindan (Dimension / Measure) gecer.

Guvenlik:
  * Sifre hicbir yere kaydedilmez.
  * Yalnizca SELECT / WITH ile baslayan tek bir sorgu kabul edilir; SELECT ... INTO reddedilir.
  * Sorgu bir islem (transaction) icinde calisir ve sonunda geri alinir (ROLLBACK).
  * Asil koruma veritabani tarafindadir: yalniz okuma yetkili bir kullanici kullanin.

Surucu: python-tds (saf Python, isletim sistemine ODBC kurmak gerekmez).
"""

from __future__ import annotations

import datetime as dt
import decimal
import json
import re
import uuid as uuidlib
from pathlib import Path

from app.storage.hyperfile import HyperFileError

MAX_ROWS = 500_000
LOGIN_TIMEOUT = 10
QUERY_TIMEOUT = 300


class SqlSourceError(HyperFileError):
    pass


_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_STRINGS = re.compile(r"'(?:[^']|'')*'")


def check_query(query: str) -> str:
    """Sorgunun tek bir okuma sorgusu oldugunu kontrol eder; temizlenmis sorguyu dondurur."""
    q = (query or "").strip()
    if not q:
        raise SqlSourceError("Sorgu boş")
    bare = _STRINGS.sub("''", _COMMENTS.sub(" ", q)).strip()
    bare = bare.rstrip().rstrip(";").rstrip()
    first = re.match(r"\w+", bare)
    if not first or first.group(0).upper() not in ("SELECT", "WITH"):
        raise SqlSourceError("Yalnızca SELECT (ya da WITH ... SELECT) sorguları çalıştırılabilir")
    if ";" in bare:
        raise SqlSourceError("Tek bir sorgu yazın (; ile ayrılmış birden çok komut çalıştırılmaz)")
    if re.search(r"\bINTO\b", bare, re.IGNORECASE):
        raise SqlSourceError("SELECT ... INTO tablo oluşturur; burada yalnızca okuma yapılır")
    return q.rstrip().rstrip(";")


def _plain(value):
    """SQL degerini JSON'a yazilabilir hale getirir (sayi sayi, tarih metin kalir)."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, dt.datetime):
        if value.time() == dt.time(0, 0) and value.tzinfo is None:
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="minutes")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, uuidlib.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    return str(value)


def _connect(server: str, port: int, database: str, user: str, password: str):
    import pytds   # yalnizca gerektiginde

    return pytds.connect(
        server=server, port=port, database=database, user=user, password=password,
        login_timeout=LOGIN_TIMEOUT, timeout=QUERY_TIMEOUT, autocommit=False,
        appname="HyperSheet",
    )


def run_query(server: str, port: int, database: str, user: str, password: str, query: str,
              max_rows: int = MAX_ROWS) -> tuple[list[str], list[list]]:
    q = check_query(query)
    if not server.strip():
        raise SqlSourceError("Sunucu adresi boş")
    try:
        con = _connect(server.strip(), int(port), database.strip(), user.strip(), password)
    except SqlSourceError:
        raise
    except Exception as error:
        detail = str(error).strip() or type(error).__name__
        raise SqlSourceError(
            f"{server}:{port} adresine bağlanılamadı ({detail}). "
            "Sunucu adresini, portu, kullanıcı adı / şifreyi ve SQL Server'ın açık olduğunu kontrol edin.")
    try:
        cur = con.cursor()
        try:
            cur.execute(q)
            if not cur.description:
                raise SqlSourceError("Sorgu sonuç tablosu döndürmedi")
            headers = [str(d[0] or f"Sütun {i + 1}") for i, d in enumerate(cur.description)]
            rows = []
            while True:
                batch = cur.fetchmany(10_000)
                if not batch:
                    break
                rows.extend([_plain(v) for v in r] for r in batch)
                if len(rows) > max_rows:
                    raise SqlSourceError(
                        f"Sorgu {max_rows:,} satırdan fazla döndürüyor. GROUP BY ile özetleyin ya da WHERE ile daraltın."
                        .replace(",", "."))
        except SqlSourceError:
            raise
        except Exception as error:
            raise SqlSourceError(f"Sorgu çalışmadı: {error}")
    finally:
        try:
            con.rollback()
        except Exception:
            pass
        con.close()
    return headers, rows


def save_rows(path: Path, headers: list[str], rows: list[list], meta: dict) -> None:
    path.write_text(json.dumps({"headers": headers, "rows": rows, "meta": meta}, ensure_ascii=False),
                    encoding="utf-8")
