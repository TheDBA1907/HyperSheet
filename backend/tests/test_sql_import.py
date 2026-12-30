"""SQL Server'dan veri alma: sorgu kontrolu, sonuc -> ayni ice aktarma akisi.

Gercek sunucu yerine sahte baglanti kullanilir."""
import datetime as dt
import decimal

import pytest
from fastapi.testclient import TestClient

import app.api.v1.hyper as hyper_api
from app.local_app import create_local_app

app = create_local_app()
from app.services import sql_source

ROWS = [
    (2013, "January", "Germany", "Bikes", decimal.Decimal("1000.50"), decimal.Decimal("600.25"), dt.datetime(2013, 1, 1)),
    (2013, "January", "France", "Bikes", decimal.Decimal("500.00"), decimal.Decimal("300.00"), dt.datetime(2013, 1, 1)),
    (2013, "February", "Germany", "Clothing", decimal.Decimal("1.234"), decimal.Decimal("1"), dt.datetime(2013, 2, 1)),
]
COLS = ["Yıl", "Ay", "Ülke", "Kategori", "Satış", "Maliyet", "Tarih"]


class FakeCursor:
    def __init__(self, log):
        self.log, self.description, self._rows = log, None, []

    def execute(self, q):
        self.log.append(q)
        self.description = [(c,) for c in COLS]
        self._rows = list(ROWS)

    def fetchmany(self, n):
        out, self._rows = self._rows[:n], self._rows[n:]
        return out


class FakeConnection:
    def __init__(self, log):
        self.log = log

    def cursor(self):
        return FakeCursor(self.log)

    def rollback(self):
        self.log.append("ROLLBACK")

    def close(self):
        self.log.append("CLOSE")


@pytest.fixture
def fake_db(monkeypatch):
    log = []
    monkeypatch.setattr(sql_source, "_connect", lambda *a, **k: FakeConnection(log))
    return log


@pytest.mark.parametrize("q", [
    "SELECT 1",
    "  -- yorum\n select a from t",
    "WITH x AS (SELECT 1 AS a) SELECT a FROM x;",
    "SELECT 'a;b INTO c' AS t",
])
def test_check_query_ok(q):
    sql_source.check_query(q)


@pytest.mark.parametrize("q", [
    "", "DELETE FROM t", "UPDATE t SET a=1", "EXEC sp_who", "DROP TABLE t",
    "SELECT 1; DROP TABLE t", "SELECT * INTO yeni FROM t", "/* SELECT */ DELETE FROM t",
])
def test_check_query_refused(q):
    with pytest.raises(sql_source.SqlSourceError):
        sql_source.check_query(q)


def test_run_query_types_and_rollback(fake_db):
    headers, rows = sql_source.run_query("h", 1433, "db", "u", "p", "SELECT * FROM v")
    assert headers == COLS
    assert rows[0][4] == 1000.5 and isinstance(rows[0][4], float)
    assert rows[0][6] == "2013-01-01"
    assert rows[2][4] == 1.234              # 1.234 binlik ayrac sanilmamali
    assert fake_db[-2:] == ["ROLLBACK", "CLOSE"]


def test_row_limit(fake_db):
    with pytest.raises(sql_source.SqlSourceError):
        sql_source.run_query("h", 1433, "db", "u", "p", "SELECT 1", max_rows=2)
    assert fake_db[-2:] == ["ROLLBACK", "CLOSE"]


@pytest.fixture
def client(tmp_path, monkeypatch, fake_db):
    monkeypatch.setattr(hyper_api, "WORKBOOKS_DIR", tmp_path / "workbooks")
    monkeypatch.setattr(hyper_api, "UPLOADS_DIR", tmp_path / "uploads")
    return TestClient(app)


BODY = {"server": "192.168.1.108", "database": "AdventureWorksDW2025", "user": "u", "password": "p",
        "query": "SELECT * FROM v"}


def test_sql_endpoint_preview_and_commit(client, tmp_path):
    r = client.post("/api/v1/hyper/import/sql", json=BODY)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "sql" and body["row_count"] == 3
    assert body["suggested_name"] == "AdventureWorksDW2025"
    roles = {c["name"]: c["role"] for c in body["columns"]}
    assert roles["Satış"] == "measure" and roles["Yıl"] == "dimension" and roles["Ülke"] == "dimension"
    # sifre hicbir yere yazilmaz
    saved = next((tmp_path / "uploads").iterdir()).read_text(encoding="utf-8")
    assert '"p"' not in saved
    cols = [{"name": c["name"], "role": "ignore" if c["name"] == "Tarih" else c["role"]} for c in body["columns"]]
    r = client.post("/api/v1/hyper/import/commit",
                    json={"upload_id": body["upload_id"], "name": "satis", "columns": cols})
    assert r.status_code == 200, r.text
    model = client.get("/api/v1/hyper/files/satis/model").json()
    dims = {d["name"]: d["members"] for d in model["dimensions"]}
    assert dims["Ülke"] == ["Germany", "France"]
    assert dims["Measures"] == ["Satış", "Maliyet"]


def test_sql_endpoint_refuses_write_query(client):
    r = client.post("/api/v1/hyper/import/sql", json={**BODY, "query": "DELETE FROM DimProduct"})
    assert r.status_code == 400
    assert "SELECT" in r.json()["detail"]


def test_sql_endpoint_connection_error(client, monkeypatch):
    def boom(*a, **k):
        raise OSError("timed out")
    monkeypatch.setattr(sql_source, "_connect", boom)
    r = client.post("/api/v1/hyper/import/sql", json=BODY)
    assert r.status_code == 400 and "bağlanılamadı" in r.json()["detail"]
