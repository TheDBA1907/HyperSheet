"""Röntgenden içe aktarma: Excel röntgeninin bulduğu yapıyla .hyper dosyası oluşturur.

Röntgen, örneğin 12 ay sayfasında aynı düzende duran bir bütçeyi şöyle okur:
  Ay (sayfalar) × Bölge (sütunlar) × Kalem (satırlar: Gelir, Gider, Kâr, Kâr Marjı)

Bu modül o yapıyı bir HyperSheet dosyasına çevirir:
  * Ay, sütun boyutu ve Kalem boyutları oluşur.
  * Elle girilen satırların (Gelir, Gider) rakamları hücre olarak yazılır.
  * Formül satırları (Kâr = Gelir − Gider) adlandırılmış formül olur; rakamları yazılmaz,
    HyperSheet hesaplar. Excel'de formül yerine elle yazılmış rakamlar böylece düzelir.
  * Toplam sütunları ve Yıllık gibi özet sayfalar alınmaz; HyperSheet toplamları kendisi yapar.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

from app.services import cellstyles, excel_xray, numformats
from app.storage.formula import _NEEDS_BRACKETS
from app.storage.hyperfile import HyperFile, HyperFileError

DEFAULT_MEASURE_DIMENSION = "Measures"

# EĞER(x=0;0;ifade) ve EĞERHATA(ifade;0): HyperSheet'te sıfıra bölme zaten "veri yok" verir.
_IF_ZERO = re.compile(r"IF\((?P<cond>[^,]+)=0,\s*0\s*,(?P<expr>.+)\)", re.IGNORECASE)
_IFERROR = re.compile(r"IFERROR\((?P<expr>.+),\s*0\s*\)", re.IGNORECASE)


class XrayImportError(HyperFileError):
    pass


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _fmt(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".") if float(n).is_integer() else f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _capitalize(name: str) -> str:
    """İlk harfi büyütür, gerisine dokunmaz. Türkçe: i -> İ, ı -> I."""
    if not name:
        return name
    first = {"i": "İ", "ı": "I"}.get(name[0], name[0].upper())
    return first + name[1:]


def translate(text: str, row: int, col: int, row_labels: dict[int, str]) -> str | None:
    """Excel hücre formülünü HyperSheet formülüne çevirir: '=B4-B5' -> 'Gelir - Gider'.

    Yalnızca aynı sütundaki satırlara başvuran + − × ÷ formülleri çevrilir.
    Çevrilemezse None.
    """
    _, refs, tpl = excel_xray.parse_formula(text, row, col)
    body = tpl.lstrip("=").strip()
    for pattern in (_IF_ZERO, _IFERROR):
        m = pattern.fullmatch(body)
        if m:
            body = m.group("expr").strip()
    used = [int(i) for i in re.findall(r"\x00(\d+)\x00", body)]
    if not used:
        return None
    names = {}
    for i in used:
        ref = refs[i]
        if ref.sheets or ref.b is not None or ref.a[1] != col or ref.a[0] not in row_labels:
            return None
        name = row_labels[ref.a[0]]
        names[i] = f"[{name}]" if _NEEDS_BRACKETS.search(name) else name
    out = re.sub(r"\x00(\d+)\x00", lambda m: names[int(m.group(1))], body)
    # Kalan her şey sayı, işlem ya da parantez olmalı (SUM, VLOOKUP gibi işlevler çevrilmez)
    leftover = re.sub(r"\[[^\]]*\]", "", out)
    for name in names.values():
        leftover = leftover.replace(name, "")
    if not re.fullmatch(r"[\d.,\s+\-*/()]*", leftover):
        return None
    return re.sub(r"\s+", " ", out.replace("-", " - ").replace("+", " + ").replace("*", " * ").replace("/", " / ")).strip()


def grid_models(path: str | Path) -> tuple[dict, list[dict]]:
    a = excel_xray.analyze(str(path))
    return a, [m for m in a["models"] if "dims" in m]


def import_grid(
    excel_path: str | Path,
    hyper_path: str | Path,
    column_dimension: str,
    model_index: int = 0,
) -> dict:
    """Röntgenin bulduğu ızgara modelini yeni bir .hyper dosyasına aktarır."""
    column_dimension = _capitalize((column_dimension or "").strip())
    if not column_dimension:
        raise XrayImportError("Sütun boyutuna bir ad verin (örnek: Bölge)")

    a, models = grid_models(excel_path)
    if not models:
        raise XrayImportError("Untangle Data bu dosyada içe aktarılabilecek bir tablo yapısı bulamadı")
    if not 0 <= model_index < len(models):
        raise XrayImportError(f"Model bulunamadı: {model_index}")
    model = models[model_index]
    sheets: list[str] = model["sheets"]
    g0 = a["grids"][sheets[0]]

    month_dim = excel_xray._dim_name(sheets) if len(sheets) > 1 else None
    measure_dim = (g0.corner or "").strip() or DEFAULT_MEASURE_DIMENSION
    dim_names = [d for d in (month_dim, column_dimension, measure_dim) if d]
    if len({d.lower() for d in dim_names}) != len(dim_names):
        if measure_dim.lower() in {d.lower() for d in dim_names[:-1]}:
            measure_dim = DEFAULT_MEASURE_DIMENSION
            dim_names[-1] = measure_dim
        if len({d.lower() for d in dim_names}) != len(dim_names):
            raise XrayImportError(f"Boyut adları farklı olmalı: {', '.join(dim_names)}")

    col_of = {label: c for c, label in g0.col_labels.items()}
    row_of = {label: r for r, label in g0.row_labels.items()}
    members_c = next(ms for name, ms in model["dims"] if name not in (month_dim,) and ms and ms[0] in col_of)
    cols = [col_of[m] for m in members_c]
    input_rows = [(name, row_of[name]) for name in model["inputs"]]
    formula_rows = [(name, row_of[name]) for name in model["formulas"]]

    wb_f = load_workbook(excel_path)                    # formüller
    wb_v = load_workbook(excel_path, data_only=True)    # Excel'in kaydettiği değerler
    notes: list[str] = []

    # --- formül satırları: en sık görülen formül kural olur
    formulas: dict[str, str] = {}
    value_rows: list[tuple[str, int]] = []            # çevrilemeyen formül satırı: değerleri alınır
    overridden: list[str] = []
    for name, r in formula_rows:
        texts = Counter()
        sample = {}
        for s in sheets:
            for c in cols:
                v = wb_f[s].cell(r, c).value
                if isinstance(v, str) and v.startswith("="):
                    key, _, _ = excel_xray.parse_formula(v, r, c)
                    texts[key] += 1
                    sample.setdefault(key, (v, c))
                elif _num(v):
                    overridden.append(f"{s}!{wb_f[s].cell(r, c).coordinate} ({_fmt(v)})")
        expr = None
        if texts:
            text, c = sample[texts.most_common(1)[0][0]]
            expr = translate(text, r, c, g0.row_labels)
        if expr:
            formulas[name] = expr
        else:
            value_rows.append((name, r))
            notes.append(f"'{name}' formülü çevrilemedi; Excel'deki değerleri alındı.")

    # --- hücreler
    cells = []
    uncached = 0
    for s in sheets:
        for name, r in input_rows + value_rows:
            for member, c in zip(members_c, cols):
                v = wb_v[s].cell(r, c).value
                if _num(v):
                    coords = {column_dimension: member, measure_dim: name}
                    if month_dim:
                        coords[month_dim] = s
                    cells.append((coords, float(v)))
                elif isinstance(wb_f[s].cell(r, c).value, str) and str(wb_f[s].cell(r, c).value).startswith("="):
                    uncached += 1
    if overridden and formulas:
        shown = ", ".join(overridden[:5]) + (f" ve {len(overridden) - 5} hücre daha" if len(overridden) > 5 else "")
        notes.append(f"Formül yerine elle yazılmış rakamlar alınmadı, formülle hesaplanıyor: {shown}.")
    if uncached:
        notes.append(f"{uncached} formül hücresinin Excel'de kaydedilmiş değeri yok; boş kaldı. "
                     "Dosyayı Excel'de açıp kaydedip yeniden deneyin.")
    if model["auto"]:
        notes.append(f"{', '.join(model['auto'])} sütunu alınmadı; HyperSheet toplamı kendisi hesaplıyor.")
    if model["totals"]:
        notes.append(f"{', '.join(model['totals'])} sayfası alınmadı; {month_dim or 'sayfa'} filtresi boşken aynı toplamı görürsünüz.")

    # --- dosya
    measure_members = [n for n, _ in input_rows] + [n for n, _ in value_rows]
    hyper_path = Path(hyper_path)
    f = HyperFile.create(hyper_path)
    try:
        if month_dim:
            f.add_dimension(month_dim, sheets)
        f.add_dimension(column_dimension, members_c)
        f.add_dimension(measure_dim, measure_members)
        f.set_meta("measure_dimension", measure_dim)
        f.set_meta("source_file", Path(excel_path).name.split("_", 1)[-1])
        f.set_meta("source_sheet", ", ".join([sheets[0], sheets[-1]]) if len(sheets) > 1 else sheets[0])
        if cells:
            f.set_cells(cells)
        # Formüller birbirine başvurabilir (Kâr Marjı = Kâr / Gelir): sırası tutana kadar dene
        pending = dict(formulas)
        while pending:
            progressed = False
            for name, expr in list(pending.items()):
                try:
                    f.set_formula(measure_dim, name, expr)
                except HyperFileError:
                    continue
                del pending[name]
                progressed = True
            if not progressed:
                for name, expr in pending.items():
                    notes.append(f"'{name} = {expr}' formülü eklenemedi.")
                    formulas.pop(name, None)
                break
        # Excel'deki sayı biçimleri (ör. Kâr Marjı 0.0%) ölçüye taşınır
        numbers = {}
        for name, r in input_rows + formula_rows + value_rows:
            code = numformats.from_excel(wb_f[sheets[0]].cell(r, cols[0]).number_format) if cols else None
            if code:
                numbers[name] = code
        # Kalın / renk / kenarlık (etiket hücresinden) ve koşullu biçim (ilk değer hücresinden) de ölçüye
        styles, cond = {}, {}
        ws0 = wb_f[sheets[0]]
        for name, r in input_rows + formula_rows + value_rows:
            st = cellstyles.from_excel_cell(ws0.cell(r, g0.label_col))
            if st:
                styles[name] = st
            rules = cellstyles.rules_from_excel(ws0, r, cols[0]) if cols else []
            if rules:
                cond[name] = rules
        if numbers or styles or cond:
            fmt = {"members": {}, "dims": {}, "numbers": {measure_dim: numbers} if numbers else {}}
            if styles:
                fmt["styles"] = {measure_dim: styles}
            if cond:
                fmt["cond"] = {measure_dim: cond}
            f.set_meta("formats", json.dumps(fmt, ensure_ascii=False))
        f.set_meta("layout", json.dumps({
            "rows": [measure_dim], "columns": [column_dimension],
            "filterDims": [month_dim] if month_dim else [], "filters": {},
        }, ensure_ascii=False))
    except Exception:
        f.close()
        hyper_path.unlink(missing_ok=True)
        raise
    f.close()

    return {
        "dimensions": dim_names,
        "measure_dimension": measure_dim,
        "inputs": measure_members,
        "formulas": formulas,
        "cells": len(cells),
        "notes": notes,
    }
