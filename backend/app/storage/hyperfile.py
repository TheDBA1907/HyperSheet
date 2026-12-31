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

import json
import math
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


# The name of the measure dimension. Files made before 30 Dec 2026 have a Turkish one.
MEASURE_DIMENSION_NAMES = ("Measures", "Measure names", "HyperSheet Measures")
OLD_MEASURE_DIMENSION_NAMES = ("Ölçü", "Ölçüler", "HyperSheet Ölçü")
GRAND_TOTAL = "Grand Total"


class HyperFileError(Exception):
    """Kullaniciya gosterilebilecek anlasilir hata."""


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
        with self._transaction():
            if existing is None:
                existing = self._insert_member(dim_id, name)
            else:
                self._con.execute("DELETE FROM hs_formulas WHERE member_id = ?", [existing])
            self._con.execute("INSERT INTO hs_formulas VALUES (?, ?)", [existing, json.dumps(tokens)])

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
           "grand_total": {"row_headers", "values"}: en alttaki satir(lar)}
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

        # Filters -> member ids of real dimensions (a level filter keeps its dates)
        filter_ids: dict[int, set[int]] = {}
        for fname, wanted in filters.items():
            lv = self._level(fname)
            if lv is None:
                d = self._dim_id(fname)
                ids = {self._member_id(d, n) for n in wanted}
            else:
                d, _, ordered, mapping = lv
                keys = {k for k, label in ordered if label in wanted}
                ids = {mid for mid, k in mapping.items() if k in keys}
            filter_ids[d] = filter_ids[d] & ids if d in filter_ids else ids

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
                joins.append(f"JOIN (SELECT unnest(?::INTEGER[]) AS mid, unnest(?::INTEGER[]) AS k) lv{n} "
                             f"ON lv{n}.mid = c.d_{it[1]}")
                params += [mids, keys]
                exprs.append(f"lv{n}.k")
        exprs += [f"c.d_{d}" for d in extra]
        where = []
        for d, mids in filter_ids.items():
            if d in relevant:
                continue
            where.append(f"c.d_{d} IN ({', '.join('?' * len(mids))})" if mids else "FALSE")
            params += list(mids)
        counted = bool(how) and self._has_row_counts()
        if counted:
            where.append("c.value IS NOT NULL")
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        select = ", ".join(exprs + ["sum(c.value)"])
        if how:
            weight = "coalesce(c.n, 1)" if counted else "1"
            select += f", max(c.value), count(c.value), sum(c.value * {weight}), sum({weight})"
        group = f"GROUP BY {', '.join(exprs)}" if exprs else ""
        result = self._con.execute(
            f"SELECT {select} FROM hs_cells c {' '.join(joins)} {where_sql} {group}", params
        ).fetchall()
        if how:
            at = (next(i for i, it in enumerate(axis_items) if it[0] == "dim" and it[1] == total_dim)
                  if total_dim in plain_axis_dims else len(axis_items) + extra.index(total_dim))
            lookup = {}
            for r in result:
                key = tuple(r[:-5])
                total, only, count, weighted, weights = r[-5:]
                rule = how.get(key[at])
                if rule is None:
                    lookup[key] = total
                elif count == 1:
                    lookup[key] = only
                elif rule == "average":
                    lookup[key] = weighted / weights
                else:
                    lookup[key] = NO_TOTAL
        else:
            lookup = {tuple(r[:-1]): r[-1] for r in result}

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
                if all(part[p] in ranks[p] for p in range(len(items))):
                    seen.add(part)
            if fpos:
                expanded = set()
                for part in seen:
                    variants = [part]
                    for p in fpos:
                        fmids = [m for m in ranks[p] if m in formula_member_ids]
                        variants += [v[:p] + (m,) + v[p + 1:] for v in list(variants) for m in fmids]
                    expanded.update(variants)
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
            values = self._pivot_with_formulas(lookup, row_axis, col_axis, extra, extra_members, formulas)
        if how:
            values = [[None if v is not None and math.isnan(v) else v for v in line] for line in values]
        out = {
            "row_headers": [[m[1] for m in ra] for ra in row_axis],
            "column_headers": [[m[1] for m in ca] for ca in col_axis],
            "values": values,
        }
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

    def _pivot_with_formulas(self, lookup, row_axis, col_axis, extra, filter_ids, formulas):
        """Formul iceren pivot: once toplanir, sonra formul hesaplanir.

        Formul boyutlari SQL'de filtrelenmez, gruplanir (lookup); formul, ayni baglamdaki
        toplanmis degerler uzerinden Python'da hesaplanir. Boylece Kâr Marjı = Kâr / Gelir
        toplam satirinda da dogru cikar. Tarih seviyelerinin anahtarlari negatiftir,
        formul uyelerinin kimlikleriyle karismaz.
        """
        memo: dict[tuple, float | None] = {}
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))

        def cell(key: tuple, depth: int = 0) -> float | None:
            if key in memo:
                return memo[key]
            if depth > 50:
                raise HyperFileError("Formüller çok derin iç içe")
            result = None
            for pos, mid in enumerate(key):
                if mid in formulas:
                    result = fx.evaluate(
                        formulas[mid],
                        lambda ref: cell(key[:pos] + (ref,) + key[pos + 1:], depth + 1),
                        self.market_value,
                    )
                    break
            else:
                result = lookup.get(key)
            memo[key] = result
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
