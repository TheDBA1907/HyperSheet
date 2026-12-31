"""Workbench'te filtre ve gruplama (sheet-view.js): yalnız görünen değişir, gizli satıra dokunulmaz.

Gerçek sheet-view.js, sheet-formula.js, cell-undo.js ve ilgili işlevler küçük bir tablo taklidiyle Node'da
çalışır; Node yoksa atlanır. Düğmeler ve AG Grid'in kendisi yalnız tarayıcı denemesinde görülür.
"""
from test_paste_fill import SHARED
from test_tab_and_formula_save import JS, function, run


def source(name):
    return (JS / name).read_text(encoding="utf-8")


PAGE = """
const window = { hsPivotMode: false, hsView: "workbench" };
let message = "", selectionStartCell = null, selectionEndCell = null, focus = null, lines = [];
const hsShowMessage = text => { message = text; }, hsUpdateFormulaBar = () => {}, isTextEditorTarget = () => false;
const hsBench = { sheets: [{ name: "S" }], active: 0 }, hsState = {}, hsRefresh = { writes: 0 };
const EMPTY_COLUMN_COUNT = 6, HS_BUSY_CELLS = 1e9, hsRunSteps = work => { while (!work.next().done); };
const hsFitSteps = function* () {}, hsFitColumns = () => {}, hsFocusOrFirst = () => focus;
const document = { activeElement: null, querySelector: () => null, addEventListener() {} };
const setTimeout0 = setTimeout;
const ids = ["rowNumber", "col_1", "col_2", "col_3", "col_4", "col_5", "col_6"];
const column = id => ({ getColId: () => id, getColDef: () => ({ field: id === "rowNumber" ? undefined : id }), getActualWidth: () => 64 });
const columns = ids.map(column);
const nodeAt = r => lines[r] && ({ data: lines[r], rowIndex: r, setDataValue(c, newValue) {
    return hsUndoValueSetter({ colDef: { field: c.getColId ? c.getColId() : c }, data: lines[r], newValue, node: this }); } });
const gridApi = {
    getAllDisplayedColumns: () => columns, getColumn: column, getFocusedCell: () => focus, getDisplayedRowCount: () => lines.length,
    getDisplayedRowAtIndex: nodeAt, forEachNode: work => lines.forEach((_, r) => work(nodeAt(r))), getEditingCells: () => [],
    getCellValue: ({ rowNode, colKey }) => rowNode.data[colKey.getColId()],
    setGridOption: (_, rows) => { lines = [...rows]; },
    applyTransaction: ({ add, remove, addIndex }) => {
        if (add) lines.splice(addIndex ?? lines.length, 0, ...add); else lines = lines.filter(row => !remove.includes(row)); },
    setFocusedCell: (rowIndex, id) => { focus = { rowIndex, column: column(id) }; }, addEventListener() {},
    refreshCells() {}, refreshHeader() {}, stopEditing() {}, ensureIndexVisible() {}, ensureColumnVisible() {}, setColumnWidths() {} };
const select = (r1, c1, r2 = r1, c2 = c1) => { selectionStartCell = { rowIndex: r1, columnId: c1 };
    selectionEndCell = { rowIndex: r2, columnId: c2 }; gridApi.setFocusedCell(r1, c1); };
const getFocusedCellPosition = () => focus && { rowIndex: focus.rowIndex, columnId: focus.column.getColId() };
const hsBlankNumber = {}, hsBlankAlign = {}, blankStyle = {}, blankCond = {};
window.hsBlankNumberOf = (row, field) => hsBlankNumber[`${row}:${field}`] || null;
const key = (r, f) => `${r}:${f}`;
"""
CELL_STYLE = source("cell-style.js")
MOVES = CELL_STYLE[CELL_STYLE.index("    window.hsShiftBlankFormats ="):CELL_STYLE.index("    // Make a Model: {")]
FILL = source("cell-fill.js").split("// ---------------------------------------------------------------------- the mouse")[0]
CODE = (PAGE + SHARED.replace(function("cell-undo.js", "hsWriteSheet"), "") + source("sheet-formula.js").replace("    hook();\n", "")
        + source("cell-undo.js") + FILL + MOVES
        + "".join(function("hypersheet.js", name) for name in ("createEmptyRows", "getExcelColumnName", "clearSelectedCells"))
        + "".join(function("pivot.js", name) for name in ("hsDataColumns", "hsSelectedCells", "hsBlankInsert", "hsBlankDelete")) + """
let strips = 0; hsViewStrip = () => { strips += 1; };
const TABLE = [["Bölge", "Ay", "Ciro", "İki kat"], ["Ankara", "Ocak", "100", "=C2*2"], ["İzmir", "Ocak", "200", "=C3*2"],
    ["Ankara", "Şubat", "300", "=C4*2"], ["", "Şubat", "1.000", "=C5*2"], ["İzmir", "Mart", "50", "=C6*2"]];
lines = [...TABLE, [], []].map(row => Object.fromEntries(ids.slice(1).map((id, i) => [id, row[i] ?? ""])));
const sheet = lines;
const all = () => { const out = []; hsEachSheetRow(row => out.push([1, 2, 3].map(c => row["col_" + c]).join("|"))); return out.join(" "); };
const shown = (...cs) => lines.map((data, rowIndex) => cs.map(c => window.hsSheetFormat({ value: data["col_" + c], colDef: { field: "col_" + c }, node: { data, rowIndex } })).join("|"));
const numbers = () => lines.map(data => hsRowOfNode({ data }) + 1);
const only = (field, ...texts) => { hsSheetView.filters[field] = { keep: new Set(texts) }; hsViewApply(); };
const before = all(), out = [];
""")


def page(body):
    return run(CODE + "(async () => {" + body + "})().then(() => console.log(JSON.stringify(out)));")


def test_a_filter_hides_rows_and_keeps_their_numbers_and_formulas():
    assert page("""
only("col_1", "İzmir"); out.push(numbers(), shown(1, 4).slice(0, 3), all() === before);
delete hsSheetView.filters.col_1; hsViewApply();
out.push(lines.length === sheet.length && lines.every((row, i) => row === sheet[i]), hsViewLive());""") == [
        [1, 3, 6, 7, 8], ["Bölge|İki kat", "İzmir|400", "İzmir|100"], True, True, False]


def test_number_filter_and_two_filters_together():
    assert page("""
hsSheetView.filters.col_3 = { op: "gt", v: 100 }; hsViewApply(); out.push(numbers());
hsSheetView.filters.col_4 = { op: "between", v: 700, v2: 300 }; hsViewApply(); out.push(numbers());   // a formula's result
only("col_1", ""); out.push(numbers());""") == [[1, 3, 4, 5, 7, 8], [1, 3, 4, 7, 8], [1, 7, 8]]


def test_a_formula_reads_hidden_rows_too():
    assert page('only("col_1", "İzmir"); out.push(window.hsSheetEvaluate("=SUM(C2:C6)"));') == [1650]


def test_titles_above_the_table_stay_and_are_not_its_header():
    assert page("""
lines.unshift({ col_1: "Satış raporu", col_2: "" }, { col_1: "" });
only("col_1", "Ankara"); out.push(hsSheetView.head, numbers());""") == [2, [1, 2, 3, 4, 6, 9, 10]]


def test_groups_have_subtotals_open_and_close():
    assert page("""
hsGroupBy("col_1"); out.push(shown(1, 3, 4)); hsViewToggleGroup("Ankara"); out.push(numbers(), shown(1, 3)[1]);
hsViewToggleAll(false); out.push(numbers(), all() === before);
hsGroupBy(null); out.push(lines.every((row, i) => row === sheet[i]));""") == [
        ["Bölge|Ciro|İki kat", "▾ Ankara (2)|400|800", "Ankara|100|200", "Ankara|300|600", "▾ İzmir (2)|250|500", "İzmir|200|400",
         "İzmir|50|100", "▾ (Blanks) (1)|1.000|2.000", "|1.000|2.000", "||", "||"],
        [1, 0, 0, 3, 6, 0, 5, 7, 8], "▸ Ankara (2)|400", [1, 0, 0, 0, 7, 8], True, True]


def test_subtotals_count_the_filtered_rows_and_follow_a_change():
    assert page("""
only("col_2", "Ocak"); hsGroupBy("col_1"); out.push(shown(1, 3).slice(1, 3));
lines[2] && nodeAt(2).setDataValue("col_3", "150"); hsViewTotals(); out.push(shown(3)[1]);""") == [
        ["▾ Ankara (1)|100", "Ankara|100"], "150"]


def test_no_subtotal_for_years_codes_and_percentages_but_an_error_shows():
    assert page("""
["Yıl", "2026", "2026", "2026", "2026", "2026"].forEach((v, i) => { lines[i].col_5 = v; });
["Marj", "%10", "%20", "%30", "%40", "%50"].forEach((v, i) => { lines[i].col_6 = v; });
lines[1].col_4 = "=1/0"; hsGroupBy("col_1"); out.push(shown(5, 6)[1], shown(4)[1], shown(4)[4]);""") == ["|", "#DIV/0!", "500"]


def test_copy_takes_what_is_seen():
    assert page("""
only("col_1", "İzmir"); select(0, "col_1", 2, "col_3"); out.push(buildSelectedCellsClipboardText());
hsSheetView.filters = {}; hsGroupBy("col_1"); hsViewToggleAll(false); select(0, "col_1", 3, "col_3"); out.push(buildSelectedCellsClipboardText());""") == [
        "Bölge\tAy\tCiro\nİzmir\tOcak\t200\nİzmir\tMart\t50", "Bölge\tAy\tCiro\nAnkara\t\t400\nİzmir\t\t250\n(Blanks)\t\t1000"]


def test_paste_goes_into_the_rows_on_screen_and_comes_back():
    assert page("""
only("col_1", "İzmir"); select(1, "col_3"); pasteClipboardText("7\\n8"); out.push(all(), message);
await window.hsUndoCells(false); out.push(all() === before);
select(1, "col_3", 2, "col_3"); pasteClipboardText("9"); out.push(all());""") == [
        "Bölge|Ay|Ciro Ankara|Ocak|100 İzmir|Ocak|7 Ankara|Şubat|300 |Şubat|1.000 İzmir|Mart|8 || ||",
        "Pasted into the rows you see · 2 hidden rows were not changed", True,
        "Bölge|Ay|Ciro Ankara|Ocak|100 İzmir|Ocak|9 Ankara|Şubat|300 |Şubat|1.000 İzmir|Mart|9 || ||"]


def test_a_table_that_does_not_fit_is_refused_whole():
    assert page("""
only("col_1", "İzmir"); select(1, "col_3"); out.push(pasteClipboardText("1\\n2\\n3"), all() === before, message.slice(0, 63));
hsGroupBy("col_1"); select(1, "col_1"); out.push(pasteClipboardText("x"), all() === before);""") == [
        False, True, "Nothing pasted: the table has 3 rows and only 2 are shown from ", False, True]


def test_paste_under_the_table_makes_the_sheet_longer():
    assert page("""
only("col_1", "İzmir"); select(3, "col_1"); pasteClipboardText("a\\nb\\nc\\nd");
out.push(numbers(), all().endsWith("a|| b|| c|| d||")); hsClearFilters(); out.push(lines.length);""") == [
        [1, 3, 6, 7, 8, 9, 10], True, 10]


def test_delete_key_and_fill_leave_hidden_rows_and_group_lines():
    assert page("""
only("col_1", "İzmir"); select(1, "col_3", 2, "col_3"); clearSelectedCells(); out.push(all(), message);
await window.hsUndoCells(false); select(1, "col_4"); hsFillCells(getSelectionBounds(), { down: true, count: 1 }, false);
out.push(sheet[5].col_4, sheet[3].col_4, message);
hsSheetView.filters = {}; hsGroupBy("col_1"); select(2, "col_3"); hsFillCells(getSelectionBounds(), { down: true, count: 3 }, false);
out.push(sheet.slice(1, 6).map(row => row.col_3), lines[4].col_1);""") == [
        "Bölge|Ay|Ciro Ankara|Ocak|100 İzmir|Ocak| Ankara|Şubat|300 |Şubat|1.000 İzmir|Mart| || ||",
        "Cleared the rows you see · 2 hidden rows were not changed", "=C6*2", "=C4*2", "Filled 1 cell · 2 hidden rows were not changed",
        ["100", "100", "100", "1.000", "50"], "İzmir"]


def test_undo_reaches_a_hidden_row_and_says_so():
    assert page("""
nodeAt(1).setDataValue("col_3", "5"); only("col_1", "İzmir"); await window.hsUndoCells(false);
out.push(all() === before, message);""") == [True, "Undone: 1 cell · 1 of them in hidden rows"]


def test_formats_go_to_the_rows_on_screen_and_to_closed_groups():
    assert page("""
const rows = () => [...new Set(hsSelectedCells().map(c => c.rowIndex + 1))];
only("col_1", "İzmir"); select(0, "col_1", 4, "col_6"); out.push(rows());
hsSheetView.filters = {}; hsGroupBy("col_1"); hsViewToggleGroup("Ankara"); select(1, "col_1", 3, "col_1"); out.push(rows());""") == [
        [1, 3, 6, 7, 8], [2, 4, 3]]


def test_delete_and_insert_rows_while_filtered():
    assert page("""
hsBlankNumber["2:col_3"] = "int"; hsBlankNumber["4:col_3"] = "usd";
only("col_1", "Ankara"); select(1, "col_1", 2, "col_1"); hsBlankDelete("row", 2);
out.push(message, all(), { ...hsBlankNumber }); hsClearFilters(); out.push(lines.length);
only("col_1", "İzmir"); select(2, "col_1"); hsBlankInsert("row", 1); out.push(numbers(), { ...hsBlankNumber });
hsGroupBy("col_1"); hsBlankInsert("row", 1); out.push(message.slice(0, 13));""") == [
        "Deleted 2 rows · 1 hidden row was not deleted", "Bölge|Ay|Ciro İzmir|Ocak|200 |Şubat|1.000 İzmir|Mart|50 || ||",
        {"1:col_3": "int", "2:col_3": "usd"}, 6, [1, 2, 4, 5, 6, 7], {"1:col_3": "int", "2:col_3": "usd"}, "Not inserted:"]


def test_the_filter_moves_with_its_column():
    assert page("""
only("col_1", "İzmir"); select(0, "col_1"); hsBlankInsert("column", 1); out.push(Object.keys(hsSheetView.filters), numbers());
select(0, "col_2"); hsBlankDelete("column", 1); out.push(hsViewOn(), lines.length);""") == [["col_2"], [1, 3, 6, 7, 8], False, 8]


def test_a_sheet_keeps_its_filter_while_another_is_on_screen():
    assert page("""
only("col_1", "İzmir"); const spec = hsViewSpec(), copy = []; hsEachSheetRow(row => copy.push({ ...row }));
hsSheetView = hsEmptyView(); strips = 0; hsViewShow([{ col_1: "other" }]); out.push(numbers().length, hsViewLive(), strips);
hsSheetView = { ...hsEmptyView(), ...spec }; hsViewShow(copy); out.push(numbers());
window.hsPivotMode = true; out.push(hsRowOf(4));""") == [1, False, 1, [1, 3, 6, 7, 8], 4]


def test_values_are_listed_in_their_own_order():
    assert page("""
out.push(hsSortedTexts(["Mart", "", "Ocak", "Şubat"]), hsSortedTexts(["10", "9", "1.000"]), hsSortedTexts(["02.01.2026", "01.02.2026", "05.12.2025"]),
    hsSortedTexts(["Zonguldak", "Çorum", "İzmir", "Bolu"]));""") == [
        ["Ocak", "Şubat", "Mart", ""], ["9", "10", "1.000"], ["05.12.2025", "02.01.2026", "01.02.2026"], ["Bolu", "Çorum", "İzmir", "Zonguldak"]]
