"""HyperSheet tek dosya veri katmani (DuckDB).

Bir HyperSheet dosyasi (.hyper) tek bir DuckDB dosyasidir. Icinde:

- hs_meta        : dosya bilgisi (format surumu)
- hs_dimensions  : boyutlar (Hesap, Ay, Senaryo, Olcu ...)
- hs_members     : boyut elemanlari (Ocak, Subat ... / Gelir, Gider ...)
- hs_cells       : hucreler. Her boyut icin bir sutun (d_<id>) + value.

Ilkeler (Lotus Improv derslerinden):
- Yapi calisirken degisebilir: boyut/eleman eklemek, silmek, adlandirmak ucuzdur.
- Bir eleman silinince her yerden silinir.
- "Veri yok" (None) ile 0 ayridir. Hucre yoksa deger None'dur.
- Olculer (Gelir, Gider) ayri bir kavram degil, siradan bir boyuttur.

Not: hs_cells'te PRIMARY KEY yok (DuckDB'de dosyayi 10 kat buyutuyor ve
yazmayi yavaslatiyor). Hucre tekilligini bu sinif korur.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

import datetime as dt
import json
import math
import re
import sys

import duckdb
import numpy as np

from app.storage import datelevels
from app.storage import formula as fx

FORMAT_VERSION = "1"

# Tarayicidaki DuckDB (duckdb-wasm) daha eski bir surum; yeni dosyalari onun da okuyabilecegi
# depolama surumuyle yaz. Bkz. kararlar/veri-kullanicida-kalir.md
STORAGE_COMPATIBILITY = "v1.5.0"


def connect_new(path: str):
    """Yeni bir DuckDB dosyasi: tarayici surumuyle uyumlu depolama."""
    return duckdb.connect(path, config={"storage_compatibility_version": STORAGE_COMPATIBILITY})


# How a member (a measure) totals. Not stored = sum, so files made before this choice stay as they are.
TOTALS = ("sum", "average", "none")
# A No total measure over several cells. NaN, not None: a formula that uses it is blank too
# (None counts as 0 in + and -). It leaves pivot() as None.
NO_TOTAL = float("nan")


class _NoRate(float):
    """A dollar amount with a month that has no rate. Stays itself in every calculation, so that a total
    or a formula never shows a part of the amount as if it were all. It leaves pivot() as NO_RATE."""

    def _same(self, *_):
        return self

    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = _same
    __truediv__ = __rtruediv__ = __neg__ = __abs__ = _same


NO_RATE = "no rate"
_NO_RATE = _NoRate("nan")


def _leave(v):
    """A calculated value as pivot() gives it."""
    if isinstance(v, _NoRate):
        return NO_RATE
    return None if v is not None and math.isnan(v) else v


# The name of the measure dimension. Files made before 30 Dec 2026 have a Turkish one.
MEASURE_DIMENSION_NAMES = ("Measures", "Measure names", "HyperSheet Measures")
OLD_MEASURE_DIMENSION_NAMES = ("Ölçü", "Ölçüler", "HyperSheet Ölçü")
GRAND_TOTAL = "Grand Total"

# Columns that hold the year / the month, and the words of a budget / actual dimension (_comparison)
_YEAR_NAME = re.compile(r"yıl|yil|year|sene|dönem|donem|period", re.IGNORECASE)
_MONTH_NAME = re.compile(r"\bay\b|\baylar\b|month|dönem|donem|period", re.IGNORECASE)
_SCENARIO = re.compile(r"gerçek|gercek|bütçe|butce|tahmin|actual|budget|forecast|\bplan\b", re.IGNORECASE)


class HyperFileError(Exception):
    """Kullaniciya gosterilebilecek anlasilir hata."""


class _AskOnce:
    """The connection while one story is worked out: names, formulas and settings are read once.

    The story asks for a dozen small tables and each of them looks up the same names. In the browser
    a query costs about 10 ms, so this is most of the waiting. Numbers (hs_cells) are never kept.
    Only for reading: nothing may be written while it is in use."""

    def __init__(self, con: duckdb.DuckDBPyConnection):
        self._con, self._kept = con, {}

    def execute(self, sql: str, params: Sequence = ()):
        if "hs_cells c" in sql:
            return self._con.execute(sql, params)
        key = (sql, tuple(params))
        if key not in self._kept:
            self._kept[key] = self._con.execute(sql, params).fetchall()
        return _Answer(self._kept[key])


class _Answer:
    def __init__(self, rows: list):
        self._rows = rows

    def fetchall(self) -> list:
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class HyperFile:
    # ------------------------------------------------------------------
    # Dosya acma / kapama
    # ------------------------------------------------------------------

    def __init__(self, con: duckdb.DuckDBPyConnection, path: str):
        self._con = con
        self.path = path
        # Formullerde kullanilabilen piyasa kodlari ve degerleri (API katmani verir).
        # market_value None ise piyasa verisi "veri yok" olarak hesaplanir.
        self.market_codes: frozenset[str] = frozenset()
        self.market_value: Callable[[str], float | None] | None = None
        # Average TCMB dollar rate of each month, {(2026, 1): 43.1}: for USD( ) in formulas
        self.usd_rates: Mapping[tuple[int, int], float] = {}

    @classmethod
    def create(cls, path: str | Path) -> "HyperFile":
        path = str(path)
        if Path(path).exists():
            raise HyperFileError(f"Dosya zaten var: {path}")
        con = connect_new(path)
        con.execute("BEGIN")
        con.execute("CREATE TABLE hs_meta (key VARCHAR, value VARCHAR)")
        con.execute("INSERT INTO hs_meta VALUES ('format_version', ?)", [FORMAT_VERSION])
        con.execute("CREATE SEQUENCE hs_id_seq START 1")
        con.execute("CREATE TABLE hs_dimensions (id INTEGER, name VARCHAR NOT NULL, sort_order INTEGER NOT NULL)")
        con.execute(
            "CREATE TABLE hs_members (id INTEGER, dimension_id INTEGER NOT NULL,"
            " name VARCHAR NOT NULL, sort_order INTEGER NOT NULL)"
        )
        con.execute("CREATE TABLE hs_cells (value DOUBLE)")
        con.execute("CREATE TABLE hs_formulas (member_id INTEGER, tokens VARCHAR NOT NULL)")
        con.execute("COMMIT")
        return cls(con, path)

    @classmethod
    def open(cls, path: str | Path) -> "HyperFile":
        path = str(path)
        if not Path(path).exists():
            raise HyperFileError(f"Dosya bulunamadi: {path}")
        con = duckdb.connect(path)
        try:
            row = con.execute("SELECT value FROM hs_meta WHERE key = 'format_version'").fetchone()
        except duckdb.Error:
            con.close()
            raise HyperFileError(f"Bu bir HyperSheet dosyasi degil: {path}")
        if row is None or row[0] != FORMAT_VERSION:
            con.close()
            raise HyperFileError(f"Desteklenmeyen dosya surumu: {row[0] if row else '?'}")
        # Formul destegi sonradan eklendi: eski dosyalara tabloyu ekle
        con.execute("CREATE TABLE IF NOT EXISTS hs_formulas (member_id INTEGER, tokens VARCHAR NOT NULL)")
        return cls(con, path)

    def close(self) -> None:
        self._con.execute("CHECKPOINT")
        self._con.close()

    def __enter__(self) -> "HyperFile":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Yardimcilar
    # ------------------------------------------------------------------

    def _next_id(self) -> int:
        return self._con.execute("SELECT nextval('hs_id_seq')").fetchone()[0]

    def _dim_id(self, name: str) -> int:
        row = self._con.execute(
            "SELECT id FROM hs_dimensions WHERE lower(name) = lower(?)", [name]
        ).fetchone()
        if row is None:
            raise HyperFileError(f"Boyut bulunamadi: {name}")
        return row[0]

    def _member_id(self, dim_id: int, name: str) -> int:
        row = self._con.execute(
            "SELECT id FROM hs_members WHERE dimension_id = ? AND lower(name) = lower(?)", [dim_id, name]
        ).fetchone()
        if row is None:
            dim_name = self._con.execute("SELECT name FROM hs_dimensions WHERE id = ?", [dim_id]).fetchone()[0]
            raise HyperFileError(f"'{dim_name}' boyutunda eleman bulunamadi: {name}")
        return row[0]

    def _cell_count(self) -> int:
        return self._con.execute("SELECT count(*) FROM hs_cells").fetchone()[0]

    def _all_dim_ids(self) -> list[int]:
        return [r[0] for r in self._con.execute("SELECT id FROM hs_dimensions ORDER BY sort_order").fetchall()]

    def _coords_to_ids(self, coords: Mapping[str, str]) -> dict[int, int]:
        """{'Ay': 'Ocak', ...} -> {dim_id: member_id}. Tum boyutlar verilmeli."""
        ids = {}
        for dim_name, member_name in coords.items():
            dim_id = self._dim_id(dim_name)
            ids[dim_id] = self._member_id(dim_id, member_name)
        missing = set(self._all_dim_ids()) - set(ids)
        if missing:
            names = [self._con.execute("SELECT name FROM hs_dimensions WHERE id = ?", [m]).fetchone()[0] for m in missing]
            raise HyperFileError(f"Hucre icin eksik boyut: {', '.join(sorted(names))}")
        return ids

    def _transaction(self):
        con = self._con

        class _Tx:
            def __enter__(self_inner):
                con.execute("BEGIN")

            def __exit__(self_inner, exc_type, *_):
                con.execute("ROLLBACK" if exc_type else "COMMIT")

        return _Tx()

    # ------------------------------------------------------------------
    # Dosya bilgileri (anahtar/deger)
    # ------------------------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        row = self._con.execute("SELECT value FROM hs_meta WHERE key = ?", [key]).fetchone()
        return None if row is None else row[0]

    def set_meta(self, key: str, value: str | None) -> None:
        if key == "format_version":
            raise HyperFileError("format_version degistirilemez")
        with self._transaction():
            self._con.execute("DELETE FROM hs_meta WHERE key = ?", [key])
            if value is not None:
                self._con.execute("INSERT INTO hs_meta VALUES (?, ?)", [key, value])

    # ------------------------------------------------------------------
    # How a measure totals: sum / average / none (No total)
    # ------------------------------------------------------------------

    def set_totals(self, dimension: str, how: Mapping[str, str]) -> None:
        """{measure: "sum" | "average" | "none"}. Kept by member id: a rename does not lose it."""
        dim_id = self._dim_id(dimension)
        if any(h not in TOTALS for h in how.values()):
            raise HyperFileError("Toplama yalnızca sum, average ya da none olabilir")
        ids = {str(self._member_id(dim_id, m)): h for m, h in how.items() if h != "sum"}
        self.set_meta("totals", json.dumps({"dimension": dim_id, "members": ids}) if ids else None)

    def _totals(self) -> tuple[int | None, dict[int, str]]:
        """(dimension id, {member id: "average" | "none"})"""
        saved = json.loads(self.get_meta("totals") or "null")
        if not saved:
            return None, {}
        alive = {r[0] for r in self._con.execute(
            "SELECT id FROM hs_members WHERE dimension_id = ?", [saved["dimension"]]).fetchall()}
        members = {int(m): h for m, h in saved["members"].items() if int(m) in alive}
        return (saved["dimension"], members) if members else (None, {})

    def totals(self) -> dict[str, str]:
        """{measure: "average" | "none"}; a measure that is not here is summed."""
        return {self._member_name(m): h for m, h in self._totals()[1].items()}

    def _has_row_counts(self) -> bool:
        """hs_cells.n: how many source rows an averaged cell stands for (empty = 1)."""
        return self._con.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name = 'hs_cells' AND column_name = 'n'"
        ).fetchone() is not None

    # ------------------------------------------------------------------
    # Boyutlar
    # ------------------------------------------------------------------

    def dimensions(self) -> list[dict]:
        dims = self._con.execute("SELECT id, name FROM hs_dimensions ORDER BY sort_order").fetchall()
        return [{"name": name, "members": self.members(name)} for _, name in dims]

    def add_dimension(self, name: str, members: Sequence[str] = (), copy_to_all: bool = False) -> None:
        """Yeni boyut ekler.

        Dosyada hucre varsa, mevcut hucreler ilk elemana yerlesir (Improv gibi).
        Bu yuzden o durumda en az bir eleman verilmelidir. copy_to_all: mevcut rakamlar
        her elemana kopyalanir (ör. bir bölgenin bütçesi her bölge için başlangıç olur).
        """
        name = name.strip()
        if not name:
            raise HyperFileError("Boyut adi bos olamaz")
        exists = self._con.execute(
            "SELECT 1 FROM hs_dimensions WHERE lower(name) = lower(?)", [name]
        ).fetchone()
        if exists:
            raise HyperFileError(f"Bu isimde bir boyut zaten var: {name}")
        if self._cell_count() > 0 and not members:
            raise HyperFileError(
                "Dosyada veri var: yeni boyutun en az bir elemani olmali; mevcut veriler o elemana yerlesir"
            )
        with self._transaction():
            dim_id = self._next_id()
            order = self._con.execute("SELECT coalesce(max(sort_order), 0) + 1 FROM hs_dimensions").fetchone()[0]
            self._con.execute("INSERT INTO hs_dimensions VALUES (?, ?, ?)", [dim_id, name, order])
            first_member_id = self._insert_members_bulk(dim_id, members)
            self._con.execute(f"ALTER TABLE hs_cells ADD COLUMN d_{dim_id} INTEGER")
            if first_member_id is not None:
                self._con.execute(f"UPDATE hs_cells SET d_{dim_id} = ?", [first_member_id])
            if copy_to_all and first_member_id is not None:
                columns = [r[0] for r in self._con.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'hs_cells' "
                    "ORDER BY ordinal_position").fetchall()]
                others = [r[0] for r in self._con.execute(
                    "SELECT id FROM hs_members WHERE dimension_id = ? AND id <> ? ORDER BY sort_order",
                    [dim_id, first_member_id]).fetchall()]
                target = f"d_{dim_id}"
                select = ", ".join("?" if c == target else c for c in columns)
                for mid in others:
                    self._con.execute(
                        f"INSERT INTO hs_cells ({', '.join(columns)}) SELECT {select} FROM hs_cells WHERE {target} = ?",
                        [mid, first_member_id])

    def rename_dimension(self, old: str, new: str) -> None:
        dim_id = self._dim_id(old)
        new = new.strip()
        if not new:
            raise HyperFileError("Boyut adi bos olamaz")
        clash = self._con.execute(
            "SELECT 1 FROM hs_dimensions WHERE lower(name) = lower(?) AND id <> ?", [new, dim_id]
        ).fetchone()
        if clash:
            raise HyperFileError(f"Bu isimde bir boyut zaten var: {new}")
        self._con.execute("UPDATE hs_dimensions SET name = ? WHERE id = ?", [new, dim_id])

    def rename_old_measure_dimension(self) -> str | None:
        """"Ölçü" (the name given before) -> "Measures", with the formats and the view that mention it.
        Only the name changes: cells, formulas and totals are kept by id. Returns the new name, or None."""
        old = self.get_meta("measure_dimension")
        names = [n for _, n in self._con.execute("SELECT id, name FROM hs_dimensions").fetchall()]
        if old not in OLD_MEASURE_DIMENSION_NAMES or old not in names:
            return None
        taken = {n.lower() for n in names}
        new = next((n for n in MEASURE_DIMENSION_NAMES if n.lower() not in taken), None)
        if new is None:
            return None

        def renamed(value):
            if isinstance(value, dict):
                return {new if k == old else k: v for k, v in value.items()}
            return [new if v == old else v for v in value] if isinstance(value, list) else value

        with self._transaction():
            self.rename_dimension(old, new)
            for key in ("formats", "layout"):       # {"numbers": {dimension: ...}}, {"rows": [dimension, ...]}
                saved = json.loads(self.get_meta(key) or "null")
                if isinstance(saved, dict):
                    text = json.dumps({part: renamed(v) for part, v in saved.items()}, ensure_ascii=False)
                    self._con.execute("UPDATE hs_meta SET value = ? WHERE key = ?", [text, key])
            self._con.execute("UPDATE hs_meta SET value = ? WHERE key = 'measure_dimension'", [new])
        return new

    def delete_dimension(self, name: str, keep_member: str | None = None) -> None:
        """Boyutu siler.

        Dosyada veri varsa hangi elemanin verisinin kalacagi soylenmeli
        (keep_member). Diger elemanlarin hucreleri silinir.
        """
        dim_id = self._dim_id(name)
        if self._cell_count() > 0 and keep_member is None:
            raise HyperFileError("Dosyada veri var: hangi elemanin verisinin kalacagini secmelisiniz (keep_member)")
        if keep_member is not None and self._member_id(dim_id, keep_member) in self._formula_rows():
            raise HyperFileError(f"'{keep_member}' bir formül; verisi olan bir eleman seçin")
        with self._transaction():
            self._con.execute(
                "DELETE FROM hs_formulas WHERE member_id IN (SELECT id FROM hs_members WHERE dimension_id = ?)", [dim_id]
            )
            if keep_member is not None:
                keep_id = self._member_id(dim_id, keep_member)
                self._con.execute(f"DELETE FROM hs_cells WHERE d_{dim_id} IS DISTINCT FROM ?", [keep_id])
            self._con.execute(f"ALTER TABLE hs_cells DROP COLUMN d_{dim_id}")
            self._con.execute("DELETE FROM hs_members WHERE dimension_id = ?", [dim_id])
            self._con.execute("DELETE FROM hs_dimensions WHERE id = ?", [dim_id])

    # ------------------------------------------------------------------
    # Elemanlar
    # ------------------------------------------------------------------

    def members(self, dimension: str) -> list[str]:
        dim_id = self._dim_id(dimension)
        rows = self._con.execute(
            "SELECT name FROM hs_members WHERE dimension_id = ? ORDER BY sort_order", [dim_id]
        ).fetchall()
        return [r[0] for r in rows]

    def _insert_member(self, dim_id: int, name: str, before_id: int | None = None) -> int:
        """Eleman ekler: sona, ya da before_id'li elemanin hemen onune (Excel'de araya satir eklemek gibi)."""
        name = name.strip()
        if not name:
            raise HyperFileError("Eleman adi bos olamaz")
        clash = self._con.execute(
            "SELECT 1 FROM hs_members WHERE dimension_id = ? AND lower(name) = lower(?)", [dim_id, name]
        ).fetchone()
        if clash:
            raise HyperFileError(f"Bu boyutta ayni isimde eleman zaten var: {name}")
        mid = self._next_id()
        if before_id is None:
            order = self._con.execute(
                "SELECT coalesce(max(sort_order), 0) + 1 FROM hs_members WHERE dimension_id = ?", [dim_id]
            ).fetchone()[0]
        else:
            order = self._con.execute("SELECT sort_order FROM hs_members WHERE id = ?", [before_id]).fetchone()[0]
            self._con.execute(
                "UPDATE hs_members SET sort_order = sort_order + 1 WHERE dimension_id = ? AND sort_order >= ?",
                [dim_id, order],
            )
        self._con.execute("INSERT INTO hs_members VALUES (?, ?, ?, ?)", [mid, dim_id, name, order])
        return mid

    def _insert_members_bulk(self, dim_id: int, names: Sequence[str]) -> int | None:
        """Bos bir boyuta toplu eleman ekler. Ilk elemanin id'sini dondurur."""
        cleaned, seen = [], set()
        for n in names:
            n = str(n).strip()
            if not n:
                raise HyperFileError("Eleman adi bos olamaz")
            if n.lower() in seen:
                raise HyperFileError(f"Bu boyutta ayni isimde eleman zaten var: {n}")
            seen.add(n.lower())
            cleaned.append(n)
        if not cleaned:
            return None
        ids = self._next_ids(len(cleaned))
        incoming = {
            "id": np.array(ids, dtype=np.int32),
            "name": np.array(cleaned, dtype=object),
            "sort_order": np.arange(1, len(cleaned) + 1, dtype=np.int32),
        }
        self._con.register("hs_members_incoming", incoming)
        try:
            self._con.execute(
                "INSERT INTO hs_members SELECT id, ?, name, sort_order FROM hs_members_incoming", [dim_id]
            )
        finally:
            self._con.unregister("hs_members_incoming")
        return ids[0]

    def add_members(self, dimension: str, names: Sequence[str]) -> list[str]:
        """Adds the names that are not there yet, at the end; dates that were in order stay in order."""
        dim_id = self._dim_id(dimension)
        before = self.members(dimension)
        there = {m.lower() for m in before}
        new = [n for n in names if n.lower() not in there]
        if not new:
            return []

        def by_date(name):
            return name == datelevels.EMPTY, name

        after = before + new
        if datelevels.is_date_dimension(after) and before == sorted(before, key=by_date):
            after = sorted(after, key=by_date)
        with self._transaction():
            self._insert_members_bulk(dim_id, new)
            self._con.register("hs_order", {"name": np.array(after, dtype=object),
                                            "place": np.arange(1, len(after) + 1, dtype=np.int32)})
            try:
                self._con.execute("UPDATE hs_members SET sort_order = o.place FROM hs_order o"
                                  " WHERE hs_members.dimension_id = ? AND hs_members.name = o.name", [dim_id])
            finally:
                self._con.unregister("hs_order")
        return new

    def clear_cells(self, where: Mapping[str, Sequence[str]]) -> None:
        """Deletes the numbers of these members ({dimension: members}, all must match); members stay."""
        tests, ids = [], []
        for dimension, names in where.items():
            dim_id = self._dim_id(dimension)
            tests.append(f"d_{dim_id} IN ({', '.join('?' * len(names))})")
            ids += [self._member_id(dim_id, n) for n in names]
        self._con.execute(f"DELETE FROM hs_cells WHERE {' AND '.join(tests)}", ids)

    def _next_ids(self, count: int) -> list[int]:
        rows = self._con.execute("SELECT nextval('hs_id_seq') FROM range(?)", [count]).fetchall()
        return [r[0] for r in rows]

    def add_member(self, dimension: str, name: str, before: str | None = None) -> None:
        """Yeni eleman. before verilirse o elemanin hemen onune eklenir."""
        dim_id = self._dim_id(dimension)
        before_id = self._member_id(dim_id, before) if before else None
        with self._transaction():
            self._insert_member(dim_id, name, before_id)

    def member_usage(self, dimension: str, name: str) -> dict:
        """Silmeden once: kac hucre gider, formul mu, hangi formuller kullaniyor, son eleman mi."""
        dim_id = self._dim_id(dimension)
        mid = self._member_id(dim_id, name)
        cells = self._con.execute(f"SELECT count(value) FROM hs_cells WHERE d_{dim_id} = ?", [mid]).fetchone()[0]
        count = self._con.execute("SELECT count(*) FROM hs_members WHERE dimension_id = ?", [dim_id]).fetchone()[0]
        return {
            "cells": cells,
            "is_formula": mid in self._formula_rows(),
            "used_by": self._formulas_using(mid),
            "last_member": count <= 1,
        }

    def rename_member(self, dimension: str, old: str, new: str) -> None:
        dim_id = self._dim_id(dimension)
        mid = self._member_id(dim_id, old)
        new = new.strip()
        if not new:
            raise HyperFileError("Eleman adi bos olamaz")
        clash = self._con.execute(
            "SELECT 1 FROM hs_members WHERE dimension_id = ? AND lower(name) = lower(?) AND id <> ?",
            [dim_id, new, mid],
        ).fetchone()
        if clash:
            raise HyperFileError(f"Bu boyutta ayni isimde eleman zaten var: {new}")
        self._con.execute("UPDATE hs_members SET name = ? WHERE id = ?", [new, mid])

    def delete_member(self, dimension: str, name: str) -> None:
        """Elemani ve ona ait tum hucreleri her yerden siler."""
        dim_id = self._dim_id(dimension)
        mid = self._member_id(dim_id, name)
        count = self._con.execute("SELECT count(*) FROM hs_members WHERE dimension_id = ?", [dim_id]).fetchone()[0]
        if count <= 1:
            raise HyperFileError(f"'{name}', {dimension} boyutunun son elemanı; silinemez")
        users = self._formulas_using(mid)
        if users:
            raise HyperFileError(f"'{name}' şu formüllerde kullanılıyor: {', '.join(users)}. Önce onları değiştirin ya da silin.")
        with self._transaction():
            self._con.execute(f"DELETE FROM hs_cells WHERE d_{dim_id} = ?", [mid])
            self._con.execute("DELETE FROM hs_formulas WHERE member_id = ?", [mid])
            self._con.execute("DELETE FROM hs_members WHERE id = ?", [mid])

    # ------------------------------------------------------------------
    # Formuller (adlandirilmis, Improv tarzi)
    # ------------------------------------------------------------------

    def _formula_rows(self) -> dict[int, list]:
        """member_id -> tokens"""
        return {mid: json.loads(t) for mid, t in self._con.execute("SELECT member_id, tokens FROM hs_formulas").fetchall()}

    def _member_name(self, mid: int) -> str:
        row = self._con.execute("SELECT name FROM hs_members WHERE id = ?", [mid]).fetchone()
        return row[0] if row else "?"

    def market_codes_used(self) -> set[str]:
        """Formullerde gecen piyasa kodlari."""
        used: set[str] = set()
        for tokens in self._formula_rows().values():
            used |= fx.market_codes(tokens)
        return used

    def _formulas_using(self, mid: int) -> list[str]:
        return [self._member_name(fid) for fid, tokens in self._formula_rows().items() if mid in fx.references(tokens)]

    def formulas(self) -> dict[str, dict[str, str]]:
        """{boyut: {eleman: "Gelir - Gider"}}"""
        out: dict[str, dict[str, str]] = {}
        rows = self._con.execute(
            "SELECT d.name, m.name, f.tokens FROM hs_formulas f JOIN hs_members m ON m.id = f.member_id"
            " JOIN hs_dimensions d ON d.id = m.dimension_id ORDER BY d.sort_order, m.sort_order"
        ).fetchall()
        for dim_name, member_name, tokens in rows:
            out.setdefault(dim_name, {})[member_name] = fx.render(json.loads(tokens), self._member_name)
        return out

    def set_formula(self, dimension: str, name: str, expression: str) -> None:
        """Formul ekler ya da gunceller. Ad, boyutta yeni bir eleman olur.

        Formul ayni boyuttaki elemanlara isimleriyle basvurur.
        """
        dim_id = self._dim_id(dimension)
        name = name.strip()
        if not name:
            raise HyperFileError("Formül adı boş olamaz")
        members = dict(
            (n.lower(), mid)
            for mid, n in self._con.execute("SELECT id, name FROM hs_members WHERE dimension_id = ?", [dim_id]).fetchall()
        )
        existing = members.get(name.lower())
        formulas = self._formula_rows()
        if existing is not None and existing not in formulas:
            raise HyperFileError(f"'{name}' adında verisi olan bir eleman zaten var; formüle başka bir ad verin")
        try:
            tokens = fx.tokenize(expression, members, self.market_codes)
        except fx.FormulaError as error:
            raise HyperFileError(str(error))
        if any(kind == "fn" for kind, _ in tokens) and dim_id != self._measure_dim_id():
            raise HyperFileError("PY, YOY, PM, MOM, YTD ve USD yalnızca ölçülerde kullanılır")
        if fx.converted(tokens) and None in (self._time_dims()[0], self._time_dims()[2]):
            raise HyperFileError("Dolara çevirmek için kitapta yıl (2025, 2026 …) ve ay (Ocak, Şubat …) sütunları gerekir")
        # Dongu kontrolu (kendine ya da dolayli olarak kendine basvuru)
        graph = {fid: fx.references(t) for fid, t in formulas.items()}
        me = existing if existing is not None else -1
        graph[me] = fx.references(tokens)

        def reaches(start, target, seen=()):
            for ref in graph.get(start, ()):
                if ref == target or (ref not in seen and reaches(ref, target, seen + (ref,))):
                    return True
            return False

        if me in graph[me] or reaches(me, me):
            raise HyperFileError("Formül kendine (dolaylı olarak da olsa) başvuramaz")
        compared = {fid: fx.compared(t) for fid, t in {**formulas, me: tokens}.items()}
        with_period = {fid for fid, inside in compared.items() if inside}
        for ref in set().union(*compared.values()):
            if ref in with_period or any(reaches(ref, other) for other in with_period):
                raise HyperFileError("Bir karşılaştırma yeniden karşılaştırılamaz; asıl ölçüyü seçin")
        parsed = {fid: fx.parse(t) for fid, t in {**formulas, me: tokens}.items()}
        for ref in set().union(*(fx.converted(t) for t in {**formulas, me: tokens}.values())):
            if not fx.is_amount(("ref", ref), parsed.get):
                raise HyperFileError("Yalnızca tutarlar dolara çevrilir; oran, birim fiyat ya da karşılaştırma çevrilmez")
        with self._transaction():
            if existing is None:
                existing = self._insert_member(dim_id, name)
            else:
                self._con.execute("DELETE FROM hs_formulas WHERE member_id = ?", [existing])
            self._con.execute("INSERT INTO hs_formulas VALUES (?, ?)", [existing, json.dumps(tokens)])

    def _measure_dim_id(self) -> int | None:
        name = self.get_meta("measure_dimension")
        row = self._con.execute("SELECT id FROM hs_dimensions WHERE lower(name) = lower(?)", [name or ""]).fetchone()
        return row[0] if row else None

    def _with_comparison(self) -> set[int]:
        """Formulas that use PY( ), YOY( ) ... or USD( ), directly or through another formula."""
        rows = self._formula_rows()
        found = {fid for fid, tokens in rows.items() if fx.compared(tokens) or fx.converted(tokens)}
        while found:
            more = {fid for fid, tokens in rows.items() if fid not in found and fx.references(tokens) & found}
            if not more:
                break
            found |= more
        return found

    def delete_formula(self, dimension: str, name: str) -> None:
        dim_id = self._dim_id(dimension)
        mid = self._member_id(dim_id, name)
        if mid not in self._formula_rows():
            raise HyperFileError(f"'{name}' bir formül değil")
        self.delete_member(dimension, name)

    # ------------------------------------------------------------------
    # Hucreler
    # ------------------------------------------------------------------

    def set_cell(self, coords: Mapping[str, str], value: float | None) -> None:
        """Hucreye deger yazar. value=None hucreyi bosaltir (0 yazmaz)."""
        self.set_cells([(coords, value)])

    def set_cells(self, cells: Iterable[tuple[Mapping[str, str], float | None]],
                  row_counts: Sequence[int] | None = None) -> int:
        """Toplu yazma (Excel aktarimi, yapistirma). Yazilan hucre sayisini dondurur.

        Ayni hucre girdide birden fazla kez varsa sonuncusu gecerlidir.
        value=None olan hucreler bosaltilir.
        row_counts: hucrenin kac kaynak satirin ortalamasi oldugu (Average olculer).
        """
        dims = self._con.execute("SELECT id, name FROM hs_dimensions ORDER BY sort_order").fetchall()
        if not dims:
            raise HyperFileError("Once en az bir boyut eklemelisiniz")
        dim_by_name = {name.lower(): (did, name) for did, name in dims}
        members: dict[int, dict[str, int]] = {did: {} for did, _ in dims}
        for mid, did, mname in self._con.execute("SELECT id, dimension_id, name FROM hs_members").fetchall():
            members[did][mname.lower()] = mid

        formula_ids = set(self._formula_rows())
        dim_ids = [did for did, _ in dims]
        columns: dict[int, list[int]] = {did: [] for did in dim_ids}
        values: list[float] = []
        for coords, value in cells:
            seen = set()
            for dim_name, member_name in coords.items():
                hit = dim_by_name.get(str(dim_name).lower())
                if hit is None:
                    raise HyperFileError(f"Boyut bulunamadi: {dim_name}")
                did, real_name = hit
                mid = members[did].get(str(member_name).lower())
                if mid is None:
                    raise HyperFileError(f"'{real_name}' boyutunda eleman bulunamadi: {member_name}")
                if mid in formula_ids:
                    raise HyperFileError(f"'{member_name}' bir formül; değeri hesaplanır, üzerine yazılamaz")
                columns[did].append(mid)
                seen.add(did)
            if len(seen) != len(dim_ids):
                missing = sorted(name for did, name in dims if did not in seen)
                raise HyperFileError(f"Hucre icin eksik boyut: {', '.join(missing)}")
            values.append(np.nan if value is None else float(value))

        if not values:
            return 0
        incoming = {f"d_{did}": np.array(columns[did], dtype=np.int32) for did in dim_ids}
        incoming["value"] = np.array(values, dtype=np.float64)
        incoming["seq"] = np.arange(len(values), dtype=np.int64)

        cols = [f"d_{did}" for did in dim_ids]
        col_list = ", ".join(cols)
        counted = self._has_row_counts()
        given = row_counts is not None and (counted or any(n > 1 for n in row_counts))
        if given:
            incoming["n"] = np.array(row_counts, dtype=np.int32)
            if not counted:
                self._con.execute("ALTER TABLE hs_cells ADD COLUMN n INTEGER")
                counted = True
        with self._transaction():
            self._con.register("hs_incoming_raw", incoming)
            try:
                # NaN = bosalt (None). Ayni hucre birden fazla kez geldiyse sonuncusu kalir.
                self._con.execute(
                    f"CREATE TEMP TABLE hs_incoming AS"
                    f" SELECT {col_list}, CASE WHEN isnan(value) THEN NULL ELSE value END AS value,"
                    f" {'nullif(n, 1)' if given else 'NULL::INTEGER'} AS n"
                    f" FROM hs_incoming_raw"
                    f" QUALIFY row_number() OVER (PARTITION BY {col_list} ORDER BY seq DESC) = 1"
                )
                match = " AND ".join(f"hs_cells.{c} = i.{c}" for c in cols)
                if counted and not given:
                    # typing over an averaged cell keeps its weight; an emptied one is remembered
                    # (value NULL), so Ctrl+Z brings the same average back
                    self._con.execute(
                        "UPDATE hs_incoming SET n = hs_cells.n FROM hs_cells WHERE "
                        + " AND ".join(f"hs_cells.{c} = hs_incoming.{c}" for c in cols))
                self._con.execute(f"DELETE FROM hs_cells USING hs_incoming i WHERE {match}")
                extra = ", n" if counted else ""
                self._con.execute(
                    f"INSERT INTO hs_cells ({col_list}, value{extra})"
                    f" SELECT {col_list}, value{extra} FROM hs_incoming"
                    f" WHERE value IS NOT NULL{' OR n IS NOT NULL' if counted else ''}"
                )
            finally:
                self._con.unregister("hs_incoming_raw")
                self._con.execute("DROP TABLE IF EXISTS hs_incoming")
        return len(values)

    def get_cell(self, coords: Mapping[str, str]) -> float | None:
        ids = self._coords_to_ids(coords)
        if self._with_comparison() & set(ids.values()):
            found = self.pivot(rows=[], filters=coords, totals=False)["values"][0][0]
            return None if found == NO_RATE else found
        formulas = {mid: fx.parse(t) for mid, t in self._formula_rows().items()}

        def value(ids: dict[int, int], depth: int = 0) -> float | None:
            if depth > 50:
                raise HyperFileError("Formüller çok derin iç içe")
            for dim, mid in ids.items():
                if mid in formulas:
                    return fx.evaluate(formulas[mid], lambda ref: value({**ids, dim: ref}, depth + 1), self.market_value)
            where = " AND ".join(f"d_{d} = ?" for d in ids)
            row = self._con.execute(f"SELECT value FROM hs_cells WHERE {where}", list(ids.values())).fetchone()
            return None if row is None else row[0]

        return value(ids)

    # ------------------------------------------------------------------
    # Pivot sorgusu
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Date hierarchy (app/storage/datelevels.py): derived, never stored
    # ------------------------------------------------------------------

    def date_dimensions(self) -> list[str]:
        """Dimensions whose members are all dates (YYYY-MM-DD)."""
        out = []
        for _, name in self._con.execute("SELECT id, name FROM hs_dimensions ORDER BY sort_order").fetchall():
            if datelevels.is_date_dimension(self.members(name)):
                out.append(name)
        return out

    def date_grain(self, dimension: str) -> str:
        """Lowest level of a date dimension: 'Date' (days) or 'Month' (linked month names)."""
        grains = json.loads(self.get_meta("date_grain") or "{}")
        return grains.get(dimension, "Date")

    def calendar_candidates(self) -> list[str]:
        """Dimensions that look like periods (Ocak … Aralık, 2026 Q1 …) and can be linked to the calendar."""
        out = []
        for _, name in self._con.execute("SELECT id, name FROM hs_dimensions ORDER BY sort_order").fetchall():
            ms = self.members(name)
            if not datelevels.is_date_dimension(ms) and datelevels.is_period_dimension(ms):
                out.append(name)
        return out

    def auto_link_calendar(self) -> list[str]:
        """Link every period dimension whose members all carry their year ('Ocak 2026', '2026 Q1').

        That is what the Workbench calendar writes, so a table made with it lands on the
        calendar by itself. Month names without a year still wait for Link to calendar.
        """
        linked = []
        for name in self.calendar_candidates():
            if datelevels.has_years(self.members(name)):
                try:
                    self.link_to_calendar(name, None)
                    linked.append(name)
                except HyperFileError:
                    pass
        return linked

    def link_to_calendar(self, dimension: str, year: int | None, day: int = 1) -> dict[str, str]:
        """Month names -> dates on the built-in calendar ('Ocak' + 2026 -> 2026-01-01).

        Members are renamed to the date, kept in date order; the dimension's lowest level
        becomes Month (Week / Date make no sense for a monthly budget). The saved layout
        moves from the dimension to its Month level. Returns {old name: date}.
        """
        dim_id = self._dim_id(dimension)
        members = self.members(dimension)
        try:
            links, grain = datelevels.period_links(members, year)
        except ValueError as error:
            raise HyperFileError(str(error))
        with self._transaction():
            for old, new in links.items():
                self._con.execute("UPDATE hs_members SET name = ? WHERE id = ?",
                                  [new, self._member_id(dim_id, old)])
            ordered = sorted(self.members(dimension), key=lambda n: (n == datelevels.EMPTY, n))
            for i, name in enumerate(ordered, start=1):
                self._con.execute("UPDATE hs_members SET sort_order = ? WHERE id = ?",
                                  [i, self._member_id(dim_id, name)])
        grains = json.loads(self.get_meta("date_grain") or "{}")
        grains[dimension] = grain
        self.set_meta("date_grain", json.dumps(grains, ensure_ascii=False))
        layout = json.loads(self.get_meta("layout") or "null")
        if isinstance(layout, dict):
            month = datelevels.level_name(dimension, grain)
            for key in ("rows", "columns", "filterDims"):
                layout[key] = [month if d == dimension else d for d in layout.get(key, [])]
            filters = layout.get("filters") or {}
            if dimension in filters:
                labels = []
                for old in filters.pop(dimension):
                    if old in links:
                        label = datelevels.key_label(datelevels.parse(links[old]), grain)[1]
                        labels.append(label)
                if labels:
                    filters[month] = labels
            layout["filters"] = filters
            self.set_meta("layout", json.dumps(layout, ensure_ascii=False))
        return links

    def date_levels(self, dimension: str) -> list[dict]:
        """[{level, name, members}] for Year … Week and Date (fewer for a monthly dimension)."""
        out = []
        for level in datelevels.GRAINS.get(self.date_grain(dimension), datelevels.ALL_LEVELS):
            name = datelevels.level_name(dimension, level)
            out.append({"level": level, "name": name, "members": self.axis_members(name)})
        return out

    # ------------------------------------------------------------------
    # Comparison with last year / last month, year to date (31 Dec 2026)
    # ------------------------------------------------------------------

    def _time_dims(self) -> tuple[int | None, dict[int, int], int | None, dict[int, int]]:
        """The Yıl and Ay columns: (dimension id, {member id: 2026}, dimension id, {member id: 1..12}).

        A year dimension has a year in its name (codes such as 2001 are not years). Month numbers
        need such a name too, month names do not. "(Boş)" and formulas are neither."""
        formulas, measure_dim = set(self._formula_rows()), self._measure_dim_id()
        years, months = [], []
        for did, dname in self._con.execute("SELECT id, name FROM hs_dimensions ORDER BY sort_order").fetchall():
            members = [(mid, n) for mid, n in self._con.execute(
                "SELECT id, name FROM hs_members WHERE dimension_id = ?", [did]).fetchall()
                if mid not in formulas and n != datelevels.EMPTY]
            if did == measure_dim or not members:
                continue
            if _YEAR_NAME.search(dname) and all(re.fullmatch(r"(19|20)\d\d", n) for _, n in members):
                years.append((len(dname), did, {mid: int(n) for mid, n in members}))
            numbers = {mid: datelevels.month_number(n) for mid, n in members}
            named = bool(_MONTH_NAME.search(dname))
            if (None not in numbers.values() and len(set(numbers.values())) == len(numbers)
                    and (named or not any(n.strip().isdecimal() for _, n in members))):
                months.append((not named, len(dname), did, numbers))
        year = min(years, key=lambda y: y[0], default=(0, None, {}))     # Yıl before Model Yılı
        month = min(months, key=lambda m: m[:2], default=(0, 0, None, {}))
        return year[1], year[2], month[2], month[3]

    def time_dimensions(self) -> dict[str, str | None]:
        """{"year": "Yıl", "month": "Ay"}; None = the workbook has no such column."""
        year, _, month, _ = self._time_dims()
        names = dict(self._con.execute("SELECT id, name FROM hs_dimensions").fetchall())
        return {"year": names.get(year), "month": names.get(month)}

    def _measure_leaves(self, mid: int, rows: Mapping[int, list]) -> set[int]:
        """The measures with numbers of their own behind this one."""
        if mid not in rows:
            return {mid}
        return set().union(*(self._measure_leaves(r, rows) for r in fx.references(rows[mid])))

    def usd_measures(self) -> list[str]:
        """Measures that can be converted to dollars; none without year and month columns."""
        measure_dim, time = self._measure_dim_id(), self._time_dims()
        if measure_dim is None or time[0] is None or time[2] is None:
            return []
        parsed = {mid: fx.parse(t) for mid, t in self._formula_rows().items()}
        return [n for mid, n in self._con.execute(
            "SELECT id, name FROM hs_members WHERE dimension_id = ? ORDER BY sort_order", [measure_dim]).fetchall()
            if fx.is_amount(("ref", mid), parsed.get)]

    def _usd_join(self) -> str:
        """Joins the rate of its own month to every cell c, as usd.rate; NULL: the month has none."""
        year_dim, year_of, month_dim, month_of = self._time_dims()
        if year_dim is None or month_dim is None:
            return "LEFT JOIN (SELECT NULL::DOUBLE AS rate) usd ON TRUE"
        lines = [(y, m, float(self.usd_rates[year, month])) for y, year in year_of.items()
                 for m, month in month_of.items() if (year, month) in self.usd_rates]
        ys, ms, rates = ([line[i] for line in lines] for i in range(3))
        return (f"LEFT JOIN (SELECT unnest({ys}::INTEGER[]) AS y, unnest({ms}::INTEGER[]) AS m,"
                f" unnest({rates}::DOUBLE[]) AS rate) usd ON usd.y = c.d_{year_dim} AND usd.m = c.d_{month_dim}")

    def _months_without_rate(self, joins: list[str], where: list[str], params: list) -> list[tuple]:
        """[(place in time, "Ocak 2027")] of the cells that could not be converted."""
        year_dim, year_of, month_dim, month_of = self._time_dims()
        if year_dim is None or month_dim is None:
            return []
        found = self._con.execute(
            f"SELECT DISTINCT c.d_{year_dim}, c.d_{month_dim} FROM hs_cells c {' '.join(joins)}"
            f" WHERE {' AND '.join(where + ['usd.rate IS NULL', 'c.value <> 0'])}", params).fetchall()
        return [((year_of.get(y, 0), month_of.get(m, 0)), f"{self._member_name(m)} {self._member_name(y)}")
                for y, m in found]

    def _comparisons_shown(self, axis_dims: list[int], extra: list[int], extra_members) -> tuple[dict[int, set[str]], set[int]]:
        """{measure compared: {"PY", "YTD" ...}} and the measures inside USD( ), for the measures of this
        table, through formulas too."""
        rows = self._formula_rows()
        measure_dim = self._measure_dim_id()
        if not any(kind == "fn" for t in rows.values() for kind, _ in t) or measure_dim not in axis_dims + extra:
            return {}, set()
        shown = extra_members.get(measure_dim)
        waiting, seen, used, usd = list(rows if shown is None else shown), set(), {}, set()
        while waiting:
            tokens = rows.get(waiting.pop(), [])
            for i, (kind, value) in enumerate(tokens):
                if kind == "fn" and value != fx.USD:
                    used.setdefault(tokens[i + 2][1], set()).add(value)
            usd |= fx.converted(tokens)
            new = fx.references(tokens) - seen
            seen |= new
            waiting += new
        return used, usd

    def _comparison(self, used: dict[int, set[str]], at: dict[int, int], filter_ids, keys_at) -> dict:
        """The other period of a cell. used: {measure compared: ...}; at: {dimension id: place in a key};
        keys_at(place): the member ids that can stand there.

        period_of(kind, key) -> (year, months) or None:
        - one year must be meant: on the axis, or the only one picked. Otherwise nothing to compare;
        - months without any number this year are left out on both sides, so that 2026 up to March is
          compared with the first three months of 2025, not with the whole year. This is looked up in
          the whole workbook (a product with no sale in March still has a March), separately for
          budget and actual;
        - a ratio is not given when last year lacks one of these months.
        """
        year_dim, year_of, month_dim, month_of = self._time_dims()
        measure_dim = self._measure_dim_id()
        scenario = self._scenario_dim({year_dim, month_dim, measure_dim})

        rows = self._formula_rows()

        def leaves(mid: int) -> set[int]:
            return self._measure_leaves(mid, rows)

        col = lambda d: "0" if d is None else f"c.d_{d}"
        filled: dict[tuple[int, int, int], set[int]] = {}       # (scenario, measure, year) -> months
        for s, m, y, mo in self._con.execute(
                f"SELECT DISTINCT {col(scenario)}, {col(measure_dim)}, {col(year_dim)}, {col(month_dim)}"
                f" FROM hs_cells c WHERE c.value <> 0").fetchall():
            if (year_dim is None or y in year_of) and (month_dim is None or mo in month_of):
                filled.setdefault((s, m, year_of.get(y, 0)), set()).add(month_of.get(mo, 0))
        scenarios = {s for s, _, _ in filled}
        picked = {d: set(filter_ids.get(d) or of) for d, of in ((year_dim, year_of), (month_dim, month_of))}
        measures = {base: leaves(base) for base in used}

        def period_of(kind: str, key: tuple):
            def meant(dim, of):
                """The years / months of this cell; None: an item that is not one (a formula, "(Boş)")."""
                if dim in at:
                    return {of[key[at[dim]]]} if key[at[dim]] in of else None
                return {of[m] for m in picked[dim] if m in of}

            years = {0} if year_dim is None else meant(year_dim, year_of)
            if not years or len(years) != 1:
                return None
            year = next(iter(years))
            here = scenarios
            if scenario in at:
                here = leaves(key[at[scenario]])
            elif filter_ids.get(scenario):
                here = set().union(*(leaves(s) for s in filter_ids[scenario]))

            def months_with_numbers(y):
                return set().union(*(filled.get((s, m, y), ()) for s in here for m in measures[key[at[measure_dim]]]))

            now = months_with_numbers(year)
            if month_dim is None:
                return (year - 1, frozenset({0})) if kind in ("PY", "YOY") and year and now else None
            months = meant(month_dim, month_of)
            if kind == "YTD":
                if not months or not now or min(months) > max(now):
                    return None
                return year, frozenset(range(1, min(max(months), max(now)) + 1))
            if not months or not months & now:
                return None
            if kind in ("PY", "YOY"):
                same = months & now
                if not year or (kind == "YOY" and not same <= months_with_numbers(year - 1)):
                    return None
                return year - 1, frozenset(same)
            if len(months) != 1:
                return None                                 # a year has no previous month
            month = next(iter(months))
            if month > 1:
                return year, frozenset({month - 1})
            return (year - 1, frozenset({12})) if year else None

        # Every period the table needs, asked from the data at once
        places = [p for d, p in at.items() if d in (year_dim, month_dim, scenario)]
        known = {}

        def period_known(kind, key):
            """period_of, worked out once for each year, month, scenario and measure."""
            short = (kind, key[at[measure_dim]], *(key[p] for p in places))
            if short not in known:
                known[short] = period_of(kind, key)
            return known[short]

        combos = [()]
        for p in range(len(at)):
            combos = [c + (k,) for c in combos for k in (keys_at(p) if p in places else [0])]
        periods = {}
        for combo in combos:
            for base, kinds in used.items():
                key = list(combo)
                key[at[measure_dim]] = base
                for kind in kinds:
                    period = period_known(kind, tuple(key))
                    if period is not None:
                        periods.setdefault(period, len(periods))
        year_id = {y: m for m, y in year_of.items()}
        month_id = {n: m for m, n in month_of.items()}
        lines = [(n, year_id.get(y, 0), month_id.get(mo, 0)) for (y, months), n in periods.items() for mo in months
                 if (year_dim is None or y in year_id) and (month_dim is None or mo in month_id)]
        on = [f"t.y = c.d_{year_dim}"] * (year_dim is not None) + [f"t.m = c.d_{month_dim}"] * (month_dim is not None)
        join = ("JOIN (SELECT unnest(?::INTEGER[]) AS n, unnest(?::INTEGER[]) AS y, unnest(?::INTEGER[]) AS m, 0 AS zero) t ON "
                + " AND ".join(on)) if on and lines else None
        needed = set().union(*measures.values())
        return {"period_of": period_known, "periods": periods, "time": {at[d] for d in (year_dim, month_dim) if d in at},
                "dims": {year_dim, month_dim}, "join": join, "join_params": [list(c) for c in zip(*lines)],
                "where": f"c.d_{measure_dim} IN ({', '.join(str(m) for m in sorted(needed))})"}

    def _level(self, name: str):
        """'Tarih › Month' -> (dim_id, level, [(key, label)], {member_id: key}) or None."""
        parts = datelevels.split(name)
        if parts is None:
            return None
        dim, level = parts
        dim_id = self._dim_id(dim)
        dates = self._con.execute(
            "SELECT id, name FROM hs_members WHERE dimension_id = ? ORDER BY sort_order", [dim_id]
        ).fetchall()
        if not datelevels.is_date_dimension([n for _, n in dates]):
            raise HyperFileError(f"{dim} bir tarih boyutu değil")
        ordered, mapping = datelevels.level_members(dates, level)
        return dim_id, level, ordered, mapping

    def cell_count(self) -> int:
        return self._con.execute("SELECT count(*) FROM hs_cells").fetchone()[0]

    def axis_members(self, name: str) -> list[str]:
        """Members of a dimension or of a date level, in order."""
        lv = self._level(name)
        if lv is None:
            return self.members(name)
        return [label for _, label in lv[2]]

    def _filter_ids(self, filters: Mapping[str, Sequence[str]]) -> dict[int, set[int]]:
        """Filters -> member ids of real dimensions (a level filter keeps its dates)."""
        filter_ids: dict[int, set[int]] = {}
        for fname, wanted in filters.items():
            lv = self._level(fname)
            if lv is None:
                d = self._dim_id(fname)
                known = {} if len(wanted) < 20 else dict(self._con.execute(     # many days: one question, not one each
                    "SELECT name, id FROM hs_members WHERE dimension_id = ?", [d]).fetchall())
                ids = {known[n] if n in known else self._member_id(d, n) for n in wanted}
            else:
                d, _, ordered, mapping = lv
                keys = {k for k, label in ordered if label in wanted}
                ids = {mid for mid, k in mapping.items() if k in keys}
            filter_ids[d] = filter_ids[d] & ids if d in filter_ids else ids
        return filter_ids

    def cell_rows(self, filters: Mapping[str, Sequence[str]], limit: int = 1000) -> dict:
        """The rows one number of the table is made of. filters: the table's own, narrowed to the cell.

        A formula has no rows of its own: those of the measures it uses are given, and for PY( ), YTD( ) ...
        those of the other period, found the same way as in pivot().

        {"columns": dimension names, "rows": [[member, ..., value]] (at most limit), "count", "total": of all
         rows, "rule": "sum" | "average" | "none" | "mixed" (measures with different rules),
         "average": by the number of source rows, "weighted": some rows stand for several source rows,
         "formulas": {name: text} of the formulas in the cell}
        A cell in dollars gives its rows, "total" and "average" in dollars, and "usd": [[amount in the
        workbook, rate] for each row]; without a rate for one of the months there is no total.
        """
        filter_ids = self._filter_ids(filters)
        tokens = self._formula_rows()
        used: dict[int, set[str]] = {}

        def leaves(mid: int) -> set[int]:
            """The members whose rows of this period are used; the other periods go to `used`."""
            if mid not in tokens:
                return {mid}
            found = set()
            for i, (kind, value) in enumerate(tokens[mid]):
                if kind != "ref":
                    continue
                fn = tokens[mid][i - 2][1] if i > 1 and tokens[mid][i - 2][0] == "fn" else None
                if fn and fn != fx.USD:
                    used.setdefault(value, set()).add(fn)
                if fn in (None, "YOY", "MOM", fx.USD):
                    found |= leaves(value)
            return found

        def picked(ids: dict[int, set[int]]) -> tuple[list[str], list[int]]:
            return ([f"c.d_{d} IN ({', '.join('?' * len(m))})" if m else "FALSE" for d, m in ids.items()],
                    [m for members in ids.values() for m in members])

        plain = {d: set().union(*(leaves(m) for m in mids)) for d, mids in filter_ids.items()}
        where, params = picked(plain)
        chosen = f"({' AND '.join(where) or 'TRUE'})"

        relevant = [d for d, mids in filter_ids.items() if mids & set(tokens)]
        dates = {self._dim_id(d) for d in self.date_dimensions()}
        if used and self._measure_dim_id() in relevant and not dates & set(filter_ids):
            other = self._comparison(used, {d: i for i, d in enumerate(relevant)}, filter_ids,
                                     lambda p: filter_ids[relevant[p]])
            if other["join"]:
                rest = {d: m for d, m in plain.items() if d not in other["dims"] and d != self._measure_dim_id()}
                more, more_params = picked(rest)
                chosen += (f" OR c.rowid IN (SELECT c.rowid FROM hs_cells c {other['join']}"
                           f" WHERE {' AND '.join([other['where']] + more)})")
                params += [*other["join_params"], *more_params]

        dims = self._con.execute("SELECT id, name FROM hs_dimensions ORDER BY sort_order").fetchall()
        n = "coalesce(c.n, 1)" if self._has_row_counts() else "1"
        source = f"FROM hs_cells c WHERE c.value IS NOT NULL AND ({chosen})"
        in_cell, waiting = set(), [m for mids in filter_ids.values() for m in mids if m in tokens]
        while waiting:                                      # the formulas of the cell, and those they use
            mid = waiting.pop()
            in_cell.add(mid)
            waiting += [r for r in fx.references(tokens[mid]) if r in tokens and r not in in_cell]
        usd = any(fx.converted(tokens[m]) for m in in_cell)
        rate = self._usd_join() if usd else ""
        value = "(CASE WHEN c.value = 0 THEN 0 ELSE c.value / usd.rate END)" if usd else "c.value"
        count, total, weighted, weights, unknown = self._con.execute(
            f"SELECT count(*), sum({value}), sum({value} * {n}), sum({n}), count(*) - count({value})"
            f" FROM (SELECT * {source}) c {rate}", params).fetchone()
        if unknown:
            total = weighted = None
        rows = self._con.execute(
            f"SELECT {''.join(f'm{d}.name, ' for d, _ in dims)}{value}{', c.value, usd.rate' if usd else ''}"
            f" FROM (SELECT * {source}) c {rate} "
            + " ".join(f"JOIN hs_members m{d} ON m{d}.id = c.d_{d}" for d, _ in dims)
            + f" ORDER BY {', '.join(f'm{d}.sort_order' for d, _ in dims) or '1'} LIMIT {int(limit)}", params).fetchall()

        total_dim, how = self._totals()
        rule = "sum"
        if how:
            measures = {r[0] for r in self._con.execute(f"SELECT DISTINCT c.d_{total_dim} {source}", params).fetchall()}
            rules = {how.get(m, "sum") for m in measures}
            if rules - {"sum"}:
                rule = rules.pop() if len(measures) == 1 else "mixed"
        texts = self.formulas()
        names = {d: name for d, name in dims}
        return {
            "columns": [name for _, name in dims],
            "rows": [list(r[:len(dims) + 1]) for r in rows],
            "usd": [list(r[len(dims) + 1:]) for r in rows] if usd else None,
            "count": count,
            "total": total,
            "rule": rule,
            "average": weighted / weights if count and weighted is not None else None,
            "weighted": bool(count) and weights != count,
            "formulas": {self._member_name(m): texts[names[d]][self._member_name(m)]
                         for d in relevant for m in sorted(filter_ids[d] & set(tokens))},
        }

    # ------------------------------------------------------------------
    # The story of one number: the right panel of the Workbook (31 Dec 2026, item 15)
    # ------------------------------------------------------------------

    def _story_time(self, ids: dict[int, set[int]], leaves) -> dict | None:
        """Years and months behind a cell, from the Yıl and Ay columns or else from a date column.

        None when there is no year to tell a story by, or the cell is a piece of a month (a day, a week).
        {"dims": time dimension ids, "years": of the cell, "months": of the cell, "month_names",
         "filled": {year: months with numbers}, "pick"(years, months, cut) -> filters, "axis": name,
         "last": last date with a number (date column with days only)}
        """
        measure_dim = self._measure_dim_id()
        names = dict(self._con.execute("SELECT id, name FROM hs_dimensions").fetchall())
        year_dim, year_of, month_dim, month_of = self._time_dims()
        dated = set(self.date_dimensions())
        dates = [d for d in names if names[d] in dated]
        date_dim = next((d for d in dates if d in ids), None)
        if date_dim is None and year_dim is None:
            date_dim = next(iter(dates), None)
        if (date_dim is None and year_dim is None) or (
                date_dim is not None and {year_dim, month_dim} & set(ids)) or sum(d in ids for d in dates) > 1:
            return None
        where = ["c.value <> 0"]
        for d in (measure_dim, self._scenario_dim({year_dim, month_dim, measure_dim, *dates})):
            if ids.get(d):
                where.append(f"c.d_{d} IN ({', '.join(str(m) for m in sorted(set().union(*(leaves(i) for i in ids[d]))))})")

        def distinct(cols):
            return self._con.execute(f"SELECT DISTINCT {cols} FROM hs_cells c WHERE {' AND '.join(where)}").fetchall()

        filled: dict[int, set[int]] = {}
        if date_dim is None:
            chosen = {year_of[m] for m in ids.get(year_dim) or year_of if m in year_of}
            if month_dim in ids and not ids[month_dim] <= set(month_of):
                return None                                 # "(Boş)" or a formula on Ay
            months = {month_of[m] for m in ids.get(month_dim) or month_of if m in month_of} or {0}
            for y, m in distinct(f"c.d_{year_dim}, {'0' if month_dim is None else f'c.d_{month_dim}'}"):
                if y in year_of and (month_dim is None or m in month_of):
                    filled.setdefault(year_of[y], set()).add(month_of.get(m, 0))
            label = {m: n for d in (year_dim, month_dim) for m, n in self._con.execute(
                "SELECT id, name FROM hs_members WHERE dimension_id = ?", [d]).fetchall()}
            year_name = {y: label[m] for m, y in year_of.items()}
            month_name = {n: label[m] for m, n in month_of.items()}

            def pick(years, picked, cut=None):
                out = {names[year_dim]: [year_name[y] for y in years]}
                if month_dim is not None:
                    out[names[month_dim]] = [month_name[m] for m in sorted(picked)]
                return out

            return {"dims": {year_dim, month_dim}, "years": chosen, "months": months, "month_names": month_name,
                    "all_months": set(month_name) or {0}, "filled": filled, "pick": pick, "axis": names[year_dim],
                    "all_years": set(year_name), "last": None}

        name = names[date_dim]
        days = {mid: day for mid, n in self._con.execute(
            "SELECT id, name FROM hs_members WHERE dimension_id = ?", [date_dim]).fetchall()
            if (day := datelevels.parse(n))}
        cell = [days[m] for m in ids.get(date_dim) or days if m in days]
        chosen, months = {d.year for d in cell}, {d.month for d in cell}
        whole = sum(d.year in chosen and d.month in months for d in days.values())
        if not cell or whole != len(cell):
            return None
        last = None
        for (mid,) in distinct(f"c.d_{date_dim}"):
            if mid in days:
                filled.setdefault(days[mid].year, set()).add(days[mid].month)
                last = max(last or days[mid], days[mid])
        if all(d.day == 1 for d in days.values()):
            last = None                                     # months, not days

        def pick(years, picked, cut=None):
            """cut (month, day): of that month only the days up to it."""
            found = {d for d in days.values() if d.year in years and d.month in picked}
            if cut:
                return {name: sorted(d.isoformat() for d in found if (d.month, d.day) <= cut)}
            return {datelevels.level_name(name, "Month"): sorted({datelevels.key_label(d, "Month")[1] for d in found})}

        return {"dims": {date_dim}, "years": chosen, "months": months, "filled": filled, "pick": pick,
                "month_names": dict(enumerate(datelevels.MONTHS_TR, 1)), "all_months": set(range(1, 13)),
                "axis": datelevels.level_name(name, "Year"), "all_years": {d.year for d in days.values()}, "last": last}

    def cell_story(self, filters: Mapping[str, Sequence[str]], year: int | None = None, top: int = 8) -> dict:
        """What the right panel tells about one number of the table. filters: as in cell_rows();
        year: the same cell in another year.

        Every value comes from pivot(), so an average, a No total measure and a formula keep their own
        rule. Last year follows the rule of YoY (_comparison): the same months, and nothing when last
        year lacks one of them. With days in the data, an unfinished month is compared up to the same day.
        A comparison (Gelir YoY %) tells the story of the measure it compares.

        {"measure", "place": other names of the cell, "when": "Ocak 2026", "year", "value",
         "change": {"before", "when"} | None, "months": "Ocak" ("" = whole years),
         "years": [{"year", "value", "only": "Ocak–Mart" when some of the months have no numbers}],
         "parts": [{"dimension", "adds_up", "items": [{"name", "now", "before"}], "rest": {"count", ...} | None}],
         "growth": {"dimension", "items": [{"name", "growth"}], slowest first} | None,
         "no_rate": months without a dollar rate, for a measure in dollars}
        """
        con, self._con = self._con, _AskOnce(self._con)
        try:
            return self._cell_story({k: list(v) for k, v in filters.items() if v}, year, top)
        finally:
            self._con = con

    def _cell_story(self, filters: dict[str, list[str]], year: int | None, top: int) -> dict:
        ids = self._filter_ids(filters)
        tokens = self._formula_rows()
        dims = self._con.execute("SELECT id, name FROM hs_dimensions ORDER BY sort_order").fetchall()
        names, measure_dim = dict(dims), self._measure_dim_id()

        def leaves(mid: int) -> set[int]:
            return set().union(*(leaves(r) for r in fx.references(tokens[mid]))) if mid in tokens else {mid}

        measure = None
        if measure_dim is not None:
            shown = ids.get(measure_dim) or {m for m, in self._con.execute(
                "SELECT id FROM hs_members WHERE dimension_id = ?", [measure_dim]).fetchall()}
            if len(shown) == 1:
                mid = next(iter(shown))
                while mid in tokens and [k for k, _ in tokens[mid]] == ["fn", "(", "ref", ")"] and fx.compared(tokens[mid]):
                    mid = tokens[mid][2][1]
                measure = self._member_name(mid)
                filters = {k: v for k, v in filters.items() if k.lower() != names[measure_dim].lower()}
                filters[names[measure_dim]], ids[measure_dim] = [measure], {mid}

        time = self._story_time(ids, leaves)

        def dim_of(name):
            level = datelevels.split(name)
            return self._dim_id(level[0] if level else name)

        rest = {k: v for k, v in filters.items() if not time or dim_of(k) not in time["dims"]}
        now, before, when, change_when, years = filters, None, "", "", []
        if time:
            months, filled = time["months"], time["filled"]
            own = next(iter(time["years"])) if len(time["years"]) == 1 else None
            year = year if year in time["all_years"] else own

            def label(some: set[int], y: int | None = None) -> str:
                """Ocak 2026, Ocak–Mart 2026, 2026; without y the months alone."""
                listed = sorted(some)
                if some == {0} or (y and some >= time["all_months"]):
                    text = ""
                elif len(listed) > 1 and listed == list(range(listed[0], listed[-1] + 1)):
                    text = f"{time['month_names'][listed[0]]}–{time['month_names'][listed[-1]]}"
                elif len(listed) > 3:
                    text = f"{len(listed)} months"
                else:
                    text = ", ".join(time["month_names"][m] for m in listed)
                return " ".join(p for p in (text, str(y) if y else "") if p)

            when = label(months, year) if year or months < time["all_months"] else ""
            if year:
                now = {**rest, **time["pick"]([year], months)}
                same = months & filled.get(year, set())
                if same and same <= filled.get(year - 1, set()):
                    last, cut = time["last"], None
                    if last and last.year == year and last.month in same and (last + dt.timedelta(1)).month == last.month:
                        cut = (last.month, last.day)
                    earlier = time["pick"]([year - 1], same, cut)
                    if all(earlier.values()):
                        before = {**rest, **earlier}
                        change_when = label(same, year - 1)
                        if cut:
                            change_when += f" (up to {last.day} {time['month_names'][last.month]})"
            shown_years = sorted(time["all_years"] if year else time["years"])
            line = {**rest, **time["pick"](shown_years, months)}
            found = self.pivot(rows=[time["axis"]], filters=line, totals=False)
            by_year = {h[0]: v[0] for h, v in zip(found["row_headers"], found["values"]) if v[0] != NO_RATE}
            for y in shown_years:
                there, last = months & filled.get(y, set()), time["last"]
                only = label(there) if there and there < months else None
                if last and y == last.year and last.month in there and (last + dt.timedelta(1)).month == last.month:
                    only = f"up to {last.day} {time['month_names'][last.month]}"
                years.append({"year": y, "value": by_year.get(str(y)), "only": only})

        no_rate: list[str] = []

        def number(where) -> float | None:
            found = self.pivot(rows=[], filters=where, totals=False)
            no_rate.extend(m for m in found.get("no_rate", ()) if m not in no_rate)
            return None if found["values"][0][0] == NO_RATE else found["values"][0][0]

        def split_by(dim_name: str, where) -> dict[str, float]:
            found = self.pivot(rows=[dim_name], filters=where, totals=False)
            return {h[0]: v[0] for h, v in zip(found["row_headers"], found["values"])
                    if v[0] is not None and v[0] != NO_RATE}

        value = number(now)
        was = number(before) if before else None
        dated = set(self.date_dimensions())
        averaged = bool(ids.get(measure_dim, set()) & set(self._totals()[1]))
        skip = {measure_dim, *(time["dims"] if time else ()), *(d for d, n in dims if n in dated)}
        parts, growth = [], None
        for did, name in dims:
            members = {self_id: n for self_id, n in self._con.execute(
                "SELECT id, name FROM hs_members WHERE dimension_id = ?", [did]).fetchall()}
            own_formulas = {n for m, n in members.items() if m in tokens}
            if did in skip or not 2 <= len(ids.get(did) or set(members) - set(tokens)) <= 5000:
                continue
            here = split_by(name, now)
            then = split_by(name, before) if before else {}
            if did not in ids:                              # a formula such as Fark is not a piece of the number
                here = {n: v for n, v in here.items() if n not in own_formulas}
                then = {n: v for n, v in then.items() if n not in own_formulas}
            if not here:
                continue
            total = sum(here.values())
            adds_up = (not averaged and value is not None
                       and abs(total - value) <= 1e-6 * max(1.0, abs(value), sum(map(abs, here.values()))))
            order = sorted(here, key=lambda n: -here[n])
            if adds_up:
                order += [n for n in then if n not in here]     # sold last year, nothing now
            rows = [{"name": n, "now": here.get(n), "before": then.get(n)} for n in order]
            keep, others = (rows, []) if len(rows) <= top + 4 else (rows[:top], rows[top:])
            parts.append({"dimension": name, "adds_up": adds_up, "items": keep, "rest": {
                "count": len(others),
                "now": sum(r["now"] or 0 for r in others) if adds_up else None,
                "before": sum(r["before"] or 0 for r in others) if adds_up and before else None,
            } if others else None})
            grown = sorted(({"name": n, "growth": (here[n] - then[n]) / abs(then[n])} for n in here if then.get(n)),
                           key=lambda g: g["growth"])
            if len(grown) >= 3 and len(grown) > len(growth["items"] if growth else ()):
                growth = {"dimension": name, "items": grown}

        place = []
        for k, v in rest.items():
            if dim_of(k) != measure_dim:
                place.append(v[0] if len(v) == 1 else f"{k}: {len(v)} items")
        return {
            "measure": measure, "place": place, "when": when, "year": year if time else None, "value": value,
            "change": None if was is None or value is None else {"before": was, "when": change_when},
            "months": label(months) if time and months < time["all_months"] else "",
            "years": years, "parts": parts, "growth": growth, "no_rate": no_rate,
        }

    def _scenario_dim(self, others: set) -> int | None:
        """The dimension of budget and actual, or None."""
        for did, in self._con.execute("SELECT id FROM hs_dimensions ORDER BY sort_order").fetchall():
            if did not in others and any(_SCENARIO.search(n) for n, in self._con.execute(
                    "SELECT name FROM hs_members WHERE dimension_id = ?", [did]).fetchall()):
                return did
        return None

    def pivot(
        self,
        rows: Sequence[str],
        columns: Sequence[str] = (),
        filters: Mapping[str, str | Sequence[str]] | None = None,
        max_cells: int | None = None,
        totals: bool = True,
    ) -> dict:
        """Satir/sutun boyutlarina gore toplam tablosu.

        rows, columns: boyut adlari ya da tarih seviyeleri ("Tarih › Month").
        Kullanilmayan boyutlar toplanir, filters ile belli elemanlara daraltilabilir.
        Veri olmayan hucreler None'dur (0 degil).
        Average olcu: kaynak satirlarin ortalamasi. No total olcu: birden cok hucreyi kapsayan
        yerde bos (None).

        Donus:
          {"row_headers": [[...], ...], "column_headers": [[...], ...],
           "values": [[...], ...],
           "row_subtotals": gruplarin toplamlari (satirda birden cok boyut varsa),
           "grand_total": {"row_headers", "values"}: en alttaki satir(lar),
           "no_rate": dolar kuru olmayan aylar ("Ocak 2027"), varsa. Boyle bir ayi iceren dolar
                      hucresi ve toplami NO_RATE'tir, eksik bir toplam degil}
        totals=False: yalniz tablo, toplam satirlari yok.
        """
        filters = {k: ([v] if isinstance(v, str) else list(v)) for k, v in (filters or {}).items()}
        used = list(rows) + list(columns)
        if len({u.lower() for u in used}) != len(used):
            raise HyperFileError("Bir boyut hem satirda hem sutunda olamaz")

        # Axis items: ("dim", dim_id) or ("level", dim_id, ordered, mapping)
        def item(name):
            lv = self._level(name)
            if lv is None:
                return ("dim", self._dim_id(name), name)
            return ("level", lv[0], name, lv[2], lv[3])

        row_items = [item(r) for r in rows]
        col_items = [item(c) for c in columns]
        axis_items = row_items + col_items

        filter_ids = self._filter_ids(filters)

        formulas = {mid: fx.parse(t) for mid, t in self._formula_rows().items()}
        formula_dims: dict[int, set[int]] = {}
        if formulas:
            for mid, did in self._con.execute(
                f"SELECT id, dimension_id FROM hs_members WHERE id IN ({', '.join('?' * len(formulas))})", list(formulas)
            ).fetchall():
                formula_dims.setdefault(did, set()).add(mid)
        plain_axis_dims = [it[1] for it in axis_items if it[0] == "dim"]
        relevant = [d for d in formula_dims
                    if d in plain_axis_dims or (filter_ids.get(d, set()) & formula_dims[d])]
        extra = [d for d in relevant if d not in plain_axis_dims]

        # Measures that are not summed: group by the measure dimension, so each keeps its own rule
        total_dim, how = self._totals()
        extra_members = filter_ids
        if total_dim is not None and total_dim not in plain_axis_dims:
            shown = filter_ids.get(total_dim)
            if shown is None:
                shown = {r[0] for r in self._con.execute(
                    "SELECT id FROM hs_members WHERE dimension_id = ?", [total_dim]).fetchall()} - set(formulas)
            if total_dim in extra:
                pass                    # a picked formula may use a measure that is not summed
            elif shown & set(how):
                extra.append(total_dim)
                extra_members = {**filter_ids, total_dim: shown}
            else:
                how = {}

        # SQL: group by each axis item (+ formula dims not on the axes)
        joins, exprs, params = [], [], []
        for n, it in enumerate(axis_items):
            if it[0] == "dim":
                exprs.append(f"c.d_{it[1]}")
            else:
                mids = list(it[4].keys())
                keys = [it[4][m] for m in mids]
                # our own numbers, written into the text: hundreds of days as parameters are slow in the browser
                joins.append(f"JOIN (SELECT unnest({mids}::INTEGER[]) AS mid, unnest({keys}::INTEGER[]) AS k) lv{n} "
                             f"ON lv{n}.mid = c.d_{it[1]}")
                exprs.append(f"lv{n}.k")
        exprs += [f"c.d_{d}" for d in extra]
        where = []
        for d, mids in filter_ids.items():
            if d in relevant:
                continue
            where.append(f"c.d_{d} IN ({', '.join('?' * len(mids))})" if mids else "FALSE")
            params += list(mids)
        counted = bool(how) and self._has_row_counts()

        no_rate: dict[tuple, str] = {}

        def grouped(joins, exprs, where, params, usd=None) -> dict[tuple, float | None]:
            """{key: value}, each measure by its own rule. usd: the measures to give in dollars, alone."""
            value = "c.value"
            if usd is not None:
                joins = joins + [self._usd_join()]
                where = where + [f"c.d_{self._measure_dim_id()} IN ({', '.join(map(str, sorted(usd)))})"]
                value = "(CASE WHEN c.value = 0 THEN 0 ELSE c.value / usd.rate END)"
            if counted:
                where = where + ["c.value IS NOT NULL"]
            where_sql = f"WHERE {' AND '.join(where)}" if where else ""
            missing = "coalesce(bool_or(usd.rate IS NULL AND c.value <> 0), FALSE)" if usd is not None else "FALSE"
            select = ", ".join(exprs + [missing, f"sum({value})"])
            if how:
                weight = "coalesce(c.n, 1)" if counted else "1"
                select += f", max({value}), count(c.value), sum({value} * {weight}), sum({weight})"
            group = f"GROUP BY {', '.join(exprs)}" if exprs else ""
            result = self._con.execute(
                f"SELECT {select} FROM hs_cells c {' '.join(joins)} {where_sql} {group}", params
            ).fetchall()
            if any(r[len(exprs)] for r in result):
                no_rate.update(self._months_without_rate(joins, where, params))
            if not how:
                return {tuple(r[:-2]): _NO_RATE if r[-2] else r[-1] for r in result}
            at = (next(i for i, it in enumerate(axis_items) if it[0] == "dim" and it[1] == total_dim)
                  if total_dim in plain_axis_dims else len(axis_items) + extra.index(total_dim))
            out = {}
            for r in result:
                key = tuple(r[:-6])
                total, only, count, weighted, weights = r[-5:]
                rule = how.get(key[at])
                if r[-6]:
                    out[key] = _NO_RATE
                elif rule is None:
                    out[key] = total
                elif count == 1:
                    out[key] = only
                elif rule == "average":
                    out[key] = weighted / weights
                else:
                    out[key] = NO_TOTAL
            return out

        lookup = grouped(joins, exprs, where, params)

        def members_of(it) -> list[tuple]:
            if it[0] == "dim":
                ms = self._con.execute(
                    "SELECT id, name FROM hs_members WHERE dimension_id = ? ORDER BY sort_order", [it[1]]
                ).fetchall()
                filt = filter_ids.get(it[1])
                return [m for m in ms if filt is None or m[0] in filt]
            ordered, mapping = it[3], it[4]
            filt = filter_ids.get(it[1])
            if filt is not None:
                allowed = {mapping[m] for m in filt if m in mapping}
                ordered = [kv for kv in ordered if kv[0] in allowed]
            return list(ordered)

        def axis(items: list) -> list[tuple]:
            """Eksen basliklari: elemanlarin kombinasyonlari, sirali.

            Ayni tarih boyutundan birden cok seviye (Year, Month, Date ...) ayni eksendeyse
            yalniz gercekten var olan kombinasyonlar kalir (Ocak 2026 yalniz 2026'nin altinda).
            """
            combos: list[tuple] = [()]
            for it in items:
                combos = [c + (m,) for c in combos for m in members_of(it)]
            by_dim: dict[int, list[int]] = {}
            for pos, it in enumerate(items):
                by_dim.setdefault(it[1], []).append(pos)
            for d, positions in by_dim.items():
                if len(positions) < 2:
                    continue
                dates = self._con.execute("SELECT id FROM hs_members WHERE dimension_id = ?", [d]).fetchall()
                valid = set()
                for (mid,) in dates:
                    valid.add(tuple(mid if items[p][0] == "dim" else items[p][4].get(mid) for p in positions))
                combos = [c for c in combos if tuple(c[p][0] for p in positions) in valid]
            return combos

        # Two or more dimensions on one axis (Dept × Kişi × Tarih): only the combinations
        # that have data, like an Excel pivot — not every member with every member.
        # (One dimension alone keeps all its members, so empty months can still be typed in.)
        n_rows = len(row_items)
        data_keys = [k[:len(axis_items)] for k in lookup]
        formula_member_ids = set(formulas)

        def data_axis(items: list, start: int) -> list[tuple]:
            ranks, labels = [], []
            for it in items:
                ms = members_of(it)
                ranks.append({m[0]: i for i, m in enumerate(ms)})
                labels.append(dict(ms))
            # positions on a dimension that has formula members: those members have no
            # cells of their own, so they join every data combination
            fpos = [p for p, it in enumerate(items)
                    if it[0] == "dim" and it[1] in formula_dims]
            seen = set()
            for key in data_keys:
                part = key[start:start + len(items)]
                # a measure that is not picked still tells where a picked formula has a row
                if all(part[p] in ranks[p] or p in fpos for p in range(len(items))):
                    seen.add(part)
            if fpos:
                expanded = set()
                for part in seen:
                    variants = [part]
                    for p in fpos:
                        fmids = [m for m in ranks[p] if m in formula_member_ids]
                        variants += [v[:p] + (m,) + v[p + 1:] for v in list(variants) for m in fmids]
                    expanded.update(v for v in variants if all(v[p] in ranks[p] for p in fpos))
                seen = expanded
            ordered = sorted(seen, key=lambda t: tuple(ranks[p][t[p]] for p in range(len(items))))
            return [tuple((mid, labels[p][mid]) for p, mid in enumerate(t)) for t in ordered]

        row_axis = data_axis(row_items, 0) if len(row_items) > 1 else axis(row_items)
        col_axis = data_axis(col_items, n_rows) if len(col_items) > 1 else axis(col_items)
        if max_cells is not None and len(row_axis) * max(len(col_axis), 1) > max_cells:
            raise HyperFileError(
                f"Tablo çok büyük ({len(row_axis) * max(len(col_axis), 1):,} hücre). "
                "Bir boyutu filtreye taşıyın ya da eleman seçin.".replace(",", "."))

        if not extra and not relevant:
            values = [
                [lookup.get(tuple(m[0] for m in ra) + tuple(m[0] for m in ca)) for ca in col_axis]
                for ra in row_axis
            ]
        else:
            other = None
            used, in_usd = self._comparisons_shown(plain_axis_dims, extra, extra_members)
            tokens = self._formula_rows()
            in_usd = set().union(*(self._measure_leaves(m, tokens) for m in in_usd))
            usd_lookup = grouped(joins, exprs, where, params, in_usd) if in_usd else {}
            if used and not joins:
                at = {d: i for i, d in enumerate(plain_axis_dims + extra)}
                axis_keys = [tuple(m[0] for m in a) for a in row_axis], [tuple(m[0] for m in a) for a in col_axis]

                def keys_at(p):
                    if p < n_rows:
                        return {k[p] for k in axis_keys[0]}
                    if p < len(axis_items):
                        return {k[p - n_rows] for k in axis_keys[1]}
                    return extra_members[extra[p - len(axis_items)]]

                other = self._comparison(used, at, filter_ids, keys_at)
                dates = {self._dim_id(d) for d in self.date_dimensions()}
                if dates & (set(at) | set(filter_ids)):
                    other = None        # a date on the table cuts the other period away: no number, not a wrong one
            if other:
                other["lookup"], other["usd"] = {}, {}
                if other["join"]:
                    where, params = [other["where"]], list(other["join_params"])
                    for d, mids in filter_ids.items():
                        if d not in relevant and d not in other["dims"]:
                            where.append(f"c.d_{d} IN ({', '.join('?' * len(mids))})" if mids else "FALSE")
                            params += list(mids)
                    # the year and month places of the key are 0; the number of the period stands at the end
                    places = ["t.zero" if i in other["time"] else e for i, e in enumerate(exprs)]
                    other["lookup"] = grouped([other["join"]], places + ["t.n"], where, params)
                    if in_usd:
                        other["usd"] = grouped([other["join"]], places + ["t.n"], where, params, in_usd)
            values = self._pivot_with_formulas(lookup, row_axis, col_axis, extra, extra_members, formulas, other,
                                               usd_lookup)
        if how or no_rate:
            values = [[_leave(v) for v in line] for line in values]
        out = {
            "row_headers": [[m[1] for m in ra] for ra in row_axis],
            "column_headers": [[m[1] for m in ca] for ca in col_axis],
            "values": values,
        }
        if no_rate:
            out["no_rate"] = [no_rate[k] for k in sorted(no_rate)]
        if totals and rows and row_axis:
            out["grand_total"] = self._grand_total(list(rows), columns, filters, out["column_headers"])
        if totals and n_rows > 1:
            # Subtotals for the ▸ / ▾ groups: the same table with only the first k row
            # dimensions (formulas such as a margin are computed on the totals, not summed).
            out["row_subtotals"] = []
            for k in range(1, n_rows):
                sub = self.pivot(rows=list(rows)[:k], columns=columns, filters=filters, totals=False)
                keep = [(h, v) for h, v in zip(sub["row_headers"], sub["values"])
                        if any(x is not None for x in v)]
                out["row_subtotals"].append({"row_headers": [h for h, _ in keep], "values": [v for _, v in keep]})
        return out

    def _grand_total(self, rows: list[str], columns, filters, column_headers) -> dict:
        """The last row of the table: the same table without its row dimensions, so an average, a
        No total measure and a formula (a margin) keep their own rule; nothing is summed from the rows.

        Different measures on the rows are never added together: one row for each of them. When they
        come first on the rows, their own rows are already the totals, so there is none.
        """
        measure = next((r for r in rows if r.lower() == (self.get_meta("measure_dimension") or "").lower()), None)
        if measure is not None and len(filters.get(measure) or self.members(measure)) > 1:
            if measure == rows[0]:
                return {"row_headers": [], "values": []}
            total = self.pivot(rows=[measure], columns=columns, filters=filters, totals=False)
            labels = [[GRAND_TOTAL] + [h[0] if r == measure else "" for r in rows[1:]] for h in total["row_headers"]]
        else:
            total = self.pivot(rows=[], columns=columns, filters=filters, totals=False)
            labels = [[GRAND_TOTAL] + [""] * (len(rows) - 1)]
        at = {tuple(h): i for i, h in enumerate(total["column_headers"])}
        lines = [[line[at[tuple(h)]] if tuple(h) in at else None for h in column_headers]
                 for line in total["values"]]
        return {"row_headers": labels, "values": lines}

    def _pivot_with_formulas(self, lookup, row_axis, col_axis, extra, filter_ids, formulas, other=None, usd_lookup=None):
        """Formul iceren pivot: once toplanir, sonra formul hesaplanir.

        Formul boyutlari SQL'de filtrelenmez, gruplanir (lookup); formul, ayni baglamdaki
        toplanmis degerler uzerinden Python'da hesaplanir. Boylece Kâr Marjı = Kâr / Gelir
        toplam satirinda da dogru cikar. Tarih seviyelerinin anahtarlari negatiftir,
        formul uyelerinin kimlikleriyle karismaz.
        other: gecen yil / gecen ay (_comparison). Karsilastirma, hucredeki diger formullerden once
        gelir: Fark satirindaki YOY, Fark'in kendi degisimidir.
        usd_lookup: USD( ) icindeki olculerin dolar karsiliklari, ayni anahtarlarla.
        """
        memo: dict[tuple, float | None] = {}
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))

        comparing = self._with_comparison()

        def compared(kind: str, key: tuple, depth: int, period: int | None) -> float | None:
            if kind == fx.USD:
                return cell(key, depth, period, True)
            period = other and other["period_of"](kind, key)
            if not period:
                return None
            before = cell(tuple(0 if i in other["time"] else k for i, k in enumerate(key)), depth,
                          other["periods"][period])
            if kind not in ("YOY", "MOM"):
                return before
            now = cell(key, depth)
            return None if now is None or not before else (now - before) / abs(before)

        def cell(key: tuple, depth: int = 0, period: int | None = None, usd: bool = False) -> float | None:
            if (key, period, usd) in memo:
                return memo[key, period, usd]
            if depth > 50:
                raise HyperFileError("Formüller çok derin iç içe")
            result = None
            for pos, mid in sorted(enumerate(key), key=lambda p: p[1] not in comparing):
                if mid in formulas:
                    def at(ref):
                        return key[:pos] + (ref,) + key[pos + 1:]
                    result = fx.evaluate(
                        formulas[mid],
                        lambda ref: cell(at(ref), depth + 1, period, usd),
                        self.market_value,
                        lambda kind, ref: compared(kind, at(ref), depth + 1, period),
                    )
                    break
            else:
                if period is None:
                    result = (usd_lookup if usd else lookup).get(key)
                else:
                    result = other["usd" if usd else "lookup"].get(key + (period,))
            memo[key, period, usd] = result
            return result

        # Eksende olmayan formul boyutlari: filtredeki elemanlarin toplami
        extra_sets = [sorted(filter_ids[d]) for d in extra]

        def total(base: tuple) -> float | None:
            combos = [()]
            for members in extra_sets:
                combos = [c + (m,) for c in combos for m in members]
            acc = None
            for combo in combos:
                v = cell(base + combo)
                if v is not None:
                    acc = v if acc is None else acc + v
            return acc

        return [
            [total(tuple(m[0] for m in ra) + tuple(m[0] for m in ca)) for ca in col_axis]
            for ra in row_axis
        ]
