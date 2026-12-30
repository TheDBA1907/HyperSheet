"""Export Worksheet: CSV (Turkce Excel) ve TXT (sekme) bicimleri."""
import pytest

from tests.test_hyper_api import client, import_file  # noqa: F401  (fixture)

BODY = {"rows": ["Bölge"], "columns": ["Senaryo", "Measures"], "filters": {}}


def _export(client, fmt):
    client.post("/api/v1/hyper/files/test/formulas",
                json={"dimension": "Measures", "name": "Kâr Marjı", "expression": "(Gelir - Gider) / Gelir"})
    r = client.post(f"/api/v1/hyper/files/test/export?format={fmt}", json=BODY)
    assert r.status_code == 200, r.text
    return r


def test_export_csv(client):  # noqa: F811
    import_file(client)
    r = _export(client, "csv")
    assert r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith("﻿".encode("utf-8"))
    lines = r.content.decode("utf-8-sig").splitlines()
    assert lines[0] == "Bölge;Bütçe / Gelir;Bütçe / Gider;Bütçe / Kâr Marjı;Gerçek / Gelir;Gerçek / Gider;Gerçek / Kâr Marjı"
    assert lines[1] == "Ege;100;60;0,4;90;50;0,444444444444444"
    assert lines[2] == "Marmara;200;120;0,4;;;"          # veri yok = bos


def test_export_txt(client):  # noqa: F811
    import_file(client)
    r = _export(client, "txt")
    lines = r.content.decode("utf-8-sig").splitlines()
    assert lines[0].split("\t")[:2] == ["Bölge", "Bütçe / Gelir"]
    assert lines[1].split("\t")[3] == "0.4"


def test_export_no_columns_and_bad_format(client):  # noqa: F811
    import_file(client)
    r = client.post("/api/v1/hyper/files/test/export?format=csv", json={"rows": ["Bölge"], "columns": [], "filters": {}})
    assert r.content.decode("utf-8-sig").splitlines()[0] == "Bölge;Toplam"
    r = client.post("/api/v1/hyper/files/test/export?format=pdf", json=BODY)
    assert r.status_code == 400
