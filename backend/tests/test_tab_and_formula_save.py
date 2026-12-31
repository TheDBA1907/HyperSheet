"""Tab kilidi ve formül kaydı sırasında kaybolan rakam.

Repo'da tarayıcı testi yok. Burada pivot.js / hypersheet.js'teki gerçek işlevler, AG Grid'in arama
döngüsünün küçük bir taklidiyle Node'da çalıştırılır; Node yoksa atlanır (yeni bağımlılık değil).
AG Grid'in kendisi ve zamanlama yalnız tarayıcı denemesinde görülür.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "app/static/js"
NODE = shutil.which("node")


def function(file, name):
    src = (JS / file).read_text(encoding="utf-8")
    return re.search(rf"^(?:async )?function\*? {name}\(.*?\n}}\n", src, re.S | re.M).group(0)


# Ekrandaki satır <-> tablonun satırı: hypersheet.js, cell-undo.js ve cell-fill.js bunu kullanır
SHEET_VIEW = (JS / "sheet-view.js").read_text(encoding="utf-8")


def run(code):
    if not NODE:
        pytest.skip("node yok")
    code = SHEET_VIEW + "\n" + code
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


GRID = """
// AG Grid findNextCellToFocusOn: düzenlerken yazılabilir hücre bulana kadar tabToNextCell'e sorar
const names = %s, editable = %s, rows = 3;
const columns = names.map(id => ({ getColId: () => id, isCellEditable: node => editable(id, node.row) }));
const find = (row, id, backwards, editing) => {
    const start = { rowIndex: row, column: columns[names.indexOf(id)], rowPinned: null };
    const api = { getAllDisplayedColumns: () => columns, getDisplayedRowAtIndex: r => ({ row: r }),
                  getFocusedCell: () => start };
    let at = start;
    for (let i = 0; i < 500; i++) {
        let n = at.rowIndex * names.length + columns.indexOf(at.column) + (backwards ? -1 : 1);
        const next = n < 0 || n >= rows * names.length ? null
            : { rowIndex: Math.floor(n / names.length), column: columns[n %% names.length], rowPinned: null };
        at = tabToNextCell({ backwards, editing, previousCellPosition: at, nextCellPosition: next, api });
        if (!editing || at.column.isCellEditable({ row: at.rowIndex })) return at.rowIndex + ":" + at.column.getColId();
    }
    return "KİLİT";
};
"""
WORKBOOK = GRID % ('["rowNumber", "r0", "r1", "c0", "c1", "c2"]',
                   '(id, row) => row > 0 && (id === "c0" || id === "c1")')   # row 0: group total, c2: formula
WORKBENCH = GRID % ('["rowNumber", "col_1", "col_2"]', '(id) => id !== "rowNumber"')


def moves(grid, calls):
    return run(function("hypersheet.js", "tabToNextCell") + grid + f"console.log(JSON.stringify([{calls}]));")


def test_tab_while_editing_never_freezes():
    assert moves(WORKBOOK, 'find(2, "c0", true, true), find(1, "c0", true, true), find(2, "c1", false, true)') == [
        "1:c1",   # first number column, Shift+Tab: last number of the row above
        "1:c0",   # nothing above that can be edited: stays
        "2:c1",   # last number of the table, Tab: stays
    ]


def test_tab_elsewhere_is_unchanged():
    assert moves(WORKBOOK, 'find(1, "c0", false, true), find(1, "c1", false, true), find(1, "c1", true, true), '
                           'find(1, "r0", true, false), find(2, "c2", false, false), find(1, "c2", false, false)') == [
        "1:c1", "2:c0", "1:c0", "1:r0", "2:c2", "2:r0"]
    assert moves(WORKBENCH, 'find(1, "col_1", true, true), find(2, "col_2", false, true), '
                            'find(1, "col_2", false, true), find(1, "col_1", true, false)') == [
        "1:col_1", "2:col_2", "2:col_1", "1:col_1"]


KEYS = GRID % ('["rowNumber", "r0", "c0", "c1", "c2"]', '(id, row) => row > 0 && (id === "c0" || id === "c1")') + """
let log = [], cell;
const window = { hsPivotMode: true }, event = shiftKey => ({ key: "Tab", shiftKey,
    preventDefault() {}, stopPropagation() {}, stopImmediatePropagation() {} });
const gridApi = { getEditingCells: () => [cell], getFocusedCell: () => cell, getAllDisplayedColumns: () => columns,
    getDisplayedRowCount: () => rows, getDisplayedRowAtIndex: r => ({ row: r }), stopEditing: c => log.push(c ? "cancel" : "save"),
    tabToNextCell: () => log.push("next"), tabToPreviousCell: () => log.push("previous") };
const press = (row, id, back) => { log = []; cell = { rowIndex: row, column: columns[names.indexOf(id)] };
    handleGridNavigationKey(event(back)); return log.join(" "); };
"""


def test_tab_on_the_last_number_saves_and_leaves_the_cell():
    """Uçta aynı hücre yeniden açılırsa sonraki rakam kaydedilenin yerine geçer."""
    code = "".join(function("hypersheet.js", n) for n in ("tabToNextCell", "hasEditableCellAfter", "typedAfterLastTab", "handleGridNavigationKey"))
    code = "let tabStoppedAt = null;" + code
    calls = 'press(2, "c1", false), press(1, "c0", true), press(2, "c0", false), press(1, "c1", false), press(2, "c0", true)'
    assert run(code + KEYS + f"console.log(JSON.stringify([{calls}]));") == ["save next", "save previous", "", "", ""]


def test_digit_after_tab_with_no_next_cell_does_not_replace_the_saved_number():
    """Formülsüz tabloda son hücre: 7, Tab, 8 -> 7 kalır. Başka tuş ya da tıklama izni geri verir."""
    code = "let tabStoppedAt = null;" + function("hypersheet.js", "typedAfterLastTab") + """
const at = { rowIndex: 2, column: "c1" }, other = { rowIndex: 1, column: "c1" };
let focus = at; const gridApi = { getFocusedCell: () => focus };
const key = (k, ctrlKey = false) => typedAfterLastTab({ key: k, ctrlKey });
const stop = () => { tabStoppedAt = at; };
"""
    calls = """key("8"), (stop(), key("8")), key("Tab"), key("5"), key("ArrowUp"), key("8"),
               (stop(), focus = other, key("8")), (focus = at, stop(), key("v", true)), key("8")"""
    assert run(code + f"console.log(JSON.stringify([{calls}]));") == [
        False, True, False, True, False, False, False, False, False]


def pivot_js(*names):
    return "".join(function("pivot.js", n) for n in names)


def after_formula(call, typing, columns=("M",)):
    """hsSaveFormula / hsDeleteFormula sonrası: çizim isteği ve mesaj."""
    code = """
let log = [];
const HS_API = "", hsRefresh = { needed: false, whileTyping: false };
const hsState = { file: "T", model: { formulas: { M: { V: "A - B" } } },
                  layout: { rows: ["R"], columns: %s, filters: { M: ["A"] } } };
const hsFetchJson = async url => url.endsWith("/model") ? { formulas: { M: { V: "A - B", W: "A" } } } : {};
const hsSanitizeLayout = l => l, hsDefaultLayout = () => null, hsScheduleLayoutSave = () => {}, hsRenderPanels = () => {};
const hsCloneLayout = l => JSON.parse(JSON.stringify(l)), hsShowMessage = text => log.push(text);
const hsCompareNote = () => "";
const hsRunPivot = async () => log.push("redraw"), hsIsTyping = () => %s;
const hsRefreshSoon = () => log.push(`refresh ${hsRefresh.needed} ${hsRefresh.whileTyping}`);
""" % (json.dumps(columns), json.dumps(typing))
    code += pivot_js("hsFormulaText", "hsReloadModel", "hsSaveFormula", "hsColumnsWaitText", "hsDeleteFormula")
    return run(code + call + ".then(() => console.log(JSON.stringify([...log, hsState.layout.filters])));")


def test_formula_change_never_draws_over_an_open_edit():
    wait = " · the table follows when you finish typing"
    assert after_formula('hsSaveFormula("M", "W", "A")', True)[:2] == ["refresh true true", "Formula saved: W = A" + wait]
    assert after_formula('hsSaveFormula("M", "W", "A")', False)[1] == "Formula saved: W = A"
    assert after_formula('hsSaveFormula("M", "V", "A - B")', True)[1] == "Formula saved: V = A - B"
    assert after_formula('hsDeleteFormula("M", "V")', True)[:2] == ["refresh true true", "Formula deleted: V" + wait]
    # measures on Columns: the new formula becomes a visible column
    assert after_formula('hsSaveFormula("M", "W", "A")', True)[2] == {"M": ["A", "W"]}


def test_new_formula_does_not_make_a_single_measure_table_read_only():
    """Ölçü yalnız Filters'ta seçiliyse formül ona eklenmez: tablo salt okunur olur, yazılan rakam kaybolurdu."""
    out = after_formula('hsSaveFormula("M", "W", "A")', False, columns=())
    assert out == ["refresh true true", "Formula saved: W = A · pick it in Filters to see it", {"M": ["A"]}]


def test_only_the_same_table_is_renewed_while_typing():
    code = """
const window = { hsSideTable() {} };
const table = (columns, key) => ({ row_headers: [["x"]], column_headers: columns, values: [columns.map(() => 1)], layoutKey: key });
const hsState = { lastResult: table([["A"]], "k") }, hsGroupedResult = r => r, hsIsTyping = () => true;
const gridApi = { forEachNode() {}, refreshCells() {} }, hsWidenClippedColumns = () => {}, hsUpdateFormulaBar = () => {};
"""
    calls = 'table([["A"]], "k"), table([["A"], ["W"]], "k"), table([["A"]], "k2")'
    assert run(code + pivot_js("hsUpdatePivotGrid")
               + f"console.log(JSON.stringify([{calls}].map(hsUpdatePivotGrid)));") == [True, False, False]


def test_deleted_formula_column_goes_but_emptied_row_stays():
    code = """
const hsState = { layout: { rows: ["R"], columns: ["M"] }, model: { dimensions: [{ name: "R", members: ["x", "y"] }, { name: "M", members: ["A"] }] } };
const before = { layoutKey: "k", row_headers: [["x"], ["y"]], column_headers: [["A"], ["V"]] };
const now = { layoutKey: "k", row_headers: [["y"]], column_headers: [["A"]], values: [[5]] };
"""
    out = run(code + pivot_js("hsKeepEmptied") + "console.log(JSON.stringify(hsKeepEmptied(now, before)));")
    assert (out["row_headers"], out["column_headers"], out["values"]) == ([["x"], ["y"]], [["A"]], [[None], [5]])
