"""Number formats (shown, never change the value): codes used by the app, and Excel formats.

Workbook: a format belongs to a measure / member (formats["numbers"][dim][member]), so it
follows the item however the pivot is turned. Workbench: per cell (in the browser).
The same codes are written to Excel when a Workbench sheet becomes a model, and read
back from Excel files (a 0.0% column becomes a percent measure).
"""

from __future__ import annotations

import re

CODES = ("general", "int", "dec2", "pct0", "pct1", "pct2", "try", "usd", "eur", "acc", "k", "m",
         "try2", "usd2", "eur2", "pctv", "rate4")

TO_EXCEL = {
    "int": "#,##0",
    "dec2": "#,##0.00",
    "pct0": "0%",
    "pct1": "0.0%",
    "pct2": "0.00%",
    "try": '"₺"#,##0',
    "usd": '"$"#,##0',
    "eur": '"€"#,##0',
    "acc": "#,##0;(#,##0);-",
    "k": '#,##0.0,"B"',
    "m": '#,##0.0,,"Mn"',
}


# Given by the import (column type Currency / Percent), not in the format menu.
# pctv: the file holds 7.92 for 7.92%; only the sign is added, the value is not multiplied.
IMPORT_TO_EXCEL = {
    "try2": '"₺"#,##0.00',
    "usd2": '"$"#,##0.00',
    "eur2": '"€"#,##0.00',
    "pctv": '0.00"%"',
    "rate4": "#,##0.0000",      # exchange rate, given by + USD
}


def to_excel(code: str | None) -> str | None:
    return TO_EXCEL.get(code) or IMPORT_TO_EXCEL.get(code)


def from_excel(fmt: str | None) -> str | None:
    """Excel number format -> our code (None: nothing worth keeping)."""
    if not fmt or fmt == "General":
        return None
    fmt = re.sub(r"\[\$([^\]\-]*)(?:-[^\]]*)?\]", r"\1", fmt)      # [$€-2] is a euro: its $ only opens the bracket
    f = fmt.split(";")[0]
    if "%" in f:
        decimals = len(re.search(r"0(?:\.(0+))?%", f).group(1) or "") if re.search(r"0(?:\.(0+))?%", f) else 0
        return {0: "pct0", 1: "pct1"}.get(decimals, "pct2")
    if "₺" in f or "TL" in f or "TRY" in f:
        return "try"
    if "$" in f:
        return "usd"
    if "€" in f:
        return "eur"
    if ";(" in fmt or ";-(" in fmt:
        return "acc"
    if re.search(r"0,,", f):
        return "m"
    if re.search(r'0,(?:"|$)', f):
        return "k"
    if "#,##0.00" in f or "0.00" in f:
        return "dec2"
    if "#,##0" in f or f == "0":
        return "int"
    return None


def is_code(code: str) -> bool:
    return code in CODES
