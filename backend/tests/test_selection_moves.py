"""Seçim ok tuşlarıyla gider, sürüklerken tablo kayar, kapalı grubun ölçüleri de hizalanır."""
from test_mouse_selection import function, run

SELECTION = """
let selectionStartCell = { rowIndex: 0, columnId: "a" }, selectionEndCell = { rowIndex: 3, columnId: "b" }, isSelectingCells = true, movingByKey = false;
const refreshCellSelection = () => {}; const now = () => [selectionStartCell, selectionEndCell].map(c => c.rowIndex + c.columnId).join("-");
"""


def test_selection_follows_the_keys_only():
    assert run(SELECTION + function("hypersheet.js", "handleCellFocused") + """
const out = [], go = (key, rowIndex, id) => { movingByKey = key; handleCellFocused({ rowIndex, column: { getColId: () => id } }); out.push(now()); };
go(false, 2, "b"); go(true, 2, "rowNumber"); go(true, 5, "c"); console.log(JSON.stringify(out));""") == ["0a-3b", "0a-3b", "5c-5c"]


def test_drag_past_the_edge_scrolls_and_a_click_does_not():
    assert run(SELECTION + """
const box = r => ({ getBoundingClientRect: () => r });
const document = { querySelector: () => ({ querySelector: s => s.includes("rowNumber") ? box({ right: 36 }) : s === ".ag-header" ? box({ bottom: 20 }) : box({ top: 0, bottom: 200, left: 0, right: 300 }) }) };
const seen = [], gridApi = { getAllDisplayedColumns: () => ["rowNumber", "a", "b", "c"].map(id => ({ getColId: () => id })), getDisplayedRowCount: () => 100,
    ensureIndexVisible: r => seen.push(r), ensureColumnVisible() {} };
const hsDrag = { timer: null, from: null, moved: false, x: 0, y: 0 };
""" + "".join(function("hypersheet.js", n) for n in ("handleDocumentMouseUp", "hsDragMouse", "hsDragScroll")) + """
const out = [], move = (clientX, clientY, buttons = 1) => { hsDragMouse({ clientX, clientY, buttons }); hsDragScroll(); out.push(now()); };
move(100, 199); move(100, 200); move(100, 100); move(100, 205); move(100, 260); move(400, 100); move(100, 5); move(10, 100); move(100, 300, 0);
console.log(JSON.stringify([out, isSelectingCells]));""") == [
        ["0a-3b", "0a-3b", "0a-3b", "0a-4b", "0a-8b", "0a-8c", "0a-7c", "0a-7b", "0a-7b"], False]


def test_a_closed_group_brings_its_measures():
    assert run("""
const hsState = { model: { measure_dimension: "M" }, layout: { rows: ["S", "M"] },
    lastResult: { row_headers: [["Ankara"], ["Bursa"], ["Bursa", "Gelir"]], open: [false, true, false] },
    rawResult: { row_headers: [["Ankara", "Gelir"], ["Ankara", "Gider"], ["Bursa", "Gelir"]] } };
const gridApi = { getDisplayedRowAtIndex: r => ({ data: { _r: r, _sub: r < 2 ? 1 : 0 } }) };
""" + function("pivot.js", "hsHiddenMeasures") + "console.log(JSON.stringify([0, 1, 2].map(hsHiddenMeasures)));") == [["Gelir", "Gider"], [], []]
