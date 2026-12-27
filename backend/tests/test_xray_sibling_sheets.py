"""Aynı düzendeki sayfalar ve özet sayfa: formül yerine yazılan rakam bulunmalı, meşru girdi uyarı vermemeli."""
import pytest
from openpyxl import Workbook

from app.services import excel_xray

SUBELER = ["Kadıköy", "Beşiktaş", "Bornova", "Çankaya", "Nilüfer", "Konak"]


def branch_workbook(sheets=SUBELER, summary="Şirket", products=4):
    """Örnek dosyadan farklı düzen: şube sayfaları, tablo C6'dan başlar, toplam altta ve sağda.

    Satırlar: 6 Adet (girdi), 7 İade (girdi), 8 Net (formül), 9 Oran (formül). Son sütun Tümü.
    """
    wb = Workbook()
    wb.remove(wb.active)
    cols = [chr(ord("C") + i) for i in range(products)]
    last = chr(ord("C") + products)

    def fill(ws, source):
        ws["B5"] = "Satır"
        for i, col in enumerate(cols):
            ws[f"{col}5"] = f"Ürün {i + 1}"
        ws[f"{last}5"] = "Tümü"
        for r, label in zip(range(6, 10), ["Adet", "İade", "Net", "Oran"]):
            ws[f"B{r}"] = label
        for i, col in enumerate(cols):
            for r in (6, 7):
                ws[f"{col}{r}"] = source(col, r, i)
        for col in cols + [last]:
            ws[f"{col}8"] = f"={col}6-{col}7"
            ws[f"{col}9"] = f"=IF({col}6=0,0,{col}7/{col}6)"
        for r in (6, 7):
            ws[f"{last}{r}"] = f"=SUM({cols[0]}{r}:{cols[-1]}{r})"

    for n, name in enumerate(sheets):
        fill(wb.create_sheet(name), lambda col, r, i, n=n: 500 // (r - 5) + 7 * n + i)
    if summary:
        fill(wb.create_sheet(summary), lambda col, r, i: "=" + "+".join(f"{s}!{col}{r}" for s in sheets))
    return wb


def xray(wb, tmp_path):
    path = tmp_path / "x.xlsx"
    wb.save(path)
    return excel_xray.to_dict(excel_xray.analyze(str(path)))


def cells(x):
    return {(i["sheet"], i["cell"]) for i in x["issues"]}


# --- 1. kardeş sayfalarda toplam hücresi

@pytest.mark.parametrize("cell", ["G6", "G7"])
@pytest.mark.parametrize("sheet", ["Kadıköy", "Çankaya", "Konak"])
def test_typed_total_is_found_from_sibling_sheets(tmp_path, sheet, cell):
    wb = branch_workbook()
    wb[sheet][cell] = 1234
    x = xray(wb, tmp_path)
    assert cells(x) == {(sheet, cell)}
    assert "elle yazılmış rakam" in x["issues"][0]["found"]
    assert "5 sayfada" in x["issues"][0]["expected"]


def test_typed_total_is_found_without_summary_sheet(tmp_path):
    wb = branch_workbook(sheets=["Q1", "Q2", "Q3", "Q4"], summary=None)
    wb["Q3"]["G6"] = 1234
    assert cells(xray(wb, tmp_path)) == {("Q3", "G6")}


# --- 2. özet sayfa

@pytest.mark.parametrize("cell", [f"{c}{r}" for c in "CDEFG" for r in (6, 7, 8, 9)])
def test_typed_number_on_summary_sheet_is_found(tmp_path, cell):
    wb = branch_workbook()
    wb["Şirket"][cell] = 1234
    assert cells(xray(wb, tmp_path)) == {("Şirket", cell)}


def test_typed_number_among_3d_sums_is_found(tmp_path):
    wb = branch_workbook()
    for col in "CDEF":
        for r in (6, 7):
            wb["Şirket"][f"{col}{r}"] = f"=SUM(Kadıköy:Konak!{col}{r})"
    wb["Şirket"]["C6"] = 1234
    assert cells(xray(wb, tmp_path)) == {("Şirket", "C6")}


# --- 3. karşılaştırılan sayısı

def test_formula_without_expectation_is_not_counted_as_compared(tmp_path):
    clean = xray(branch_workbook(), tmp_path)
    assert clean["compared"] == clean["formulas"]
    wb = branch_workbook()
    wb["Bornova"]["C6"] = "=250*2"          # diğer sayfalarda girdi: karşılaştırılacak benzeri yok
    x = xray(wb, tmp_path)
    assert x["issues"] == []
    assert x["formulas"] == clean["formulas"] + 1
    assert x["compared"] == clean["compared"]


def test_flagged_formula_is_counted_as_compared(tmp_path):
    wb = branch_workbook()
    wb["Bornova"]["D8"] = "=D6-D7-1"
    x = xray(wb, tmp_path)
    assert cells(x) == {("Bornova", "D8")}
    assert x["compared"] == x["formulas"]


# --- yanlış alarm olmamalı

@pytest.mark.parametrize("products", [1, 2, 3, 4, 7])
def test_clean_workbook_has_no_issues(tmp_path, products):
    assert xray(branch_workbook(products=products), tmp_path)["issues"] == []


def test_typed_total_is_legitimate_when_breakdown_is_empty(tmp_path):
    wb = branch_workbook()
    for col in "CDEF":
        wb["Bornova"][f"{col}7"] = None     # ürün kırılımı yok, yalnızca toplam biliniyor
    wb["Bornova"]["G7"] = 90
    assert xray(wb, tmp_path)["issues"] == []


def test_opening_balance_typed_only_on_first_sheet(tmp_path):
    wb = branch_workbook(summary=None)
    for n, name in enumerate(SUBELER):
        wb[name]["B10"] = "Devir"
        for col in "CDEF":
            wb[name][f"{col}10"] = 40 if n == 0 else f"={SUBELER[n - 1]}!{col}8"
    assert xray(wb, tmp_path)["issues"] == []


def test_totals_typed_on_several_sheets_are_not_an_exception(tmp_path):
    wb = branch_workbook()
    for name in SUBELER[:2]:
        wb[name]["G6"] = 1234
    assert xray(wb, tmp_path)["issues"] == []


def test_two_sheets_are_not_enough_evidence(tmp_path):
    wb = branch_workbook(sheets=["Plan", "Fiili"], summary=None)
    wb["Fiili"]["G6"] = 1234
    assert xray(wb, tmp_path)["issues"] == []


@pytest.mark.parametrize("products", [1, 2, 4])
def test_input_row_on_summary_sheet_is_legitimate(tmp_path, products):
    """Birim fiyat toplanmaz: özet sayfada elle yazılması hata değildir."""
    wb = branch_workbook(products=products)
    for ws in wb.worksheets:
        for r, label in ((10, "Personel"), (11, "Kira"), (12, "Fiyat")):
            ws[f"B{r}"] = label
            for i in range(products):
                col = chr(ord("C") + i)
                total = ws.title == "Şirket" and label != "Fiyat"
                ws[f"{col}{r}"] = "=" + "+".join(f"{s}!{col}{r}" for s in SUBELER) if total else 20 + r + i
    assert xray(wb, tmp_path)["issues"] == []


def test_whole_row_typed_on_summary_sheet_is_deliberate(tmp_path):
    wb = branch_workbook()
    for col in "CDEFG":
        wb["Şirket"][f"{col}9"] = 0.5
    assert xray(wb, tmp_path)["issues"] == []
