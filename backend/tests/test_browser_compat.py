"""Tarayicidaki DuckDB (duckdb-wasm, DuckDB 1.5.x) .hyper dosyalarini okuyabilmeli.

DuckDB dosya basligi: 8. bayttan itibaren 'DUCK', ardindan depolama surumu (uint64).
Tarayici surumu 64-68 arasini okuyabiliyor; DuckDB 2.0'in varsayilani 999 (okuyamaz)."""
import struct

import duckdb

from app.storage.hyperfile import HyperFile
from app.tools.browser_compat import convert

BROWSER_READABLE = range(64, 69)


def storage_version(path) -> int:
    head = open(path, "rb").read(20)
    assert head[8:12] == b"DUCK"
    return struct.unpack("<Q", head[12:20])[0]


def _workbook(f):
    f.add_dimension("Bölge", ["Ege", "Marmara"])
    f.add_dimension("Ölçü", ["Gelir", "Gider"])
    f.set_cells([({"Bölge": "Ege", "Ölçü": "Gelir"}, 100.0), ({"Bölge": "Ege", "Ölçü": "Gider"}, 60.0)])
    f.set_formula("Ölçü", "Kâr", "Gelir - Gider")


def test_new_workbooks_are_browser_readable(tmp_path):
    p = tmp_path / "yeni.hyper"
    with HyperFile.create(p) as f:
        _workbook(f)
    assert storage_version(p) in BROWSER_READABLE


def test_convert_old_workbook(tmp_path):
    p = tmp_path / "eski.hyper"
    con = duckdb.connect(str(p))          # DuckDB 2.0 varsayilani: tarayici okuyamaz
    con.close()
    p.unlink()
    f = HyperFile(duckdb.connect(str(p)), str(p))
    # HyperFile.create ile ayni tablolar, ama eski (varsayilan) depolama surumuyle
    con = f._con
    con.execute("CREATE TABLE hs_meta (key VARCHAR, value VARCHAR)")
    con.execute("INSERT INTO hs_meta VALUES ('format_version', '1')")
    con.execute("CREATE SEQUENCE hs_id_seq START 1")
    con.execute("CREATE TABLE hs_dimensions (id INTEGER, name VARCHAR NOT NULL, sort_order INTEGER NOT NULL)")
    con.execute("CREATE TABLE hs_members (id INTEGER, dimension_id INTEGER NOT NULL, name VARCHAR NOT NULL, sort_order INTEGER NOT NULL)")
    con.execute("CREATE TABLE hs_cells (value DOUBLE)")
    con.execute("CREATE TABLE hs_formulas (member_id INTEGER, tokens VARCHAR NOT NULL)")
    _workbook(f)
    f.close()
    assert storage_version(p) not in BROWSER_READABLE

    backup = convert(p)
    assert storage_version(p) in BROWSER_READABLE
    assert (tmp_path / "eski.hyper.bak").exists() and backup.endswith(".bak")
    with HyperFile.open(p) as f:
        assert f.formulas() == {"Ölçü": {"Kâr": "Gelir - Gider"}}
        f.add_member("Bölge", "Akdeniz")            # sira (sequence) da tasindi
        piv = f.pivot(rows=["Bölge"], columns=["Ölçü"])
        assert piv["values"][0] == [100.0, 60.0, 40.0]
