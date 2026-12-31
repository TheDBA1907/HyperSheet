"""Ctrl+Z / Ctrl+Y: hücrede yapılanı geri alma (cell-undo.js).

Gerçek cell-undo.js, küçük bir tablo taklidiyle Node'da çalışır; Node yoksa atlanır.
Tuşlar ve AG Grid'in kendisi yalnız tarayıcı denemesinde görülür.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "app/static/js"
NODE = shutil.which("node")

FAKE = """
const window = { hsPivotMode: false, hsView: "workbench" }, document = { activeElement: null };
let selectionStartCell = null, selectionEndCell = null, message = "";
const isTextEditorTarget = () => false, hsShowMessage = text => { message = text; }, HS_API = "";
const hsBench = { sheets: [{ name: "A" }, { name: "B" }], active: 0 };
const hsState = { file: null, lastResult: null }, hsRefresh = { writes: 0 }, hsLastWrite = new Map();
const hsWriteFinished = () => { hsRefresh.writes -= 1; };
let rows = Array.from({ length: 5 }, () => ({}));
const nodeAt = r => ({ rowIndex: r, data: rows[r], setDataValue: (field, newValue) =>
    hsUndoValueSetter({ colDef: { field }, data: rows[r], newValue, node: { rowIndex: r } }) });
const gridApi = { getDisplayedRowAtIndex: r => rows[r] && nodeAt(r), getEditingCells: () => [], ensureIndexVisible() {},
    ensureColumnVisible() {}, setFocusedCell() {}, refreshCells() {}, forEachNode: f => rows.forEach((_, r) => f(nodeAt(r))) };
const type = (r, field, value) => nodeAt(r).setDataValue(field, value);
const undo = () => window.hsUndoCells(false), redo = () => window.hsUndoCells(true);
let out = [];
const hsUpdateFormulaBar = () => {}; window.hsSheetRecalc = () => {};
const hsRunSteps = work => { while (!work.next().done); };   // test_busy_paste.py
"""


def run(body, fake=FAKE):
    if not NODE:
        pytest.skip("node yok")
    code = (JS / "sheet-view.js").read_text(encoding="utf-8") + fake + (JS / "cell-undo.js").read_text(encoding="utf-8") + \
        "(async () => {" + body + "})().then(() => console.log(JSON.stringify(out)));"
    done = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(done.stdout)


def test_typing_comes_back_and_goes_again():
    assert run("""
type(0, "col_1", "5"); type(0, "col_1", "7");
await undo(); out.push(rows[0].col_1); await undo(); out.push(rows[0].col_1);
await redo(); await redo(); out.push(rows[0].col_1); await undo();
type(1, "col_1", "x"); await redo(); out.push(rows[0].col_1, message);
""") == ["5", "", "7", "5", "Nothing to redo."]


def test_a_paste_is_one_step():
    assert run("""
type(0, "col_1", "old");
hsUndoGroup(() => [0, 1, 2].forEach(r => ["col_1", "col_2"].forEach(f => type(r, f, r + f))));
await undo(); out.push(rows.map(r => [r.col_1 ?? "", r.col_2 ?? ""].join("")).join("|"), message);
await redo(); out.push(rows[2].col_2);
""") == ["old||||", "Undone: 6 cells", "2col_2"]


def test_only_the_last_20_steps_are_kept():
    assert run("""
for (let i = 1; i <= 25; i++) type(0, "col_1", String(i));
for (let i = 0; i < 25; i++) await undo();
out.push(rows[0].col_1, message.startsWith("Nothing to undo"));
""") == ["5", True]


def test_each_sheet_has_its_own_steps_and_moved_cells_are_forgotten():
    assert run("""
type(0, "col_1", "A"); hsBench.active = 1;
await undo(); out.push(rows[0].col_1);
hsBench.active = 0; hsUndoForget(hsUndoTable());
await undo(); out.push(rows[0].col_1);
""") == ["A", "A"]


WORKBOOK = FAKE + """
window.hsPivotMode = true; hsState.file = "T"; let fail = false; const sent = [];
rows = [{ _r: 0, c0: 7 }, { _r: 1, c0: 8 }];
hsState.lastResult = { file: "T", column_headers: [["Gelir"]] };
const hsCellCoords = r => ({ Sehir: ["Ankara", "Bursa"][r], Olcu: "Gelir" }), hsKeepInResult = () => {};
const hsFetchJson = async (url, options) => { if (fail) throw new Error("offline");
    const cells = JSON.parse(options.body).cells; sent.push([url, ...cells.map(c => c.value)]); return { values: cells.map(c => c.value) }; };
const cell = (row, before, after) => ({ row, field: "c0", coords: hsCellCoords(row), before, after });
"""


def test_workbook_writes_the_old_numbers_back_in_one_request():
    assert run("""
hsUndoAdd("T", [cell(0, 5, 7), cell(1, null, 8)]);
await undo(); out.push(sent, rows.map(r => r.c0), hsRefresh.writes);
await redo(); out.push(rows.map(r => r.c0));
""", WORKBOOK) == [[["/files/T/cells", 5, None], ["/files/T/cells", 7, 8]], [5, None], 0, [7, 8]]


def test_workbook_step_stays_when_the_write_fails():
    assert run("""
hsUndoAdd("T", [cell(0, 5, 7)]); fail = true;
await undo(); out.push(message, rows[0].c0); fail = false;
await undo(); out.push(message, rows[0].c0);
""", WORKBOOK) == ["Not undone: offline", 7, "Undone: Ankara / Gelir", 5]


def test_a_number_that_was_never_saved_is_not_brought_back():
    assert run("""
const bad = hsUndoAdd("T", [cell(0, 5, "abc")]); hsUndoAdd("T", [cell(0, "abc", 7)]);
hsUndoRemove("T", bad); await undo(); out.push(rows[0].c0);
""", WORKBOOK) == [5]
