"""Workbench'te 1,000: formül, Format ve Highlight cells tabloya bakarak okur (number-marks.js, sheet-formula.js)."""
import json
import re

import pytest

from test_paste_fill import BENCH
from test_tab_and_formula_save import JS, run
from test_workbench_marks import ENGLISH, TURKISH

MARKS = (JS / "number-marks.js").read_text(encoding="utf-8")
SHEET = """
const window = {}, EMPTY_COLUMN_COUNT = 100; let rows = [];
const at = r => rows[r] && { rowIndex: r, data: rows[r] };
const gridApi = { addEventListener() {}, refreshCells() {}, getDisplayedRowAtIndex: at, forEachNode: f => rows.forEach((_, r) => f(at(r))) };
const sheet = table => { rows = table.map(row => Object.fromEntries(row.map((v, i) => ["col_" + (i + 1), v]))); window.hsSheetRecalc(); };
""" + MARKS + (JS / "sheet-formula.js").read_text(encoding="utf-8")


def evaluate(rows, *formulas, before=""):
    return run(SHEET + f"sheet({json.dumps(rows)}); {before}"
               f"console.log(JSON.stringify({json.dumps(formulas)}.map(f => window.hsSheetEvaluate(f))));")


@pytest.mark.parametrize("rows", [ENGLISH, TURKISH])
def test_formulas_read_the_sales_table_in_both_styles(rows):
    assert evaluate(rows, "=SUM(F2:F4)", "=H2-J2", "=G2*100") == pytest.approx([3270, 9500, 4])


def test_typed_turkish_decimals_and_lone_numbers_stay():
    assert evaluate([["Oran"], ["0,5"], ["1,000"], ["1.000"], ["0.125"]], "=A2", "=A3", "=A4", "=A5") == [0.5, 1, 1000, 0.125]
    # a 0,5 typed into an English column does not turn its thousands into ones
    assert evaluate([["Tutar"], ["1,234.50"], ["1,000"], ["0,5"]], "=SUM(A2:A4)") == [2235]
    assert evaluate([["Tutar", "Hesap Kodu"], ["1,000", "120.01"]], "=A2") == [1]


def test_format_highlight_and_the_rule_dialog_read_the_same():
    assert run(SHEET + """
sheet([["Tutar", "Oran"], ["1,000", "4.0%"]]); window.hsBlankNumberOf = () => "dec2";
const shown = window.hsSheetFormat({ value: "1,000", colDef: { field: "col_1" }, node: { rowIndex: 1 } });
console.log(JSON.stringify([shown, window.hsSheetNumber(1, "col_1"), window.hsParseNumberLike("1,000", 1, "col_1"),
    window.hsParseNumberLike("0,4", 1, "col_1")]));""") == ["1.000,00", 1000, 1000, 0.4]


def test_what_was_settled_counts_only_while_the_text_is_there():
    mark = 'hsBlankMarks["1:col_1"] = { text: "1,000", mark: "." };'
    assert evaluate([["Tutar"], ["1,000"], ["0,5"]], "=SUM(A2:A3)", before=mark) == [1000.5]
    assert evaluate([["Tutar"], ["2,000"]], "=A2", before=mark) == [2]


def excel(fmt, *cells):
    """What Excel writes on the clipboard for a column."""
    return ("<html><head><style><!--table {mso-displayed-decimal-separator:\"\\.\";}\ntd\n\t{padding:0px;\n\tmso-number-format:General;}\n"
            f".xl65\n\t{{mso-number-format:\"{fmt}\";}}\n--></style></head><body><table>"
            + "".join(f"<tr><td class=xl65>{c}</td></tr>" for c in cells) + "</table></body></html>")


@pytest.mark.parametrize("fmt, hidden", [
    (r"\#\,\#\#0", True), ("0", True), ("0%", True), (r"\#\,\#\#0\\ \0022₺\0022", True), (r"\[$€-2\]\\ \#\,\#\#0", True),
    (r"_-* \#\,\#\#0\\ _₺_-", True),
    ("Standard", False), ("Fixed", False), (r"\#\,\#\#0\.00", False), (r"0\.0%", False), ("Short Date", False), (r"dd\/mm\/yyyy", False),
    (r"\@", False),
])
def test_decimals_hidden_by_the_excel_format(fmt, hidden):
    assert run(MARKS + f"console.log(JSON.stringify([hsDecimalsHidden({json.dumps(excel(fmt, '274'))}), hsDecimalsHidden('')]));") == [hidden, False]


PASTE = BENCH + """
let asked = null, answer = "."; const hsAskMark = async x => { asked = x; return answer; };
const marks = () => Object.entries(hsBlankMarks).map(([k, v]) => k + v.mark).sort().join(" ");
"""


def test_a_paste_nobody_can_tell_is_asked_once_and_kept():
    assert run(PASTE + """(async () => {
const out = []; select(0, "a"); await pasteClipboardText("Tutar\\n1,000\\n0,5"); out.push([text(), asked, marks()]);
asked = null; answer = null; select(0, "c"); out.push([await pasteClipboardText("2,000"), text(), asked]);
asked = null; answer = "."; select(0, "c"); await pasteClipboardText("1,234.50\\n2,000"); out.push([asked, marks()]);
console.log(JSON.stringify(out)); })();""") == [
        ["Tutar.. 1,000.. 0,5.. ...", None, "1:a,"],          # its own column says decimals
        [False, "Tutar.. 1,000.. 0,5.. ...", {"text": "2,000", "mark": ",", "column": ""}],
        [None, "1:a, 1:c."]]


def test_what_is_copied_inside_is_not_asked():
    assert run(PASTE + """
rows[0].a = "1,000"; window.hsSheetMark = () => "."; select(0, "a"); const copied = buildSelectedCellsClipboardText();
window.hsSheetMark = () => null; select(2, "b"); pasteClipboardText(copied);
rows[1].a = "3,000"; select(1, "a"); const typed = buildSelectedCellsClipboardText(); select(3, "b"); pasteClipboardText(typed);
console.log(JSON.stringify([text(), asked, marks()]));""") == ["1,000.. 3,000.. .1,000. .3,000.", None, "2:b."]


def test_no_name_is_declared_twice_on_the_page():
    """Two files with the same top-level const: the second one does not load at all."""
    page = (JS.parents[1] / "templates/index.html").read_text(encoding="utf-8")
    names = [name for file in re.findall(r"asset\('js/([\w-]+\.js)'\)", page)
             for name in set(re.findall(r"^(?:const|let|(?:async )?function\*?) (\w+)", (JS / file).read_text(encoding="utf-8"), re.M))]
    assert len(names) > 200 and sorted(names) == sorted(set(names))
