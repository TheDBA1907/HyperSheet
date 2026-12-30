"""Bir hücre kopyalanıp birden çok hücre seçilince yapıştırma hepsini doldurur (hypersheet.js, pivot.js)."""
import re

from test_tab_and_formula_save import JS, function, run

GRID = """
const window = {}; let message = ""; const hsShowMessage = text => { message = text; };
let selectionStartCell = null, selectionEndCell = null, focus = null;
const column = id => ({ getColId: () => id, getColDef: () => ({ field: id }) });
const columns = ids.map(column);
const nodeAt = r => rows[r] && ({ data: rows[r], setDataValue: (c, v) => { rows[r][c.getColId()] = v; } });
const gridApi = { getAllDisplayedColumns: () => columns, getFocusedCell: () => focus, getDisplayedRowCount: () => rows.length,
    getDisplayedRowAtIndex: nodeAt, refreshCells() {}, applyTransaction() {},
    getCellValue: ({ rowNode, colKey }) => rowNode.data[colKey.getColId()],
    setFocusedCell: (rowIndex, id) => { focus = { rowIndex, column: column(id) }; } };
const select = (r1, c1, r2 = r1, c2 = c1) => { selectionStartCell = { rowIndex: r1, columnId: c1 };
    selectionEndCell = { rowIndex: r2, columnId: c2 }; gridApi.setFocusedCell(r1, c1); };
const getFocusedCellPosition = () => focus && { rowIndex: focus.rowIndex, columnId: focus.column.getColId() };
window.hsSheetMark = () => null;
const hsFitSteps = function* () {};   // test_paste_column_width.py
const hsUndoTable = () => "S", hsUpdateFormulaBar = () => {}; window.hsSheetRecalc = () => {};
const hsRunSteps = work => { while (!work.next().done); };   // test_busy_paste.py
let steps = 0; const hsUndoGroup = work => { steps += 1; work(); };   // cell-fill.js
"""
SHARED = (JS / "hypersheet.js").read_text(encoding="utf-8")
SHARED = (JS / "number-marks.js").read_text(encoding="utf-8") + re.search(r"^const copiedCells = .*?;\n", SHARED, re.M).group(0) + "".join(function("hypersheet.js", name) for name in (
    "rememberCopied", "copiedNumber", "getSelectionBounds", "getPasteFillBounds", "buildSelectedCellsClipboardText",
    "buildFocusedCellClipboardText", "normalizeClipboardValue", "pasteClipboardText", "getPasteStart", "hsPasteSettled", "hsPasteSteps")) + function("cell-undo.js", "hsWriteSheet")

BENCH = 'const hsUndoAdd = () => { steps += 1; }; const ids = ["rowNumber", "a", "b", "c"]; const rows = Array.from({ length: 4 }, () => ({}));' + GRID + SHARED + """
const text = () => rows.map(r => ["a", "b", "c"].map(c => r[c] ?? ".").join("")).join(" ");
"""

BOOK = 'const ids = ["rowNumber", "r0", "c0", "c1", "c2"];' + """
const rows = [{ _r: 0, _sub: 1, c0: 9, c1: 9, c2: 0 }, { _r: 1, c0: 1.234, c1: 2, c2: 0 }, { _r: 2, c0: 3, c1: 4, c2: 0 }];
""" + GRID + SHARED + """
const HS_API = "", hsState = { writable: true, file: "T" }, hsRefresh = { writes: 0 }; let sent = [], undo = [];
const hsCellCoords = (r, field) => ({ r, field }), hsCoordsFormula = c => c.field === "c2";
const hsUndoAdd = (file, cells) => { undo.push(cells.length); }, hsUndoRemove = () => {}, hsShowWritten = () => {}, hsWriteFinished = () => {};
const hsFetchJson = async (url, o) => { sent = JSON.parse(o.body).cells.map(c => [c.coords.r + c.coords.field, c.value]); return { values: [] }; };
""" + re.search(r"^window\.hsPasteText = .*?\n};\n", (JS / "pivot.js").read_text(encoding="utf-8"), re.S | re.M).group(0) + function("pivot.js", "hsWriteBlock")


def book(body):
    return run(BOOK + "(async () => {" + body + "})();")


def test_workbench_one_value_fills_the_selection_in_one_step():
    assert run(BENCH + """
select(2, "b", 0, "a"); pasteClipboardText("5\\r\\n");   // Excel ends the text with a new line; dragged upwards
console.log(JSON.stringify([text(), steps, getSelectionBounds().lastRow]));""") == ["55. 55. 55. ...", 1, 2]


def test_workbench_other_pastes_stay_as_they_were():
    assert run(BENCH + """
const out = []; const go = (t) => { pasteClipboardText(t); out.push(text()); };
select(0, "a"); go("1");                                  // one cell selected
select(1, "a", 3, "c"); go("2\\t3");                      // a block is pasted once
select(0, "a", 1, "a"); gridApi.setFocusedCell(3, "c"); go("7");   // the arrow keys left the selection
console.log(JSON.stringify(out));""") == ["1.. ... ... ...", "1.. 23. ... ...", "1.. 23. ... ..7"]


def test_workbook_fills_numbers_only_and_as_one_step():
    assert book("""
select(1, "c0"); const copied = buildSelectedCellsClipboardText();
select(0, "r0", 2, "c2"); await window.hsPasteText(copied);
console.log(JSON.stringify([sent, undo, message]));""") == [
        [["1c0", 1.234], ["1c1", 1.234], ["2c0", 1.234], ["2c1", 1.234]], [4],   # 1.234, not the text "1.234" (= 1234)
        "Pasted 4 cells · 2 formula cells were left unchanged · 3 total cells were left unchanged"]


def test_workbook_only_totals_selected_says_so():
    assert book("""
select(0, "c0", 0, "c1"); await window.hsPasteText("5");
console.log(JSON.stringify([sent, message.slice(0, 23)]));""") == [[], "Those cells are totals;"]


def test_workbook_block_and_foreign_text():
    assert book("""
const out = []; select(1, "c0", 1, "c1"); const block = buildSelectedCellsClipboardText();
select(2, "c0"); await window.hsPasteText(block); out.push(sent);
await window.hsPasteText("1.234"); out.push(sent);        // copied elsewhere: the server reads the text, as before
console.log(JSON.stringify(out));""") == [[["2c0", 1.234], ["2c1", 2]], [["2c0", "1.234"]]]
