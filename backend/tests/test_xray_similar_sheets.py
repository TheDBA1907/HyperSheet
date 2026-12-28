"""Gerçek dosyalardaki düzenler: yalnız başka sayfaya bakan raporlar, neredeyse aynı sayfalar, formüle eklenmiş rakam."""
from datetime import date, datetime

import pytest
from openpyxl import Workbook

from app.services import excel_xray


def analyze(wb, tmp_path):
    path = tmp_path / "x.xlsx"
    wb.save(path)
    return excel_xray.to_dict(excel_xray.analyze(str(path)))


def cells(x):
    return {(i["sheet"], i["cell"]) for i in x["issues"]}


def issue(x, sheet, cell):
    return next(i for i in x["issues"] if (i["sheet"], i["cell"]) == (sheet, cell))


# --------------------------------------------------------------------------- 1. çökme

@pytest.mark.parametrize("count", [2, 3])
def test_report_sheets_that_only_read_other_sheets_do_not_crash(tmp_path, count):
    wb = Workbook()
    wb.active.title = "Veri"
    wb.active["A1"] = "x"
    for n in range(count):
        ws = wb.create_sheet(f"Rapor {n + 1}")
        ws["A3"], ws["B3"], ws["C3"] = "Kalem", "Kuzey", "Güney"
        for r in (4, 5):
            ws[f"A{r}"], ws[f"B{r}"], ws[f"C{r}"] = f"Satır {r}", "=Veri!B1", "=Veri!C1"
    x = analyze(wb, tmp_path)
    assert x["issues"] == []
    assert [m["kind"] for m in x["models"]] == ["report"] * count


def test_same_layout_without_data_in_the_table_area_does_not_crash(tmp_path):
    """Rakamların kiminde satır, kiminde sütun başlığı yok: iki sayfanın da tablo alanı boş kalır."""
    wb = Workbook()
    wb.remove(wb.active)
    for name in ("Bir", "İki"):
        ws = wb.create_sheet(name)
        ws["A2"], ws["D1"] = "Satır", "Sütun"
        ws["C2"], ws["D3"] = 5, 6
    assert analyze(wb, tmp_path)["issues"] == []


# --------------------------------------------------------------------------- 2. benzer sayfalar

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May"]


def daily_workbook(names=MONTHS, products=6, heading=lambda n, name: f"Report {name} 2001"):
    """Solda sayı (ürün kodu), başlıkta ay: tablo modeli çıkmaz. Toplam sütunu ve satırı formül."""
    wb = Workbook()
    wb.remove(wb.active)
    source = wb.create_sheet("Data")
    for r in range(1, 200):
        source.cell(r, 1, r * 3)
    last = 4 + products
    for n, name in enumerate(names):
        ws = wb.create_sheet(name)
        ws["A1"] = heading(n, name)
        ws["A3"] = 7
        for c, text in zip("BCDEF", ("Open", "In", "Out", "Close", "Value")):
            ws[f"{c}3"] = text
        for r in range(4, last):
            ws[f"A{r}"] = 1000 + r
            ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"] = 10 * r + n, 5 + n, 3 + r
            ws[f"E{r}"] = f"=B{r}+C{r}-D{r}"
            ws[f"F{r}"] = f"=E{r}*Data!A{r + 20 * n}"
        for c in "BCDEF":
            ws[f"{c}{last}"] = f"=SUM({c}4:{c}{last - 1})"
        ws[f"C{last + 2}"] = f"=E{last}/B{last}"
        ws[f"C{last + 4}"] = f"=F{last}-E{last}"
    return wb


@pytest.mark.parametrize("names", [MONTHS, ["3-1", "3-2", "3-3", "3-4"], ["Ocak", "Şubat", "Mart"]])
@pytest.mark.parametrize("cell", ["E4", "F9", "B10", "F10", "C12", "C14"])
def test_typed_number_is_found_from_similar_sheets(tmp_path, names, cell):
    wb = daily_workbook(names)
    assert cells(analyze(wb, tmp_path)) == set()
    wb[names[1]][cell] = 1234
    x = analyze(wb, tmp_path)
    assert cells(x) == {(names[1], cell)}
    i = issue(x, names[1], cell)
    assert "elle yazılmış rakam: 1.234" in i["found"] and "benzer" in i["expected"]


def test_dates_in_heading_and_extra_rows_do_not_hide_similarity(tmp_path):
    wb = daily_workbook(heading=lambda n, name: datetime(2001, n + 1, 1))
    wb["Apr"]["H4"], wb["Apr"]["H5"] = "note", "=B4*2"
    wb["Feb"]["C12"] = 9.5
    assert cells(analyze(wb, tmp_path)) == {("Feb", "C12")}


def test_different_formula_is_found_from_similar_sheets(tmp_path):
    wb = daily_workbook()
    wb["Mar"]["C12"] = "=E10/B9"
    x = analyze(wb, tmp_path)
    assert cells(x) == {("Mar", "C12")}
    assert "farklı formül" in issue(x, "Mar", "C12")["found"]


def test_two_sheets_need_many_common_formulas(tmp_path):
    big = daily_workbook(["v1", "v2"], products=12)
    big["v2"]["C18"] = 7
    assert cells(analyze(big, tmp_path)) == {("v2", "C18")}
    big["v2"]["C18"] = "=E16/B15"           # iki sayfada hangisinin doğru olduğu bilinemez
    assert cells(analyze(big, tmp_path)) == set()
    small = daily_workbook(["v1", "v2"], products=4)
    small["v2"]["C10"] = 7
    assert cells(analyze(small, tmp_path)) == set()


def test_compared_counts_only_what_similar_sheets_cover(tmp_path):
    x = analyze(daily_workbook(), tmp_path)
    assert x["compared"] == x["formulas"]
    wb = daily_workbook()
    wb["Feb"]["K30"] = "=B4*Data!A1"        # başka hiçbir sayfada karşılığı yok
    y = analyze(wb, tmp_path)
    assert (y["formulas"], y["compared"]) == (x["formulas"] + 1, x["compared"])


def test_opening_balance_and_running_total_chain(tmp_path):
    """Her ay öncekine bakar; ilk ayda devir elle yazılır, birikimli toplam da başka türlüdür."""
    wb = daily_workbook()
    for n, name in enumerate(MONTHS):
        ws, prev = wb[name], MONTHS[n - 1]
        ws["H4"] = 400 if n == 0 else f"={prev}!H6"
        ws["H6"] = "=H4+E10"
        ws["H8"] = "=F10" if n == 0 else f"=F10+{prev}!H8"
    assert cells(analyze(wb, tmp_path)) == set()


def test_deliberate_differences_on_similar_sheets(tmp_path):
    wb = daily_workbook()
    ws = wb["Mar"]
    for r in range(4, 8):                    # bir blok elle: bilinçli düzen
        ws[f"F{r}"] = 50 + r
    ws["C14"] = 0                            # boş yer tutucu
    assert cells(analyze(wb, tmp_path)) == set()


def test_source_cell_on_similar_sheets_is_an_input(tmp_path):
    wb = daily_workbook()
    for n, name in enumerate(MONTHS):
        wb[name]["H4"] = 32.5 if n == 0 else "=Jan!H4"
    assert cells(analyze(wb, tmp_path)) == set()
    wb["Apr"]["H4"] = 31
    assert cells(analyze(wb, tmp_path)) == {("Apr", "H4")}


def test_sheets_with_unrelated_formulas_are_not_siblings(tmp_path):
    wb = daily_workbook(["Jan", "Feb", "Mar"])
    ws = wb.create_sheet("Other")
    for r in range(4, 16):
        ws[f"E{r}"], ws[f"F{r}"] = r, f"=E{r}*2"
    ws["B10"] = 3
    assert cells(analyze(wb, tmp_path)) == set()


# --------------------------------------------------------------------------- 3. formüle eklenmiş rakam

def one_formula(text, tmp_path, fmt=None, before=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "S"
    for r in range(1, 8):
        ws[f"B{r}"], ws[f"C{r}"] = 40 + r, 900 + r
    if before:
        before(ws)
    ws["F9"] = text
    if fmt:
        ws["F9"].number_format = fmt
    return analyze(wb, tmp_path)


@pytest.mark.parametrize("text, number", [
    ("=-(B4+271)", "271"), ("=B4+271", "271"), ("=+B4-3333.25", "3.333,25"), ("=271+B4", "271"),
    ("=6000500-C7", "6.000.500"), ("=SUM(B1:B7)+500", "500"), ("=SUM(B1:B7,500)", "500"),
    ("=(B4+271)/1000", "271"), ("=(B4+271)*-1", "271"), ("=B4*C4+5000", "5.000"), ("=B4/12+271", "271"),
    ("=S!B4+-7654", "7.654"), ("=B4+640-2222.5", "640"), ("=ROUND(B4/C4,2)+450", "450"),
    ("=IF(B4>0,B4,0)+450", "450"),
])
def test_number_added_to_a_formula_is_reported(tmp_path, text, number):
    x = one_formula(text, tmp_path)
    assert cells(x) == {("S", "F9")}
    i = x["issues"][0]
    assert "formülün içine elle eklenmiş rakam" in i["found"] and number in i["found"]
    assert text.lstrip("=") in i["found"] and "ayrı bir hücre" in i["expected"]


@pytest.mark.parametrize("text", [
    "=4125+79", "=B4*12", "=B4/12", "=B4*1", "=B4/C4*100", "=B4*1.18", "=1-B4", "=B4+1", "=B4-1", "=B4*(1+C4)",
    "=100-B4", "=24-B4", "=B4/C4*100-100", "=B4*9/5+32", "=(B4-32)*5/9", "=B4+0.05", "=B4+5%", "=C4+2000",
    "=ROUND(B4,2)", "=VLOOKUP(B4,B1:C7,2,0)", "=IF(B4>271,B4,C4)", "=IF(B4>500,B4+300,C4)", '="No "&B4+271',
    "=B4+271>C4", "=COUNT(B1:B7)+15", "=DATE(YEAR(B4),MONTH(B4)+1,15)", "=ROW(B4)+15", "=INDEX(B1:B7,B4-40)",
    '=IF(B4="a+271",C4,B4)',
])
def test_ordinary_constants_are_not_reported(tmp_path, text):
    assert cells(one_formula(text, tmp_path)) == set()


def test_adding_days_to_a_date_is_not_reported(tmp_path):
    assert cells(one_formula("=B4+45", tmp_path, fmt="dd.mm.yyyy")) == set()

    def dated(ws):
        ws["B4"] = date(2001, 3, 1)
    assert cells(one_formula("=B4+45", tmp_path, before=dated)) == set()


def test_constant_repeated_in_a_column_is_a_rule(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "S"
    for r in (2, 3, 5, 8, 9):
        ws[f"B{r}"], ws[f"C{r}"] = 100 * r, f"=B{r}+250"
    ws["A12"], ws["A13"] = 100, "=A12+50"
    ws["A14"], ws["A15"] = "=A13+50", "=A14+50"
    assert cells(analyze(wb, tmp_path)) == set()
    ws["C3"] = "=B3+275"
    assert cells(analyze(wb, tmp_path)) == {("S", "C3")}


def test_one_cell_gives_one_warning(tmp_path):
    """Hem benzer sayfalardan farklı hem rakam eklenmiş: tek ve daha açık uyarı."""
    wb = daily_workbook()
    wb["Mar"]["C12"] = "=E10/B10+450"
    x = analyze(wb, tmp_path)
    assert [(i["sheet"], i["cell"]) for i in x["issues"]] == [("Mar", "C12")]
    assert "elle eklenmiş rakam: 450" in x["issues"][0]["found"]


def test_last_row_of_a_shorter_table_is_not_an_error(tmp_path):
    """Ödeme tablosu bir sayfada daha kısa: son satırın formülü bilerek farklıdır."""
    wb = Workbook()
    wb.remove(wb.active)
    for name, last in (("Loan A", 30), ("Loan B", 27), ("Loan C", 30)):
        ws = wb.create_sheet(name)
        ws["A2"], ws["B2"], ws["C2"] = "Open", "Interest", "Paid"
        for r in range(3, last + 1):
            ws[f"A{r}"] = 5000 if r == 3 else f"=A{r - 1}+B{r - 1}-C{r - 1}"
            ws[f"B{r}"], ws[f"C{r}"] = f"=A{r}*0.01", f"=B{r}" if r < last else f"=B{r}+A{r}"
    assert cells(analyze(wb, tmp_path)) == set()


def test_two_versions_and_the_neighbour_together_show_the_wrong_formula(tmp_path):
    """Tek benzer sayfa yetmez; kendi sayfasındaki komşusu da aynı şeyi söylüyorsa hangisinin yanlış olduğu bellidir."""
    wb = daily_workbook(["v1", "v2"], products=12)
    wb["v2"]["E4"] = "=B4+C4-D5"
    x = analyze(wb, tmp_path)
    assert cells(x) == {("v2", "E4")} and "bu hücrede farklı" in issue(x, "v2", "E4")["found"]


def test_two_versions_that_differ_in_a_block(tmp_path):
    """İkinci sürümde bir bölüm değişmiş olsa da kalan formüller tanıklık eder."""
    wb = daily_workbook(["v1", "v2"], products=12)
    for r in range(5, 11):
        wb["v2"][f"F{r}"] = f"=E{r}*2"
    assert cells(analyze(wb, tmp_path)) == set()
    wb["v2"]["C18"] = 7
    assert cells(analyze(wb, tmp_path)) == {("v2", "C18")}


def test_zero_placeholder_on_another_sheet_does_not_vote(tmp_path):
    wb = daily_workbook()
    wb["Jan"]["C14"], wb["Apr"]["C14"] = 0, 77
    assert cells(analyze(wb, tmp_path)) == {("Apr", "C14")}


def test_block_that_is_filled_by_hand_on_one_sheet(tmp_path):
    """Kardeşlerde formül olan blok bu sayfada boş, birkaç yerine rakam girilmiş: o blok burada girdi alanıdır."""
    wb = daily_workbook(products=14)
    for name in MONTHS:
        for r in range(30, 34):
            for c in "HIJK":
                wb[name][f"{c}{r}"] = f"={c}{r + 10}*2"
                wb[name][f"{c}{r + 10}"] = r
    for r in range(30, 34):
        for c in "HIJK":
            wb["Mar"][f"{c}{r}"] = 300 + r if (c, r) in {("H", 31), ("J", 31), ("I", 33)} else None
    assert cells(analyze(wb, tmp_path)) == set()
    wb["Feb"]["I31"] = 5
    assert cells(analyze(wb, tmp_path)) == {("Feb", "I31")}


def test_single_witness_is_not_enough_when_other_sheets_have_numbers(tmp_path):
    wb = daily_workbook(products=16)
    for name in MONTHS:
        wb[name]["H4"] = 0
    wb["Jan"]["H4"], wb["Feb"]["H4"] = "=E4+E5", 88
    assert cells(analyze(wb, tmp_path)) == set()


def test_prior_month_value_typed_on_the_first_sheet(tmp_path):
    """Şubat Ocak'a, Mart Şubat'a bakar; ilk ayın önceki ay değeri elle yazılır. Hücre hiçbir şeyin kaynağı değildir."""
    wb = daily_workbook()
    for n, name in enumerate(MONTHS):
        wb[name]["H4"] = 380 if n == 0 else f"={MONTHS[n - 1]}!E10"
    assert cells(analyze(wb, tmp_path)) == set()


def test_part_of_a_row_filled_by_hand_with_zeros_elsewhere(tmp_path):
    """Yan yana rakamların bir kısmında öbür sayfalar anlaşmasa da parça bilerek elle doldurulmuştur."""
    wb = daily_workbook(products=14)
    for n, name in enumerate(MONTHS):
        for i, c in enumerate("HIJKLM"):
            wb[name][f"{c}30"] = f"={c}31*2"
            wb[name][f"{c}31"] = i
    for c in "IJKL":
        wb["Mar"][f"{c}30"] = 700
    wb["Jan"]["J30"], wb["Feb"]["J30"], wb["Jan"]["K30"], wb["Feb"]["K30"] = 1, 1, 1, 1
    assert cells(analyze(wb, tmp_path)) == set()


def test_sheets_that_share_only_a_part_are_not_siblings(tmp_path):
    wb = daily_workbook(["Jan", "Feb", "Mar"], products=16)
    ws = wb.create_sheet("Other")
    for r in range(4, 16):                   # E sütunu aynı, gerisi başka bir sayfa
        ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"], ws[f"E{r}"] = r, 2, 1, f"=B{r}+C{r}-D{r}"
    ws["B20"], ws["E20"], ws["C22"] = 7, 8, 5
    assert cells(analyze(wb, tmp_path)) == set()


def test_lists_of_links_are_not_siblings(tmp_path):
    """Her hücresi =Veri!A7 olan iki sayfanın biçimi zorunlu olarak aynıdır; bu benzerlik kanıtı değildir."""
    wb = Workbook()
    wb.active.title = "Veri"
    for r in range(1, 200):
        wb.active.cell(r, 1, r)
    for n in range(4):
        ws = wb.create_sheet(f"Liste {n}")
        for r in range(2, 30, 2):
            ws[f"B{r}"] = f"=Veri!A{(r * 7 + n * 31) % 190 + 1}"
    wb["Liste 2"]["B14"] = 55
    assert cells(analyze(wb, tmp_path)) == set()


def test_formula_without_cells_is_an_input_on_similar_sheets(tmp_path):
    wb = daily_workbook()
    for name in MONTHS:
        wb[name]["H4"] = "=4125+79"
    wb["Mar"]["H4"] = 4300
    assert cells(analyze(wb, tmp_path)) == set()


def test_total_typed_when_its_parts_are_unknown_on_that_sheet(tmp_path):
    wb = daily_workbook()
    for name in MONTHS:
        ws = wb[name]
        ws["H4"], ws["H5"], ws["H8"] = 3, 4, "=SUM(H4:H5)"
    ws = wb["Apr"]
    ws["H4"], ws["H5"], ws["H8"] = None, None, 950
    assert cells(analyze(wb, tmp_path)) == set()


# --------------------------------------------------------------------------- karşılaştırılan sayısı yakalamayla örtüşmeli

def caught_when_typed(wb, tmp_path):
    """Her formülün yerine tek tek rakam yazıp uyarı çıkanları sayar."""
    caught = set()
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    keep, cell.value = cell.value, 987654
                    if (ws.title, cell.coordinate) in cells(analyze(wb, tmp_path)):
                        caught.add((ws.title, cell.coordinate))
                    cell.value = keep
    return caught


def carried_forward_workbook():
    """Her ay öncekinin kapanışını devralır (=Jan!E10); ilk ayda devir elle yazılır."""
    wb = daily_workbook()
    for n, name in enumerate(MONTHS):
        for i, c in enumerate("HIJK"):
            wb[name][f"{c}4"] = 300 + i if n == 0 else f"={MONTHS[n - 1]}!{'BCDE'[i]}10"
    return wb


def hand_filled_workbook():
    wb = daily_workbook()
    wb["Mar"]["F5"], wb["Mar"]["F6"] = 51, 52                # yanına bir rakam daha yazılsa blok olur
    wb["Apr"]["H20"] = "=B40*2"                              # girdisi boş, karşılığı yok
    for name in MONTHS:
        wb[name]["H8"] = "=SUM(H4:H5)"                       # toplanacak hücreler hep boş
    return wb


@pytest.mark.parametrize("build", [
    daily_workbook, carried_forward_workbook, hand_filled_workbook,
    lambda: daily_workbook(["v1", "v2"], products=12), lambda: daily_workbook(["v1", "v2"], products=4),
])
def test_compared_equals_what_would_be_caught(tmp_path, build):
    wb = build()
    x = analyze(wb, tmp_path)
    assert x["compared"] == len(caught_when_typed(wb, tmp_path))


def test_carried_forward_cells_are_not_counted_as_compared(tmp_path):
    base, x = analyze(daily_workbook(), tmp_path), analyze(carried_forward_workbook(), tmp_path)
    assert x["formulas"] == base["formulas"] + 16 and x["compared"] == base["compared"]


# --------------------------------------------------------------------------- tek benzer sayfa

@pytest.mark.parametrize("gap, labels", [(25, False), (25, True), (1, True)])
def test_free_calculation_below_a_shared_table_is_not_compared(tmp_path, gap, labels):
    """İki sayfanın tablosu aynı; altında her sayfanın kendi serbest hesabı var."""
    wb = daily_workbook(["v1", "v2"], products=14)
    a, b = wb["v1"], wb["v2"]
    top = 22 + gap
    for i in range(6):
        r = top + i
        if labels:
            a[f"A{r}"], b[f"A{r}"] = f"Freight {i}", f"Penalty {i}"
        a[f"B{r}"], a[f"C{r}"], a[f"D{r}"] = 30 + i, f"=B{r}*{i + 13}", 4
        b[f"B{r}"], b[f"C{r}"], b[f"D{r}"] = 8, 90 + 5 * i if i % 3 else 70, f"=C{r}+B{r}*{i + 21}" if i % 2 else 6
    assert cells(analyze(wb, tmp_path)) == set()


def test_one_extra_line_with_another_name_is_not_compared(tmp_path):
    """Ortak tablonun hemen altındaki tek satır iki sayfada başka şeyi anlatıyor."""
    wb = daily_workbook(["v1", "v2"], products=14)
    wb["v1"]["A22"], wb["v1"]["C22"] = "Freight", "=E18*0.07"
    wb["v2"]["A22"], wb["v2"]["C22"] = "Penalty", 640
    assert cells(analyze(wb, tmp_path)) == set()
    wb["v2"]["A22"] = "Freight"
    assert cells(analyze(wb, tmp_path)) == {("v2", "C22")}


@pytest.mark.parametrize("cell", ["E4", "E9", "F15", "B16", "F16", "C18", "C20"])
def test_typed_number_is_still_found_with_a_single_similar_sheet(tmp_path, cell):
    wb = daily_workbook(["v1", "v2"], products=12)
    wb["v2"][cell] = 1234
    assert cells(analyze(wb, tmp_path)) == {("v2", cell)}


# --------------------------------------------------------------------------- beklenen metni

def test_expected_text_does_not_claim_another_sheets_address(tmp_path):
    """Her sayfa Data'nın başka satırını okur: öbür sayfanın adresi bu sayfa için doğru değildir."""
    wb = daily_workbook()
    for n, name in enumerate(MONTHS):
        wb[name]["H4"] = f"=Data!A{30 + n}*B4"
    wb["Apr"]["H4"] = 77
    text = issue(analyze(wb, tmp_path), "Apr", "H4")["expected"]
    assert text.startswith("bu hücrede formül olması") and "Jan sayfasında: Data!A30*B4" in text
    assert "adres" in text and "kontrol edin" in text and "4 benzer sayfada" in text


def test_expected_text_is_definite_when_witnesses_read_the_same_cells(tmp_path):
    wb = daily_workbook()
    for name in MONTHS:
        wb[name]["H4"] = "=Data!A30*B4"
    wb["Apr"]["H4"], wb["Feb"]["C12"] = 77, 9
    x = analyze(wb, tmp_path)
    assert issue(x, "Apr", "H4")["expected"].startswith("Data!A30*B4 (")
    assert issue(x, "Feb", "C12")["expected"].startswith("E10/B10 (")


def test_text_with_a_single_witness_blames_neither_side(tmp_path):
    wb = daily_workbook(["v1", "v2"], products=12)
    wb["v2"]["C18"], wb["v2"]["E4"] = 7, "=B4+C4-D5"
    x = analyze(wb, tmp_path)
    number, formula = issue(x, "v2", "C18"), issue(x, "v2", "E4")
    assert number["found"] == "v1 ve v2 sayfaları bu hücrede farklı: burada 7, v1 sayfasında E16/B16"
    assert formula["found"] == "v1 ve v2 sayfaları bu hücrede farklı: burada B4+C4-D5, v1 sayfasında B4+C4-D4"
    assert number["expected"] == formula["expected"] == (
        "iki sayfada aynı hesap; hangisinin doğru olduğu dosyadan anlaşılmıyor, kontrol edin")


def test_overwritten_subtotal_does_not_blame_the_correct_sheet(tmp_path):
    """v1'de ara toplamın üstüne satır formülü kopyalanmış; v2'nin doğru ara toplamı suçlanmamalı."""
    wb = daily_workbook(["v1", "v2"], products=14)
    for ws in wb.worksheets:
        for r in range(4, 18):
            ws[f"H{r}"] = f"=B{r}*2"
        ws["H10"] = "=SUM(H4:H9)"
    wb["v1"]["H10"] = "=B10*2"
    assert ("v2", "H10") not in cells(analyze(wb, tmp_path))


# --------------------------------------------------------------------------- satır / sütun kayması

def ledger_workbook(count, moved=(), change=None, labels="text"):
    """Aralıklı sütunlu tablo: 24 kalem, ara toplam, 5 gider, ara toplam, düzeltme, toplam, vergi, net.

    moved sayfalarında change(satır listesi) satır ekler ya da siler; formüller kullanıcının düzelttiği gibi doğrudur.
    """
    wb = Workbook()
    wb.remove(wb.active)
    for m in range(count):
        rows = ([("in", f"Item {i}") for i in range(24)] + [("sub", "Subtotal A")]
                + [("in", f"Cost {i}") for i in range(5)]
                + [("sub", "Subtotal B"), ("adjust", "Adjustment"), ("total", "Total"), ("tax", "Tax"), ("net", "Net"),
                   ("tax", "Carry"), ("close", "Close")])
        if m in moved:
            change(rows)
        ws = wb.create_sheet(f"P{m + 1}")
        first, subtotals, adjust = 4, [], None
        for r, (kind, name) in enumerate(rows, 4):
            ws[f"A{r}"] = {"text": name, "number": r - 3, "none": None}[labels]
            for j, c in enumerate("FHJL"):
                ws[f"{c}{r}"] = {
                    "sub": f"=SUM({c}{first}:{c}{r - 1})", "net": f"={c}{r - 2}-{c}{r - 1}",
                    "close": f"={c}{r - 2}*0.9+{c}{r - 1}",
                    "total": "=" + "+".join(f"{c}{s}" for s in subtotals) + (f"+{c}{adjust}" if adjust else ""),
                }.get(kind, (r * 7 + m * 3 + j * 5) % 50 + 1)
            ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"] = f"=F{r}*2", f"=H{r}*3", f"=B{r}+C{r}"
            if kind == "sub":
                subtotals.append(r)
                first = r + 1
            if kind == "adjust":
                adjust = r
    return wb


def insert(at, count=1):
    return lambda rows: rows.__setitem__(slice(at, at), [("in", f"Extra {i}") for i in range(count)])


def delete(at, count=1):
    return lambda rows: rows.__delitem__(slice(at, at + count))


@pytest.mark.parametrize("labels", ["text", "number", "none"])
@pytest.mark.parametrize("count, moved", [(2, (1,)), (3, (1,)), (8, (5,)), (8, (0,))])
@pytest.mark.parametrize("change", [insert(0), insert(12, 2), insert(30), insert(31, 3), delete(12), delete(26, 2),
                                    delete(31), delete(31, 2)])
def test_extra_or_missing_row_on_one_sheet_is_not_an_error(tmp_path, count, moved, change, labels):
    assert cells(analyze(ledger_workbook(count, moved, change, labels), tmp_path)) == set()


def test_errors_are_still_found_while_one_sheet_is_shifted(tmp_path):
    wb = ledger_workbook(8, (5,), insert(26))
    wb["P2"]["H36"], wb["P3"]["J34"], wb["P6"]["D9"] = 777, 888, 999
    assert cells(analyze(wb, tmp_path)) == {("P2", "H36"), ("P3", "J34"), ("P6", "D9")}


def test_another_line_name_on_one_sheet_is_another_calculation(tmp_path):
    """Öbür sayfalarda 'Total' olan satır bu sayfada başka bir şey: rakamı girdidir."""
    wb = ledger_workbook(5)
    for c in "FL":
        wb["P3"][f"{c}36"] = 640
    wb["P3"]["A36"] = "Opening"
    assert cells(analyze(wb, tmp_path)) == set()
    wb["P3"]["A36"] = "Total"
    assert cells(analyze(wb, tmp_path)) == {("P3", "F36"), ("P3", "L36")}


def test_compared_is_honest_when_a_sheet_is_shifted(tmp_path):
    wb = ledger_workbook(3, (1,), insert(30))
    x = analyze(wb, tmp_path)
    assert x["issues"] == [] and x["compared"] == len(caught_when_typed(wb, tmp_path)) < x["formulas"]


@pytest.mark.parametrize("count", [2, 5])
def test_shifted_blocks_with_nothing_but_subtotals(tmp_path, count):
    """Aynı biçimde birkaç ara toplam: hangisinin nereye kaydığı belli değildir, yine de susulur."""
    wb = Workbook()
    wb.remove(wb.active)
    for m in range(count):
        ws, r = wb.create_sheet(f"P{m + 1}"), 4
        for block in range(6):
            first = r
            for i in range(5 if m == 1 and block == 4 else 4):
                for j, c in enumerate("FHJ"):
                    ws[f"{c}{r}"] = 10 + (3 * r + m + j) % 40
                ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"] = f"=F{r}*2", f"=H{r}*3", f"=B{r}+C{r}"
                r += 1
            for c in "FHJ":
                ws[f"{c}{r}"] = f"=SUM({c}{first}:{c}{r - 1})"
            r += 1
    assert cells(analyze(wb, tmp_path)) == set()


def test_blank_row_inserted_into_a_chain(tmp_path):
    """Excel boş satır eklenince zinciri üstteki dolu satıra bağlı bırakır; beklenen hücre burada boştur."""
    wb = daily_workbook()
    for n, name in enumerate(MONTHS):
        ws = wb[name]
        ws["H4"] = 100
        for r in range(5, 30):
            ws[f"H{r}"] = f"=H{r - 1}*(1+$B$4)"
    ws = wb["Mar"]
    ws["H15"], ws["H16"] = None, "=H14*(1+$B$4)"
    assert cells(analyze(wb, tmp_path)) == set()


def test_extra_link_does_not_hide_errors_beside_other_links(tmp_path):
    """=Data!A1 gibi her yerde geçen bir formülün fazladan bir tane olması kayma değildir."""
    wb = daily_workbook()
    for n, name in enumerate(MONTHS):
        for r in range(4, 21):
            wb[name][f"H{r}"] = f"=Data!A{r + n}"
        wb[name]["K12"] = "=E10*3-B10"
    wb["Mar"]["H22"], wb["Mar"]["H12"], wb["Mar"]["K12"] = "=Data!A90", 55, 66
    assert ("Mar", "K12") in cells(analyze(wb, tmp_path))
