"""Workbench: the user types or pastes a table in HyperSheet (no file of their own).

"Make it a model" writes that sheet as an Excel file into the upload folder (in the
browser's memory, never on the server) so that the same import and X-ray that read an
Excel file read it too. Nothing new to learn: the sheet goes the same way as a file.
"""

from __future__ import annotations

import re
from pathlib import Path

from openpyxl import Workbook

from app.services import numformats
from app.services.import_service import to_number

MAX_ROWS = 5000
MAX_COLUMNS = 200
_NUMBERISH = re.compile(r"^\s*[-+]?\s*(%|₺|\$|€)?\s*[\d.,]+\s*(%|TL|₺|\$|€)?\s*$")


_TR_FUNCTIONS = {
    "EĞERHATA": "IFERROR", "EĞER": "IF", "TOPLA": "SUM", "ORTALAMA": "AVERAGE", "YUVARLA": "ROUND",
    "MUTLAK": "ABS", "BAĞ_DEĞ_SAY": "COUNT", "VE": "AND", "YADA": "OR", "DEĞİL": "NOT",
    "DOĞRU": "TRUE", "YANLIŞ": "FALSE",
}


def excel_formula(text: str) -> str:
    """Workbench formula -> what Excel (and the X-ray) reads: English names, ',' between
    arguments, '.' for decimals. '=EĞER(B2=0;0;B4/B2)' -> '=IF(B2=0,0,B4/B2)'; '=B2*0,25' -> '=B2*0.25'.
    Text in quotes is left alone."""
    parts = re.split(r'("[^"]*")', text)
    turkish = ";" in text or "(" not in text      # without ( a comma can only be a decimal comma
    out = []
    for i, part in enumerate(parts):
        if i % 2:          # a "quoted" text
            out.append(part)
            continue
        for tr, en in _TR_FUNCTIONS.items():
            part = re.sub(rf"(?<![A-Za-zÇĞİÖŞÜçğıöşü_]){tr}(?![A-Za-zÇĞİÖŞÜçğıöşü_0-9])", en, part)
        if turkish:
            part = re.sub(r"(?<=\d),(?=\d)", ".", part).replace(";", ",")
        out.append(part)
    return "".join(out)


def cell_value(text):
    """Text typed in a cell -> what Excel would keep: formula, number or text."""
    if text is None:
        return None
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return text
    s = str(text).strip()
    if not s:
        return None
    if s.startswith("=") and len(s) > 1:
        return excel_formula(s)
    if _NUMBERISH.match(s):
        number = to_number(s)
        if number is not None:
            if "%" in s:
                return number / 100
            return int(number) if number.is_integer() and "," not in s and "." not in s else number
    return s


def trim(rows: list[list]) -> list[list]:
    """Drop empty rows / columns at the end (the sheet always has 1000 x 100 cells)."""
    rows = [list(r or [])[:MAX_COLUMNS] for r in rows[:MAX_ROWS]]
    while rows and not any(cell_value(v) is not None for v in rows[-1]):
        rows.pop()
    width = 0
    for r in rows:
        for i in range(len(r) - 1, -1, -1):
            if cell_value(r[i]) is not None:
                width = max(width, i + 1)
                break
    return [r[:width] + [None] * (width - len(r[:width])) for r in rows]


def write_xlsx(rows: list[list], path: str | Path, sheet_name: str = "Workbench",
               formats: dict[str, str] | None = None) -> tuple[int, int]:
    """Write the sheet as .xlsx; returns (rows, columns) written. Empty sheet -> ValueError."""
    rows = trim(rows)
    if not rows or not rows[0]:
        raise ValueError("The Workbench is empty: type or paste a table first.")
    wb = Workbook()
    ws = wb.active
    ws.title = (re.sub(r"[\[\]:*?/\\]", " ", sheet_name).strip() or "Workbench")[:31]
    for r, row in enumerate(rows, start=1):
        for c, text in enumerate(row, start=1):
            value = cell_value(text)
            if value is not None:
                cell = ws.cell(row=r, column=c, value=value)
                code = (formats or {}).get(f"{r - 1},{c - 1}")
                if code in numformats.TO_EXCEL:
                    cell.number_format = numformats.TO_EXCEL[code]
    wb.save(path)
    return len(rows), len(rows[0])
