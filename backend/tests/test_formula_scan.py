"""Formül taraması: tablo düzeni tanınmayan sayfalarda da formülleri kontrol etmeli."""
from datetime import date

from openpyxl import Workbook

from app.services import excel_xray


def xray(wb, tmp_path):
    path = tmp_path / "x.xlsx"
    wb.save(path)
    return excel_xray.to_dict(excel_xray.analyze(str(path)))


def odd_layout():
    """Solda sayı (sıra no), üstte tarih başlık: tablo modeli çıkmaz."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for c in range(2, 10):
        ws.cell(1, c, date(2026, c, 1))
    for r in range(2, 5):
        ws.cell(r, 1, r)
    for c in range(2, 10):
        L = ws.cell(1, c).column_letter
        ws.cell(2, c, 100 + c)
        ws.cell(3, c, 40 + c)
        ws.cell(4, c, f"={L}2-{L}3")
    return wb, ws


def cells(x):
    return {(i["sheet"], i["cell"]) for i in x["issues"]}


def test_unrecognised_layout_is_still_checked(tmp_path):
    wb, ws = odd_layout()
    ws["E4"] = 55
    x = xray(wb, tmp_path)
    assert cells(x) == {("Plan", "E4")}
    assert x["unmapped_sheets"] == ["Plan"] and x["text_sheets"] == []
    assert x["compared"] == x["formulas"] == 7


def test_clean_sheet_and_harmless_differences(tmp_path):
    wb, ws = odd_layout()
    ws["E4"] = "=+E2-E3"            # baştaki + önemsiz
    ws["F4"] = "=F$2-F$3"           # $ farkı aynı hücrelere bakar
    assert xray(wb, tmp_path)["issues"] == []


def test_second_table_below_is_not_an_error(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Kalem", "Adet", "Fiyat", "Tutar"])
    for r in range(2, 12):
        ws.append([f"A{r}", r, 2, f"=B{r}*C{r}"])
    ws.append(["Opsiyon", "Adet", "Fiyat", "Tutar"])
    for r in range(13, 18):
        ws.append([f"B{r}", r, 2, f"=B{r}*C{r}*0.9"])
    assert xray(wb, tmp_path)["issues"] == []


def test_ref_error_is_grouped(tmp_path):
    wb, ws = odd_layout()
    for a in ("B6", "C6", "D6"):
        ws[a] = "=SUM(#REF!)"
    x = xray(wb, tmp_path)
    assert len(x["issues"]) == 1 and "3 hücrede" in x["issues"][0]["found"]


def test_subtotal_inside_a_run_is_not_an_error(tmp_path):
    wb, ws = odd_layout()
    ws["F4"] = "=SUM(B4:E4)"
    assert xray(wb, tmp_path)["issues"] == []


def test_lonely_formulas_are_reported_as_not_compared(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["A2"], ws["C5"] = 1, 2, "=A1+A2"
    x = xray(wb, tmp_path)
    assert x["formulas"] == 1 and x["compared"] == 0 and x["issues"] == []


def test_flat_table_formulas_are_checked(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["Bölge", "Adet", "Fiyat", "Tutar"])
    for r in range(2, 30):
        ws.append(["Ege", r, 5, f"=B{r}*C{r}"])
    ws["D15"] = 999
    assert cells(xray(wb, tmp_path)) == {(ws.title, "D15")}
