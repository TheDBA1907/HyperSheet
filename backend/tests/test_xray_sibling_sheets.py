"""Aynı düzendeki sayfalar ve özet sayfa: formül yerine yazılan rakam bulunmalı, meşru girdi uyarı vermemeli."""
import pytest
from openpyxl import Workbook
from openpyxl.workbook.defined_name import DefinedName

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
    wb = branch_workbook(summary=None)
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


# --- kaynak hücre: beklenen formül hücrenin kendisine bakıyorsa rakam girdidir

def rate_workbook(formula, count=12, others="input", names=None):
    """Kur ilk sayfada elle yazılır (B8), diğer sayfalar formula(sütun) ile oradan alır.

    others: satırın kalanı "input" (her sayfada girdi), "empty" ya da "linked" (hepsi ilk sayfadan).
    """
    names = names or [f"S{i + 1}" for i in range(count)]
    wb = Workbook()
    wb.remove(wb.active)
    for n, name in enumerate(names):
        ws = wb.create_sheet(name)
        for c, label in zip("ABCDE", ["Kalem", "Kuzey", "Güney", "Doğu", "Batı"]):
            ws[f"{c}3"] = label
        for r, label in ((4, "Satış"), (5, "Maliyet"), (6, "Fark"), (8, "Kur"), (9, "Ek kur"),
                         (10, "Hedef"), (11, "Prim")):
            ws[f"A{r}"] = label
        for i, c in enumerate("BCDE"):
            ws[f"{c}4"], ws[f"{c}5"], ws[f"{c}6"] = 900 + n + i, 400 + n + i, f"={c}4-{c}5"
            ws[f"{c}9"] = 5 + n + i
            ws[f"{c}10"], ws[f"{c}11"] = f"={c}6*2", f"={c}6*0.1"
            if c == "B" or others == "linked":
                ws[f"{c}8"] = 32.5 + i if n == 0 else formula(c)
            elif others == "input":
                ws[f"{c}8"] = 20 + n + i
    return wb


@pytest.mark.parametrize("others", ["input", "empty", "linked"])
@pytest.mark.parametrize("text", [
    "=S1!{c}8", "=s1!{c}8", "='S1'!${c}$8", "=S1!${c}$8*1", "=S1!{c}8+{c}9",
    "=SUM(S1!{c}8:{c}8)", "=MAX(S1!{c}7:{c}8)", "=SUM(S1:S1!{c}8)",
])
def test_source_cell_of_other_sheets_is_an_input(tmp_path, text, others):
    wb = rate_workbook(lambda c: text.format(c=c), others=others)
    assert xray(wb, tmp_path)["issues"] == []


def test_source_cell_on_quoted_sheet_name(tmp_path):
    names = ["Ali'nin şubesi"] + [f"Şube {i}" for i in range(2, 8)]
    wb = rate_workbook(lambda c: f"='Ali''nin şubesi'!{c}8", names=names)
    assert xray(wb, tmp_path)["issues"] == []


def test_source_cell_inside_3d_range(tmp_path):
    """Kaynak sayfa, 3B aralığın iki ucunda değil arasında."""
    wb = rate_workbook(lambda c: f"=MAX(S2:S4!{c}8)", others="empty")
    wb["S1"]["B8"] = "=MAX(S2:S4!B8)"
    wb["S3"]["B8"] = 32.5
    for name in ("S2", "S4"):
        wb[name]["B8"] = None
    assert xray(wb, tmp_path)["issues"] == []


def test_several_source_cells_with_summary_sheet(tmp_path):
    wb = branch_workbook()
    for n, name in enumerate(SUBELER + ["Şirket"]):
        for r, label in ((10, "Kur"), (11, "KDV")):
            wb[name][f"B{r}"] = label
            for col in "CD":
                wb[name][f"{col}{r}"] = 0.2 * r if n == 0 else f"=Kadıköy!${col}${r}"
    assert xray(wb, tmp_path)["issues"] == []


def test_source_cell_reached_through_another_cell(tmp_path):
    wb = rate_workbook(lambda c: f"=S1!{c}9")
    wb["S1"]["B9"] = "=B8*1"
    assert xray(wb, tmp_path)["issues"] == []


def test_source_cell_reached_through_parameter_sheet(tmp_path):
    wb = rate_workbook(lambda c: "=Param!$B$2")
    ws = wb.create_sheet("Param")
    ws["A2"], ws["B2"] = "Kur", "=S1!B8"
    assert xray(wb, tmp_path)["issues"] == []


@pytest.mark.parametrize("others", ["input", "empty"])
def test_typed_number_is_still_found_when_source_is_elsewhere(tmp_path, others):
    wb = rate_workbook(lambda c: "=Param!$B$2", others=others)
    ws = wb.create_sheet("Param")
    ws["A2"], ws["B2"] = "Kur", 32.5
    assert cells(xray(wb, tmp_path)) == {("S1", "B8")}


def test_typed_number_on_non_source_sheet_is_still_found(tmp_path):
    wb = rate_workbook(lambda c: f"=S1!{c}8")
    wb["S5"]["B8"] = 31
    assert cells(xray(wb, tmp_path)) == {("S5", "B8")}


# --- karşılaştırılan sayısı az sayfada da dürüst olmalı

@pytest.mark.parametrize("products", [2, 4])
def test_formulas_that_no_check_covers_are_not_counted_on_two_sheets(tmp_path, products):
    """Rakama çevrilince hiç uyarı çıkmayan formül 'karşılaştırıldı' sayılmaz."""
    wb = branch_workbook(sheets=["Plan", "Fiili"], summary=None, products=products)
    clean = xray(wb, tmp_path)
    found = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    keep, cell.value = cell.value, 1234
                    found += (ws.title, cell.coordinate) in cells(xray(wb, tmp_path))
                    cell.value = keep
    assert clean["compared"] == found < clean["formulas"]


# --- dosyada zaten döngü varsa kaynak hücre koruması gerçek hatayı susturmamalı

@pytest.mark.parametrize("row", [8, 12])
@pytest.mark.parametrize("name", ["Kadıköy", "Konak"])
def test_typed_number_is_found_in_workbook_with_existing_loop(tmp_path, name, row):
    """Net prime, prim Net'e bakıyor: formül her sayfada kendi yerinde de döngü yapar."""
    wb = branch_workbook()
    for ws in wb.worksheets:
        ws["B12"] = "Prim"
        for col in "CDEFG":
            ws[f"{col}8"], ws[f"{col}12"] = f"={col}6-{col}7-{col}12", f"={col}8*0.1"
    assert xray(wb, tmp_path)["issues"] == []
    wb[name][f"D{row}"] = 77
    assert cells(xray(wb, tmp_path)) == {(name, f"D{row}")}


# --- kaynak hücre adlandırılmış alan ya da tam sütun / satırla okunuyorsa

def define(wb, name, target):
    wb.defined_names[name] = DefinedName(name, attr_text=target)


@pytest.mark.parametrize("others", ["input", "empty"])
@pytest.mark.parametrize("text", [
    "=Kur", "=kur*2", "=MAX(Merkez!B:B)", "=MAX('Merkez'!$B:$B)", "=SUM(Merkez!8:8)", "=SUM(Merkez!$8:$8)",
    "=INDEX(Merkez!A:E,8,2)", '=VLOOKUP("Kur",Merkez!A:B,2,0)', "=MAX(KurSütunu)",
])
def test_source_cell_read_by_name_or_whole_column(tmp_path, text, others):
    names = ["Merkez"] + [f"Şube {i}" for i in range(2, 13)]
    wb = rate_workbook(lambda c: text, others=others, names=names)
    define(wb, "Kur", "Merkez!$B$8")
    define(wb, "KurSütunu", "Merkez!$B:$B")
    assert xray(wb, tmp_path)["issues"] == []


def test_defined_name_inside_quoted_sheet_name_is_not_replaced(tmp_path):
    names = ["Ana Kur Sayfası"] + [f"S{i}" for i in range(2, 8)]
    wb = rate_workbook(lambda c: "='Ana Kur Sayfası'!B8", names=names)
    define(wb, "Kur", "S2!$B$9")
    assert xray(wb, tmp_path)["issues"] == []


@pytest.mark.parametrize("text", [
    "=Kur", "=SUM(Veri!B:B)", "=SUM(Veri!2:2)", '=SUMIFS(Veri!B:B,Veri!A:A,"Kur")',
    "=OFFSET(Veri!$A$1,1,1)", '=INDIRECT("Veri!B2")', "=TanımsızAd", '=IF(Veri!B2>0,Veri!B2,"Kur")',
])
def test_typed_number_is_found_when_name_or_column_points_elsewhere(tmp_path, text):
    wb = rate_workbook(lambda c: text)
    wb["S1"]["B8"] = text
    ws = wb.create_sheet("Veri")
    ws["A2"], ws["B2"] = "Kur", 32.5
    define(wb, "Kur", "Veri!$B$2")
    wb["S5"]["B8"] = 31
    assert cells(xray(wb, tmp_path)) == {("S5", "B8")}


# --- formüle benzeyen ama çözümlenemeyen metin

@pytest.mark.parametrize("text", ["='x", '="a', "=["])
def test_unparsable_text_does_not_crash(tmp_path, text):
    wb = rate_workbook(lambda c: text, others="linked")
    for c in "BCDE":
        wb["S1"][f"{c}8"] = text
    wb["S5"]["B8"] = 3
    assert cells(xray(wb, tmp_path)) == {("S5", "B8")}
