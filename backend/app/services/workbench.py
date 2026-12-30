"""Workbench: the user types or pastes a table in HyperSheet (no file of their own).

"Make a Model" writes that sheet as an Excel file into the upload folder (in the
browser's memory, never on the server) so that the same import and X-ray that read an
Excel file read it too. Nothing new to learn: the sheet goes the same way as a file.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import IllegalCharacterError

from app.services import cellstyles, numformats
from app.services.import_service import DIMENSION_NAME_HINTS, to_number

# What an Excel sheet can hold. A bigger table is refused: rows are never cut off silently.
MAX_ROWS = 1_048_576
MAX_COLUMNS = 16_384
MAX_TEXT = 32_767
# Cell formats that also say what the cell IS (number formats only say how it is shown):
TEXT = "text"      # exactly these characters: 120.001, 00123, a text that starts with =
DATE = "date"      # 03.04.2026 / 03.04.2026 14:30, day first
_LEADING_ZERO = re.compile(r"0[0-9]+")
_NUMBER_TEXT = re.compile(r"-?(?:0|[1-9][0-9]*)(?:,[0-9]+)?")
_DATE_FORMATS = {"%d.%m.%Y": "dd.mm.yyyy", "%d.%m.%Y %H:%M": "dd.mm.yyyy hh:mm", "%d.%m.%Y %H:%M:%S": "dd.mm.yyyy hh:mm:ss"}
# a number as Excel copies it: 4.265,37 / 4,265.37 / 4 265,37 / ₺4.265,37 / 4.265,37 TL / (1.234,00)
_NUMBERISH = re.compile(r"^\s*\(?[-+]?\s*(%|₺|\$|€)?\s*\d[\d.,]*(?:[ \u00a0\u202f]\d{3}[\d.,]*)*\s*(%|TL|₺|\$|€)?\s*\)?\s*$")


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


def _digits_kept(text: str, number: float) -> bool:
    """Does the number still have every digit that was typed? (a float keeps about 15)"""
    def digits(s):
        return re.sub(r"[^0-9]", "", s).strip("0")
    return digits(text) == digits(format(Decimal(repr(number)), "f"))


def _read_date(text: str) -> tuple[dt.date, str] | None:
    """(date or datetime, Excel format) of a DATE cell; None: not a date Excel can hold."""
    for pattern, excel in _DATE_FORMATS.items():
        try:
            value = dt.datetime.strptime(text, pattern)
        except ValueError:
            continue
        if value.year < 1900 or (value.year == 1900 and value.month < 3):    # Excel's calendar starts here
            return None
        return (value if "%H" in pattern else value.date()), excel
    return None


def cell_value(text, kind: str | None = None):
    """Text typed in a cell -> what Excel would keep: formula, number or text.
    kind: the cell's format (TEXT and DATE matter here). ValueError: digits would be lost."""
    if text is None:
        return None
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return text
    s = str(text).strip()
    if not s:
        return None
    if kind == TEXT or _LEADING_ZERO.fullmatch(s):      # 00123 is a code, not 123
        return s
    if kind == DATE and (date := _read_date(s)):
        return date[0]
    if s.startswith("=") and len(s) > 1:
        return excel_formula(s)
    if _NUMBERISH.match(s):
        number = to_number(s)
        if number is not None:
            if not _digits_kept(s, number):
                if re.fullmatch(r"[0-9]+", s):          # a long account number
                    return s
                raise ValueError(f"'{s}' has more digits than a number can keep exactly. Nothing was changed; round it first.")
            if "%" in s:
                return number / 100
            return int(number) if number.is_integer() and "," not in s and "." not in s else number
    return s


# What do the comma and the point mean? "1,000" is a thousand in an English Excel and one in a
# Turkish one; the cell alone cannot tell, the rest of the table usually can ("4.0%", "1,234.50").
_MARKED = re.compile(r"[-+]?(\d+)((?:[.,]\d+)+)")


class UnsureMark(ValueError):
    """The table does not say what the comma (or point) means: the user has to."""

    def __init__(self, text: str, column: str):
        super().__init__(f"'{text}' can be read in two ways.")
        self.text, self.mark, self.column = text, "," if "," in text else ".", column


def _decimal_mark(text: str) -> tuple[str, bool] | None:
    """(decimal mark this number proves, is the proof strong?); ("", False): 1,000 or 1.000,
    which proves nothing; None: not a number with a comma or a point."""
    if not _NUMBERISH.match(text):
        return None
    m = _MARKED.fullmatch(re.sub(r"[\s()%₺$€]|TL", "", text))
    if not m:
        return None
    whole, rest = m.groups()
    marks = re.findall(r"[.,]", rest)
    groups = re.split(r"[.,]", rest)[1:]
    if len(marks) == 1:
        if len(groups[0]) == 3 and len(whole) <= 3 and not whole.startswith("0"):
            return "", False
        return marks[0], "%" in text
    grouped = len(whole) <= 3 and len(set(marks[:-1])) == 1 and all(len(g) == 3 for g in groups[:-1])
    if not grouped:
        return None
    if marks[-1] != marks[0]:                              # 1,234.50
        return marks[-1], True
    return ("." if marks[0] == "," else ",", True) if len(groups[-1]) == 3 else None      # 1,234,567


def settle_marks(rows: list[list], formats: dict[str, str] | None = None, decimal: str | None = None) -> list[list]:
    """The same rows, with every 1,000 / 1.000 written so that it can be read in one way only.
    Decided by the cell's own column, else by the whole table, else by the user's answer
    (decimal: "," or "."). No answer yet -> UnsureMark."""
    open_cells: dict[int, list[tuple[int, str]]] = {}      # column -> [(row, text)]
    proofs: dict[int, dict[str, bool]] = {}                # column -> {decimal mark: strong?}
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            if not isinstance(text, str) or ("," not in text and "." not in text):
                continue
            if (formats or {}).get(f"{r},{c}") in (TEXT, DATE):
                continue
            found = _decimal_mark(text)
            if found is None:
                continue
            mark, strong = found
            if mark:
                column = proofs.setdefault(c, {})
                column[mark] = column.get(mark, False) or strong
            else:
                open_cells.setdefault(c, []).append((r, text))
            if mark == "." and re.search(r"(?<!\d)0\.\d{3}(?!\d)", text):       # 0.125 is never 125
                open_cells.setdefault(c, []).append((r, text))
    names = [str(v or "").strip() for v in rows[0]] if rows else []
    table: dict[str, bool] = {}
    for c, column in proofs.items():
        for mark, strong in column.items():
            # 120.01 under "Hesap Kodu" is a code: it says nothing about the amounts
            if strong or not (c < len(names) and DIMENSION_NAME_HINTS.search(names[c])):
                table[mark] = table.get(mark, False) or strong
    out = [list(row) for row in rows]
    for c, cells in open_cells.items():
        own = proofs.get(c, {})
        for r, text in cells:
            if re.search(r"(?<!\d)0\.", text):
                mark = "."
            elif len(own) == 1:
                mark = next(iter(own))
            elif len(table) == 1 and (next(iter(table)) not in text or next(iter(table.values()))):
                mark = next(iter(table))
            else:       # no proof, two opposite proofs, or only a 12.50 elsewhere to make 1.000 one
                mark = decimal
            if mark is None:
                raise UnsureMark(text.strip(), names[c] if c < len(names) else "")
            if mark == ".":                                # cell_value reads a comma as the decimal mark
                out[r][c] = text.replace(",", "") if "," in text else text.replace(".", ",")
            elif "." in text:
                out[r][c] = text.replace(".", "")
    return out


def _blank(value) -> bool:
    return value is None or str(value).strip() == ""


def trim(rows: list[list]) -> list[list]:
    """Drop empty rows / columns at the end (the sheet always has 1000 x 100 cells)."""
    rows = [list(r or []) for r in rows]
    while rows and all(_blank(v) for v in rows[-1]):
        rows.pop()
    width = 0
    for r in rows:
        for i in range(len(r) - 1, width - 1, -1):
            if not _blank(r[i]):
                width = i + 1
                break
    if len(rows) > MAX_ROWS or width > MAX_COLUMNS:
        raise ValueError(f"The table has {len(rows)} rows and {width} columns; "
                         f"a sheet can hold {MAX_ROWS} rows and {MAX_COLUMNS} columns. Nothing was cut off.")
    return [r[:width] + [None] * (width - len(r)) for r in rows]


def cells_from_table(headers: list[str], rows: list[list]) -> tuple[list[list[str]], dict[str, str]]:
    """Clean table (text, Decimal, date, None) -> (cells as typed in the Workbench, formats).
    Read back before it is returned: a cell that would say something else -> ValueError."""
    table = [list(headers), *rows]
    cells, formats = [], {}
    two_decimals = [_shows_two_decimals([row[c] for row in rows]) for c in range(len(headers))]
    for r, row in enumerate(table):
        out = []
        for c, value in enumerate(row):
            text, kind = _typed(value)
            if isinstance(value, Decimal) and two_decimals[c]:
                kind = "dec2"
            if kind:
                formats[f"{r},{c}"] = kind
            out.append(text)
        cells.append(out)
    back = table_from_cells(cells, formats)
    for r, (row, again) in enumerate(zip(table, back, strict=True), start=1):
        for c, (value, value_again) in enumerate(zip(row, again, strict=True), start=1):
            if type(value) is not type(value_again) or value != value_again:
                raise ValueError(f"{get_column_letter(c)}{r}: '{value}' could not be kept exactly. Nothing was opened.")
    return cells, formats


def table_from_cells(cells: list[list[str]], formats: dict[str, str]) -> list[list]:
    """The exact values the cells say (numbers as Decimal)."""
    return [[_exact(text, formats.get(f"{r},{c}")) for c, text in enumerate(row)] for r, row in enumerate(cells)]


def _exact(text: str, kind: str | None):
    if text == "":
        return None
    if kind == TEXT:
        return text
    if kind == DATE:
        for pattern in _DATE_FORMATS:
            try:
                value = dt.datetime.strptime(text, pattern)
                return value if "%H" in pattern else value.date()
            except ValueError:
                continue
    return Decimal(text.replace(",", ".")) if _NUMBER_TEXT.fullmatch(text) else text


def _typed(value) -> tuple[str, str | None]:
    if value is None:
        return "", None
    if isinstance(value, Decimal):
        return format(value, "f").replace(".", ","), None
    if isinstance(value, dt.date):
        text = f"{value.day:02}.{value.month:02}.{value.year:04}"
        if isinstance(value, dt.datetime):
            text += f" {value.hour:02}:{value.minute:02}" + (f":{value.second:02}" if value.second else "")
        return text, DATE
    try:
        same = not value.startswith("=") and cell_value(value) == value and _exact(value, None) == value
    except ValueError:
        same = False
    return value, None if same else TEXT


def _shows_two_decimals(values: list) -> bool:
    places = [-v.as_tuple().exponent for v in values if isinstance(v, Decimal)]
    return bool(places) and 0 < max(places) <= 2


def _rc(key: str):
    try:
        r, c = (int(x) for x in key.split(","))
        return r, c
    except ValueError:
        return None, None


def write_xlsx(rows: list[list], path: str | Path, sheet_name: str = "Workbench",
               formats: dict[str, str] | None = None, styles: dict[str, dict] | None = None,
               cond: dict[str, list[dict]] | None = None) -> tuple[int, int]:
    """Write the sheet as .xlsx; returns (rows, columns) written. Empty sheet -> ValueError."""
    rows = trim(rows)
    if not rows or not rows[0]:
        raise ValueError("The Workbench is empty: type or paste a table first.")
    wb = Workbook()
    ws = wb.active
    ws.title = (re.sub(r"[\[\]:*?/\\]", " ", sheet_name).strip() or "Workbench")[:31]
    for r, row in enumerate(rows, start=1):
        for c, text in enumerate(row, start=1):
            code = (formats or {}).get(f"{r - 1},{c - 1}")
            where = f"{get_column_letter(c)}{r}"
            try:
                value = cell_value(text, code)
            except ValueError as error:
                raise ValueError(f"{where}: {error}")
            if value is None:
                continue
            if isinstance(value, str) and len(value) > MAX_TEXT:
                raise ValueError(f"{where}: the text is longer than a cell can hold ({MAX_TEXT} characters).")
            try:
                cell = ws.cell(row=r, column=c, value=value)
            except IllegalCharacterError:
                raise ValueError(f"{where}: the text has a character that cannot be saved.")
            if code == TEXT:
                cell.data_type = "s"            # also when it starts with =
                cell.number_format = "@"
            elif code == DATE and isinstance(value, dt.date):
                cell.number_format = _read_date(str(text).strip())[1]
            elif code in numformats.TO_EXCEL:
                cell.number_format = numformats.TO_EXCEL[code]
    # bold / italic / colors / borders and conditional rules, also on empty cells
    for key, style in (styles or {}).items():
        r, c = _rc(key)
        if r is not None and r < len(rows) and c < len(rows[0]):
            try:
                cellstyles.apply_to_excel(ws.cell(row=r + 1, column=c + 1), cellstyles.clean_style(style))
            except cellstyles.StyleError:
                pass
    for key, rules in (cond or {}).items():
        r, c = _rc(key)
        if r is None or r >= len(rows) or c >= len(rows[0]):
            continue
        for rule in rules:
            try:
                ws.conditional_formatting.add(ws.cell(row=r + 1, column=c + 1).coordinate,
                                              cellstyles.excel_rule(cellstyles.clean_rule(rule)))
            except cellstyles.StyleError:
                pass
    wb.save(path)
    return len(rows), len(rows[0])
