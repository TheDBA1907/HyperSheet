"""Old Excel files (.xls, Excel 97–2003) -> .xlsx, so the rest of HyperSheet reads them.

xlrd reads .xls (pure Python, works in the browser too). What comes over: every sheet,
the values Excel saved (also of formula cells), dates, number formats (%, thousands ...),
bold / italic / font color / fill and merged cells. What does not: the formulas themselves —
xlrd cannot read them — so the X-ray sees the formula rows as typed numbers. The import
says so; saving the file as .xlsx in Excel keeps the formulas.
"""
from __future__ import annotations

from pathlib import Path

NOTE = ("Eski Excel dosyası (.xls): formüller okunamadı, Excel'in kaydettiği değerler alındı. "
        "Formüllerin de gelmesi için dosyayı Excel'de .xlsx olarak kaydedip yeniden açın.")


class XlsError(ValueError):
    pass


def _rgb(book, index):
    try:
        rgb = book.colour_map.get(index)
    except AttributeError:
        return None
    if not rgb:
        return None
    return "%02X%02X%02X" % rgb


def convert(src: str | Path, dst: str | Path) -> Path:
    try:
        import xlrd
    except ImportError as error:   # pragma: no cover - packaged in the browser and on the server
        raise XlsError("Bu kurulumda .xls okuyucu (xlrd) yok") from error
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    try:
        book = xlrd.open_workbook(str(src), formatting_info=True)
    except Exception as error:   # xlrd raises several kinds
        raise XlsError(f".xls dosyası okunamadı: {error}") from error

    wb = Workbook()
    wb.remove(wb.active)
    for sh in book.sheets():
        ws = wb.create_sheet(title=(sh.name or "Sheet")[:31])
        for r in range(sh.nrows):
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    value = None
                elif cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        value = xlrd.xldate.xldate_as_datetime(cell.value, book.datemode)
                    except Exception:
                        value = cell.value
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    value = bool(cell.value)
                elif cell.ctype == xlrd.XL_CELL_ERROR:
                    value = None
                else:
                    value = cell.value
                    if isinstance(value, float) and value.is_integer():
                        value = int(value)
                xf = book.xf_list[cell.xf_index] if cell.xf_index is not None else None
                if value is None and xf is None:
                    continue
                out = ws.cell(row=r + 1, column=c + 1, value=value)
                if xf is None:
                    continue
                fmt = book.format_map.get(xf.format_key)
                if fmt and fmt.format_str and fmt.format_str != "General" and value is not None:
                    out.number_format = fmt.format_str
                font = book.font_list[xf.font_index] if xf.font_index < len(book.font_list) else None
                if font is not None and (font.bold or font.italic):
                    color = _rgb(book, font.colour_index)
                    out.font = Font(bold=bool(font.bold), italic=bool(font.italic),
                                    color=color if color and color != "000000" else None)
                elif font is not None:
                    color = _rgb(book, font.colour_index)
                    if color and color != "000000":
                        out.font = Font(color=color)
                bg = xf.background
                if bg is not None and bg.fill_pattern == 1:
                    color = _rgb(book, bg.pattern_colour_index)
                    if color and color != "FFFFFF":
                        out.fill = PatternFill("solid", fgColor=color)
        for (r0, r1, c0, c1) in getattr(sh, "merged_cells", []):
            if r1 - r0 > 1 or c1 - c0 > 1:
                ws.merge_cells(start_row=r0 + 1, end_row=r1, start_column=c0 + 1, end_column=c1)
    if not wb.sheetnames:
        raise XlsError(".xls dosyasında sayfa yok")
    dst = Path(dst)
    wb.save(dst)
    return dst
