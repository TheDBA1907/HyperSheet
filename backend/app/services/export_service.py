"""Pivot -> Excel (.xlsx), CSV ve TXT.

Ekranda gorunen pivot, Excel'de kullanilabilir bir tablo olarak yazilir:
- ustte dosya adi ve uygulanan filtreler
- cok katmanli sutun basliklari birlestirilmis hucreler olarak
- satir etiketleri her satirda tekrar edilir (Excel'de filtre / siralama icin)
- sayilar gercek sayi; "veri yok" bos hucre (0 degil)
- formul sonuclari italik, hizalamalar (olcuye / boyuta bagli) korunur
- basliklar donduruluyor (Freeze Panes)
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.services import cellstyles, numformats

THIN = Side(style="thin", color="BFC5CC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER_FILL = PatternFill("solid", fgColor="EEF0F3")
LABEL_FILL = PatternFill("solid", fgColor="F6F8FA")
FORMULA_FONT = Font(italic=True, color="3730A3")
_ALIGN = {"left": "left", "center": "center", "right": "right"}


def _sheet_title(name: str) -> str:
    title = re.sub(r"[\[\]:*?/\\]", "-", name).strip() or "HyperSheet"
    return title[:31]


def build_xlsx(
    file_name: str,
    rows: list[str],
    columns: list[str],
    filters: dict[str, list[str]],
    summed: list[str],
    pivot: dict,
    formulas: dict[str, dict[str, str]],
    formats: dict,
    measure_dimension: str | None,
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = _sheet_title(file_name)

    member_align = formats.get("members", {}) if formats else {}
    dim_align = formats.get("dims", {}) if formats else {}
    member_numbers = formats.get("numbers", {}) if formats else {}
    member_styles = formats.get("styles", {}) if formats else {}
    member_cond = formats.get("cond", {}) if formats else {}

    def style_of(coords: dict) -> dict:
        # the format follows the item: every member of the cell adds its style, the measure last
        out: dict = {}
        for d, m in sorted(coords.items(), key=lambda kv: kv[0] == measure_dimension):
            st = member_styles.get(d, {}).get(m)
            if st:
                bd = "".join(sorted(set(out.get("bd", "")) | set(st.get("bd", ""))))
                out.update(st)
                if bd:
                    out["bd"] = bd
        return out

    def is_formula(dim: str, member: str) -> bool:
        return member in formulas.get(dim, {})

    # --- Ust bilgi
    ws.cell(row=1, column=1, value=file_name).font = Font(bold=True, size=13)
    info = []
    for dim, members in filters.items():
        info.append(f"{dim}: {', '.join(members)}")
    if summed:
        info.append("Toplanan: " + ", ".join(summed))
    ws.cell(row=2, column=1, value=" · ".join(info) if info else "Filtre yok").font = Font(color="555555")
    ws.cell(row=3, column=1, value=f"HyperSheet · {datetime.now():%d.%m.%Y %H:%M}").font = Font(color="888888", size=9)

    top = 5  # basliklarin basladigi satir
    n_label = len(rows)
    col_headers = pivot["column_headers"]
    n_levels = max(1, len(columns))
    first_data_row = top + n_levels
    first_value_col = n_label + 1

    # --- Satir basliklari (sol ust)
    for i, dim in enumerate(rows):
        c = ws.cell(row=top + n_levels - 1, column=i + 1, value=dim)
        c.font = Font(bold=True)
        c.fill = HEADER_FILL
        c.border = BORDER
        c.alignment = Alignment(horizontal="left", vertical="center")
        if n_levels > 1:
            ws.merge_cells(start_row=top, start_column=i + 1, end_row=top + n_levels - 1, end_column=i + 1)
            ws.cell(row=top, column=i + 1, value=dim).font = Font(bold=True)
            ws.cell(row=top, column=i + 1).alignment = Alignment(horizontal="left", vertical="bottom")

    # --- Sutun basliklari (katmanli; ayni ust basliklar birlestirilir)
    if columns:
        for level in range(n_levels):
            start = 0
            while start < len(col_headers):
                label = col_headers[start][level]
                prefix = col_headers[start][: level + 1]
                end = start
                while end + 1 < len(col_headers) and col_headers[end + 1][: level + 1] == prefix:
                    end += 1
                r = top + level
                c1, c2 = first_value_col + start, first_value_col + end
                cell = ws.cell(row=r, column=c1, value=("ƒ " if is_formula(columns[level], label) else "") + label)
                cell.font = Font(bold=True, italic=is_formula(columns[level], label))
                # upper levels span many columns: left-aligned so they are visible without scrolling
                last_level = level == n_levels - 1
                cell.alignment = Alignment(horizontal="center" if last_level else "left", vertical="center")
                for cc in range(c1, c2 + 1):
                    ws.cell(row=r, column=cc).fill = HEADER_FILL
                    ws.cell(row=r, column=cc).border = BORDER
                if c2 > c1:
                    ws.merge_cells(start_row=r, start_column=c1, end_row=r, end_column=c2)
                start = end + 1
    else:
        cell = ws.cell(row=top, column=first_value_col, value="Toplam")
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
        cell.border = BORDER
        cell.alignment = Alignment(horizontal="center")

    # --- Veriler
    integer_cols = set()
    for j in range(len(pivot["values"][0]) if pivot["values"] else 0):
        if all(row[j] is None or (not isinstance(row[j], str) and float(row[j]).is_integer()) for row in pivot["values"]):
            integer_cols.add(j)

    for r, (labels, values) in enumerate(zip(pivot["row_headers"], pivot["values"])):
        excel_row = first_data_row + r
        row_coords = dict(zip(rows, labels))
        for i, label in enumerate(labels):
            c = ws.cell(row=excel_row, column=i + 1, value=label)
            c.fill = LABEL_FILL
            c.border = BORDER
            c.font = Font(bold=True, italic=is_formula(rows[i], label))
            c.alignment = Alignment(horizontal=_ALIGN.get(dim_align.get(rows[i]), "left"))
            st = member_styles.get(rows[i], {}).get(label)
            if st:
                cellstyles.apply_to_excel(c, st)
        for j, value in enumerate(values):
            c = ws.cell(row=excel_row, column=first_value_col + j, value=value)
            c.border = BORDER
            c.number_format = "#,##0" if j in integer_cols else "#,##0.00"
            coords = dict(row_coords)
            if columns:
                coords.update(dict(zip(columns, col_headers[j])))
            if any(is_formula(d, m) for d, m in coords.items()):
                c.font = FORMULA_FONT
            align = None
            key_dim = None
            if measure_dimension and measure_dimension in coords:
                key_dim = measure_dimension
            elif columns:
                key_dim = columns[-1]
            if key_dim:
                align = member_align.get(key_dim, {}).get(coords[key_dim])
                code = member_numbers.get(key_dim, {}).get(coords[key_dim])
                if numformats.to_excel(code):
                    c.number_format = numformats.to_excel(code)
            c.alignment = Alignment(horizontal=_ALIGN.get(align, "right"))
            # the file is a snapshot: a conditional rule is written as the color it gives now
            hit = None
            if key_dim:
                for rule in member_cond.get(key_dim, {}).get(coords[key_dim], []):
                    if cellstyles.matches(rule, value):
                        hit = rule["s"]
                        break
            st = style_of(coords)
            if st or hit:
                cellstyles.apply_to_excel(c, st, hit)

    # --- Genislikler ve dondurma
    for i in range(n_label):
        longest = max([len(str(rows[i]))] + [len(str(h[i])) for h in pivot["row_headers"]])
        ws.column_dimensions[get_column_letter(i + 1)].width = min(40, max(10, longest + 2))
    for j in range(max(1, len(col_headers))):
        values = [row[j] for row in pivot["values"] if row[j] is not None]
        longest = max([len(v if isinstance(v, str) else f"{v:,.2f}") for v in values] + [len(str(x)) for x in (col_headers[j] if col_headers else ["Toplam"])] + [8])
        ws.column_dimensions[get_column_letter(first_value_col + j)].width = min(24, longest + 2)
    ws.freeze_panes = ws.cell(row=first_data_row, column=first_value_col)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------- CSV / TXT

def _number_text(value: float | str, decimal_comma: bool) -> str:
    if isinstance(value, str):              # "no rate": a dollar cell of a month without a rate
        return value
    text = format(value, ".15g")
    if "e" in text or "E" in text:          # cok buyuk / kucuk sayilar: duz yaz
        text = f"{value:.10f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") if decimal_comma else text


def build_delimited(
    rows: list[str],
    columns: list[str],
    pivot: dict,
    delimiter: str,
    decimal_comma: bool,
) -> bytes:
    """Gorunen pivot, tek baslik satirli duz tablo olarak.

    CSV: ';' ayrac ve 1234,56 (Turkce Excel cift tiklayinca dogru acar).
    TXT: sekme ayrac ve 1234.56 (baska programlar ve veritabanlari icin).
    Cok katmanli sutun basliklari ' / ' ile birlestirilir. "Veri yok" bos hucre.
    UTF-8 (BOM'lu: Excel Turkce karakterleri dogru gosterir).
    """
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\r\n")
    col_headers = pivot["column_headers"]
    value_headers = [" / ".join(h) for h in col_headers] if columns else ["Toplam"]
    writer.writerow(list(rows) + value_headers)
    for labels, values in zip(pivot["row_headers"], pivot["values"]):
        writer.writerow(list(labels) + ["" if v is None else _number_text(v, decimal_comma) for v in values])
    return ("﻿" + out.getvalue()).encode("utf-8")
