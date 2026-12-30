"""Köşedeki kareyi çekerek doldurma: seri nasıl devam eder, nereye yazılır (cell-fill.js)."""
import json
import re

import pytest

from test_paste_fill import BENCH, BOOK
from test_tab_and_formula_save import JS, function, run

FILL = (JS / "cell-fill.js").read_text(encoding="utf-8")
FILL = FILL[:FILL.index("(function () {")]
PARSE = re.search(r"^    function parseNumberText\(.*?\n    }\n", (JS / "sheet-formula.js").read_text(encoding="utf-8"), re.S | re.M).group(0)
FILL = PARSE + 'window.hsParseNumber = t => (String(t).trim() === "" ? null : parseNumberText(t));\n' \
    + function("hypersheet.js", "getExcelColumnName") + FILL
SERIES = "const window = {};\n" + FILL


@pytest.mark.parametrize("source, other, expected", [
    ([1], False, [1, 1, 1]),
    ([1], True, [2, 3, 4]),
    (["1", "2"], False, ["3", "4", "5"]),
    (["1", "2"], True, ["1", "2", "1"]),
    ([10, 7], False, [4, 1, -2]),
    ([0.1, 0.2], False, [0.3, 0.4, 0.5]),
    ([1, 2, 4], False, [5.33333333333, 6.83333333333, 8.33333333333]),
    (["0,5", "1"], False, ["1,5", "2", "2,5"]),
    (["1,00", "2,00"], False, ["3,00", "4,00", "5,00"]),
    (["900", "1.000"], False, ["1.100", "1.200", "1.300"]),
    (["999.998", "999.999"], False, ["1.000.000", "1.000.001", "1.000.002"]),
    (["1,234.5", "1,235.5"], False, ["1,236.5", "1,237.5", "1,238.5"]),
    (["%18", "%19"], False, ["%20", "%21", "%22"]),
    (["-1", "0"], False, ["1", "2", "3"]),
    (["30.12.2026"], False, ["31.12.2026", "01.01.2027", "02.01.2027"]),
    (["30.12.2026"], True, ["30.12.2026"] * 3),
    (["1.1.2026", "8.1.2026"], False, ["15.1.2026", "22.1.2026", "29.1.2026"]),
    (["01.11.2026", "01.12.2026"], False, ["01.01.2027", "01.02.2027", "01.03.2027"]),
    (["31.01.2026", "28.02.2026"], False, ["31.03.2026", "30.04.2026", "31.05.2026"]),
    (["2026-02-28"], False, ["2026-03-01", "2026-03-02", "2026-03-03"]),
    (["Ocak"], False, ["Şubat", "Mart", "Nisan"]),
    (["Kasım 2026"], False, ["Aralık 2026", "Ocak 2027", "Şubat 2027"]),
    (["Mar", "Apr"], False, ["May", "Jun", "Jul"]),
    (["PAZAR"], False, ["PAZARTESİ", "SALI", "ÇARŞAMBA"]),
    (["2026 Q3"], False, ["2026 Q4", "2027 Q1", "2027 Q2"]),
    (["Q4"], False, ["Q1", "Q2", "Q3"]),
    (["2026 H1"], False, ["2026 H2", "2027 H1", "2027 H2"]),
    (["2026 W52"], False, ["2026 W53", "2027 W01", "2027 W02"]),
    (["Ürün 1"], False, ["Ürün 2", "Ürün 3", "Ürün 4"]),
    (["Ürün 2", "Ürün 4"], False, ["Ürün 6", "Ürün 8", "Ürün 10"]),
    (["A-009"], False, ["A-010", "A-011", "A-012"]),
    (["007"], False, ["008", "009", "010"]),
    (["1. Hafta"], False, ["2. Hafta", "3. Hafta", "4. Hafta"]),
    (["1.500 TL"], False, ["1.500 TL"] * 3),
    (["14:00"], False, ["14:00"] * 3),
    (["Ankara", "Bursa"], False, ["Ankara", "Bursa", "Ankara"]),
    (["Ankara", "5"], False, ["Ankara", "5", "Ankara"]),
    ([None], False, [None] * 3),
])
def test_series(source, other, expected):
    assert run(SERIES + f"console.log(JSON.stringify(hsFillValues({json.dumps(source)}, 3, {json.dumps(other)})))") == expected


def test_formula_addresses_move():
    assert run(SERIES + """
console.log(JSON.stringify([hsShiftFormula('=B2*$C$1+TOPLA(A$1:$a3)&"B2"', 2, 1), hsShiftFormula("=YUVARLA(Z9;2)", 0, 1)]));""") == [
        '=C4*$C$1+TOPLA(B$1:$a5)&"B2"', "=YUVARLA(AA9;2)"]


def test_workbench_fill_is_one_step_and_selects_what_it_filled():
    assert run(BENCH + FILL + """
rows[0].a = "1"; rows[1].a = "2"; rows[0].b = "Ocak"; rows[1].b = "Şubat"; steps = 0;
select(0, "a", 1, "b"); hsFillCells(getSelectionBounds(), { down: true, count: 2 }, false);
const b = getSelectionBounds(); const down = [text(), steps, b.lastRow, b.lastColumn];
select(0, "a"); hsFillCells(getSelectionBounds(), { down: false, count: 2 }, true);
console.log(JSON.stringify([down, text()]));""") == [
        ["1Ocak. 2Şubat. 3Mart. 4Nisan.", 1, 3, 1], "123 2Şubat. 3Mart. 4Nisan."]


def book(body):
    code = BOOK.replace("const rows = [", "const rows = [{ _r: 9, c0: 1, c1: 1, c2: 0 }, { _r: 8, c0: 2, c1: 1, c2: 0 }, ")
    return run(code + FILL + "window.hsPivotMode = true; (async () => {" + body + "})();")


def test_workbook_totals_and_formulas_do_not_use_up_a_step():
    assert book("""
select(0, "c0", 1, "c0"); hsFillCells(getSelectionBounds(), { down: true, count: 3 }, false); const down = sent;
await 0; select(0, "c1"); hsFillCells(getSelectionBounds(), { down: false, count: 1 }, false);
await 0; console.log(JSON.stringify([down, undo, message.slice(0, 14)]));""") == [
        [["1c0", 3], ["2c0", 4]], [2], "Nothing filled"]
