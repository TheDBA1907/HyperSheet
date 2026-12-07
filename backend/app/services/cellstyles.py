"""Cell styles: bold, italic, text color, fill, borders and conditional rules.

A small fixed palette (like Excel's quick colors): the browser draws them with CSS
classes (hs-c-red, hs-f-yellow, hs-cf-green ...), Excel gets the same hex values.

Style  : {"b": true, "i": true, "c": "red", "f": "yellow", "bd": "tb"}   (bd: sides t r b l)
Rule   : {"op": "gt"|"lt"|"between"|"eq"|"neg", "v": 100, "v2": 200, "s": "red"}

Workbook: formats["styles"][dim][member] = style, formats["cond"][dim][member] = [rule, ...]
(the format follows the item). Workbench: per cell.
"""
from __future__ import annotations

COLORS = {   # text
    "red": "C00000", "orange": "C55A11", "green": "2E7D32", "blue": "1F4E9C",
    "purple": "7030A0", "gray": "7F7F7F", "white": "FFFFFF",
}
FILLS = {
    "yellow": "FFF2CC", "green": "E2EFDA", "red": "FCE4E4", "blue": "DDEBF7",
    "orange": "FDE9D9", "gray": "EDEDED", "purple": "ECE1F5", "navy": "1F4E79",
}
COND = {     # Excel's "Highlight cells" presets: (fill, text)
    "red": ("FFC7CE", "9C0006"), "green": ("C6EFCE", "006100"),
    "yellow": ("FFEB9C", "9C5700"), "redtext": (None, "C00000"),
}
OPS = {"gt", "lt", "between", "eq", "neg"}
SIDES = "trbl"


class StyleError(ValueError):
    pass


def clean_style(s: dict) -> dict:
    if not isinstance(s, dict):
        raise StyleError("Geçersiz biçim")
    out = {}
    for k, v in s.items():
        if k in ("b", "i"):
            if v:
                out[k] = True
        elif k == "c":
            if v not in COLORS:
                raise StyleError(f"Bilinmeyen yazı rengi: {v}")
            out[k] = v
        elif k == "f":
            if v not in FILLS:
                raise StyleError(f"Bilinmeyen dolgu rengi: {v}")
            out[k] = v
        elif k == "bd":
            if not isinstance(v, str) or any(ch not in SIDES for ch in v):
                raise StyleError("Kenarlık yalnızca t, r, b, l olabilir")
            sides = "".join(ch for ch in SIDES if ch in v)
            if sides:
                out[k] = sides
        else:
            raise StyleError(f"Bilinmeyen biçim: {k}")
    return out


def clean_rule(r: dict) -> dict:
    if not isinstance(r, dict) or r.get("op") not in OPS:
        raise StyleError("Bilinmeyen koşul")
    if r.get("s") not in COND:
        raise StyleError("Bilinmeyen koşul rengi")
    out = {"op": r["op"], "s": r["s"]}
    for k in ("v", "v2"):
        if r.get(k) is not None:
            try:
                out[k] = float(r[k])
            except (TypeError, ValueError):
                raise StyleError("Koşul değeri sayı olmalı")
    if out["op"] in ("gt", "lt", "eq") and "v" not in out:
        raise StyleError("Koşul için bir değer gerekli")
    if out["op"] == "between" and ("v" not in out or "v2" not in out):
        raise StyleError("Arasında için iki değer gerekli")
    return out


def matches(rule: dict, value) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    op, v = rule["op"], rule.get("v")
    if op == "gt":
        return value > v
    if op == "lt":
        return value < v
    if op == "eq":
        return abs(value - v) < 1e-9
    if op == "between":
        lo, hi = sorted((v, rule["v2"]))
        return lo <= value <= hi
    if op == "neg":
        return value < 0
    return False


# ---------------------------------------------------------------- Excel (openpyxl)

def _hex(color) -> str | None:
    """openpyxl Color -> 'RRGGBB' (only plain RGB; theme colors are skipped)."""
    try:
        if color is None or color.type != "rgb" or not isinstance(color.rgb, str):
            return None
        rgb = color.rgb[-6:].upper()
        return rgb if len(rgb) == 6 else None
    except AttributeError:
        return None


def _nearest(rgb: str, palette: dict[str, str], limit: int = 120) -> str | None:
    def parts(h):
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r, g, b = parts(rgb)
    best, dist = None, None
    for name, h in palette.items():
        r2, g2, b2 = parts(h)
        d = ((r - r2) ** 2 + (g - g2) ** 2 + (b - b2) ** 2) ** 0.5
        if dist is None or d < dist:
            best, dist = name, d
    return best if dist is not None and dist <= limit else None


def from_excel_cell(cell) -> dict:
    """Style of an Excel cell in our palette (unknown colors are left out)."""
    s = {}
    font = cell.font
    if font is not None:
        if font.b:
            s["b"] = True
        if font.i:
            s["i"] = True
        rgb = _hex(font.color)
        if rgb and rgb != "000000":
            name = _nearest(rgb, COLORS)
            if name:
                s["c"] = name
    fill = cell.fill
    if fill is not None and fill.fill_type == "solid":
        rgb = _hex(fill.fgColor)
        if rgb and rgb != "FFFFFF":
            name = _nearest(rgb, FILLS, limit=60)
            if name:
                s["f"] = name
    border = cell.border
    if border is not None:
        sides = "".join(ch for ch, side in zip(SIDES, (border.top, border.right, border.bottom, border.left))
                        if side is not None and side.style)
        if sides:
            s["bd"] = sides
    return s


def apply_to_excel(cell, style: dict | None, rule_style: str | None = None) -> None:
    """Write a style (and a matched conditional color) onto an openpyxl cell."""
    from openpyxl.styles import Border, Font, PatternFill, Side

    style = style or {}
    color = COLORS.get(style.get("c"))
    fill = FILLS.get(style.get("f"))
    if rule_style in COND:
        cf_fill, cf_text = COND[rule_style]
        fill = cf_fill or fill
        color = cf_text or color
    if style.get("b") or style.get("i") or color:
        old = cell.font
        cell.font = Font(name=old.name, size=old.size, bold=bool(style.get("b")) or old.b,
                         italic=bool(style.get("i")) or old.i, color=color or old.color)
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)
    bd = style.get("bd")
    if bd:
        thin = Side(style="thin", color="000000")
        old = cell.border
        cell.border = Border(
            top=thin if "t" in bd else old.top, right=thin if "r" in bd else old.right,
            bottom=thin if "b" in bd else old.bottom, left=thin if "l" in bd else old.left)


_EXCEL_OPS = {"gt": "greaterThan", "lt": "lessThan", "between": "between", "eq": "equal", "neg": "lessThan"}
_FROM_EXCEL_OPS = {"greaterThan": "gt", "lessThan": "lt", "between": "between", "equal": "eq"}


def excel_rule(rule: dict):
    """Our rule -> openpyxl CellIsRule (so the rule stays a rule in Excel)."""
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Font, PatternFill

    cf_fill, cf_text = COND[rule["s"]]
    op = rule["op"]
    if op == "neg":
        formula = ["0"]
    elif op == "between":
        formula = [repr(rule["v"]), repr(rule["v2"])]
    else:
        formula = [repr(rule["v"])]
    kw = {"font": Font(color=cf_text)}
    if cf_fill:
        kw["fill"] = PatternFill(start_color=cf_fill, end_color=cf_fill, fill_type="solid")
    return CellIsRule(operator=_EXCEL_OPS[op], formula=formula, **kw)


def rules_from_excel(ws, row: int, col: int) -> list[dict]:
    """Simple 'cell value' rules of an Excel sheet that cover (row, col), in our palette."""
    out = []
    try:
        ranges = ws.conditional_formatting
    except AttributeError:
        return out
    for cf in ranges:
        if not any(r.min_row <= row <= r.max_row and r.min_col <= col <= r.max_col for r in cf.sqref.ranges):
            continue
        for rule in cf.rules:
            if rule.type != "cellIs" or rule.operator not in _FROM_EXCEL_OPS:
                continue
            try:
                values = [float(f) for f in rule.formula]
            except (TypeError, ValueError):
                continue
            op = _FROM_EXCEL_OPS[rule.operator]
            r = {"op": op, "v": values[0]}
            if op == "between":
                if len(values) < 2:
                    continue
                r["v2"] = values[1]
            if op == "lt" and values[0] == 0:
                r = {"op": "neg"}
            dxf = rule.dxf
            fill_rgb = _hex(dxf.fill.bgColor) or _hex(dxf.fill.fgColor) if dxf is not None and dxf.fill is not None else None
            text_rgb = _hex(dxf.font.color) if dxf is not None and dxf.font is not None else None
            r["s"] = _preset(fill_rgb, text_rgb)
            out.append(r)
    return out


def _preset(fill_rgb: str | None, text_rgb: str | None) -> str:
    if fill_rgb:
        best = _nearest(fill_rgb, {k: v[0] for k, v in COND.items() if v[0]}, limit=200)
        if best:
            return best
    return "redtext" if text_rgb else "red"
