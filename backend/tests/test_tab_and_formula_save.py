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
    return re.search(rf"^(?:async )?function {name}\(.*?\n}}\n", src, re.S | re.M).group(0)


def run(code):
    if not NODE:
        pytest.skip("node yok")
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


def save_formula(name, filters="{}"):
    code = """
let log = [];
const HS_API = "", hsRefresh = { needed: false };
const hsState = { file: "T", model: { formulas: { M: { V: "A - B" } } },
                  layout: { rows: ["R"], columns: ["M"], filterDims: [], filters: %s } };
const hsFetchJson = async url => url.endsWith("/model") ? { formulas: { M: { V: "A - B", W: "A" } } } : {};
const hsSanitizeLayout = l => ({ filters: l.filters, filterDims: [], columns: l.columns, rows: l.rows });
const hsDefaultLayout = () => null, hsScheduleLayoutSave = () => {}, hsRenderPanels = () => {}, hsShowMessage = () => {};
const hsRunPivot = async () => log.push("redraw"), hsRefreshSoon = () => log.push("refresh " + hsRefresh.needed);
""" % filters
    code += "".join(function("pivot.js", n) for n in ("hsLayoutKey", "hsFormulaText", "hsReloadModel", "hsSaveFormula"))
    return run(code + f'hsSaveFormula("M", "{name}", "A").then(() => console.log(JSON.stringify(log)));')


def test_changed_formula_waits_for_an_open_edit():
    """Tablo baştan çizilirse yazılmakta olan rakam kaybolur; yenileme düzenleme bitene kadar bekler."""
    assert save_formula("V") == ["refresh true"]


def test_new_or_newly_shown_formula_still_draws_its_column():
    assert save_formula("W") == ["redraw"]
    assert save_formula("V", '{ M: ["A"] }') == ["redraw"]
