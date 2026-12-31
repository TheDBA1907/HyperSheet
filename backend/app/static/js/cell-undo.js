// Ctrl+Z / Ctrl+Y for what is done in the cells: typing, deleting, pasting, filling.
// - every Workbench sheet and every workbook has its own steps (the last 20): Ctrl+Z never
//   changes a table that is not on screen;
// - one action is one step: a paste of 200 cells comes back at once;
// - inserting / deleting rows or columns is not a step. On the Workbench it moves the cells, so
//   the steps before it are forgotten rather than written into the wrong cells.
// The layout has its own button (hsUndoLayout). Loaded before pivot.js, which reports its writes here.

const HS_UNDO_STEPS = 20;
const hsUndoLists = new Map();   // workbook name, or Workbench sheet -> { undo: [step], redo: [step] }
const hsUndoState = { group: null, queue: Promise.resolve() };

function hsUndoTable() {
    if (window.hsPivotMode) return hsState.file;
    return window.hsView === "workbench" ? hsBench.sheets[hsBench.active] : "";
}

function hsUndoList(table) {
    if (!hsUndoLists.has(table)) hsUndoLists.set(table, { undo: [], redo: [] });
    return hsUndoLists.get(table);
}

// A step: { cells: [{ rowIndex, field, before, after }] } on the Workbench,
// (rowIndex: the row of the sheet, also when a filter hides others)
// { cells: [{ row, field, coords, before, after }] } in a workbook (coords say which cell it is).
function hsUndoAdd(table, cells) {
    const list = hsUndoList(table);
    const step = { cells };
    list.undo.push(step);
    if (list.undo.length > HS_UNDO_STEPS) list.undo.shift();
    list.redo = [];
    return step;
}

// The write failed (or changed nothing). A later step on the same cell may remember the value
// that was never saved: it gets the one before it.
function hsUndoRemove(table, step) {
    const list = hsUndoList(table);
    const same = (a, b) => JSON.stringify(a.coords) === JSON.stringify(b.coords);
    list.undo.slice(list.undo.indexOf(step) + 1).forEach(later => later.cells.forEach(cell => {
        const lost = step.cells.find(c => same(c, cell) && c.after === cell.before);
        if (lost) cell.before = lost.before;
    }));
    list.undo = list.undo.filter(s => s !== step);
    list.redo = list.redo.filter(s => s !== step);
}

function hsUndoForget(table) {
    hsUndoLists.delete(table);
}

function hsUndoRename(from, to) {
    if (hsUndoLists.has(from)) hsUndoLists.set(to, hsUndoLists.get(from));
    hsUndoLists.delete(from);
}

// Every Workbench change made in `work` is one step
function hsUndoGroup(work) {
    if (hsUndoState.group) return work();
    const cells = hsUndoState.group = [];
    try {
        return work();
    } finally {
        hsUndoState.group = null;
        if (cells.length) hsUndoAdd(hsUndoTable(), cells);
    }
}

// valueSetter of the Workbench columns: AG Grid calls it for every change, before anything else
// can happen (its cellValueChanged event comes later, maybe with another sheet on screen).
function hsUndoValueSetter(params) {
    const field = params.colDef.field;
    if (params.data._group) return false;   // a group line (sheet-view.js)
    const before = params.data[field] ?? "";
    const after = params.newValue ?? "";
    if (before === after) return false;
    params.data[field] = after;
    if (params.node && params.node.rowIndex !== null) {
        const cell = { rowIndex: hsRowOfNode(params.node), field, before, after };
        if (hsUndoState.group) hsUndoState.group.push(cell);
        else hsUndoAdd(hsUndoTable(), [cell]);
    }
    return true;
}

// Many Workbench cells in one go: [{ rowIndex, field, value }], one refresh at the end instead of
// one for every cell (setDataValue reports each). Steps for hsRunSteps; `from`..`to` is its part of
// the bar. The cells that really changed are added to `changed`, for Ctrl+Z.
function* hsWriteSheet(cells, changed, from = 0, to = 1) {
    for (let i = 0; i < cells.length; i++) {
        const { rowIndex, field, value } = cells[i];
        const data = hsSheetData(rowIndex);
        if (data) {
            const before = data[field] ?? "";
            const after = value ?? "";
            if (before !== after) {
                data[field] = after;
                changed.push({ rowIndex, field, before, after });
            }
        }
        if (i % 500 === 499) yield from + (to - from) * i / cells.length;
    }
    window.hsSheetRecalc();
    hsUpdateFormulaBar();
}

// Ctrl+Z (redo: Ctrl+Y). One at a time: a key pressed meanwhile waits for its turn.
window.hsUndoCells = function (redo) {
    hsUndoState.queue = hsUndoState.queue.then(() => hsUndoRun(redo)).catch(error => console.error("HyperSheet undo:", error));
    return hsUndoState.queue;
};

async function hsUndoRun(redo) {
    // AG Grid reports an edit a moment later, and a write on its way must arrive before this one
    const table = hsUndoTable();
    do {
        await new Promise(resolve => setTimeout(resolve, 0));
    } while (window.hsPivotMode && hsRefresh.writes > 0);
    if (table !== hsUndoTable()) return;   // another table is on screen by now
    const list = hsUndoList(table);
    const [from, to] = redo ? [list.redo, list.undo] : [list.undo, list.redo];
    const step = from.pop();
    if (!step) {
        hsShowMessage(redo ? "Nothing to redo." : "Nothing to undo in the cells. (Inserted or deleted rows and columns cannot be undone yet.)", false);
        return;
    }
    const word = redo ? "Redone" : "Undone";
    if (!window.hsPivotMode) {
        await hsUndoOnSheet(step, redo);
    } else {
        try {
            await hsUndoInWorkbook(table, step, redo);
        } catch (error) {
            from.push(step);
            hsShowMessage(`Not ${word.toLowerCase()}: ${error.message}`, true);
            return;
        }
    }
    to.push(step);
    const hidden = window.hsPivotMode ? 0 : step.cells.filter(cell => hsShownRow(cell.rowIndex) < 0).length;
    const one = step.cells.length === 1 && step.cells[0].coords;
    hsShowMessage(`${word}: ${one ? Object.values(one).join(" / ") : `${step.cells.length} cell${step.cells.length > 1 ? "s" : ""}`}${hidden ? ` · ${hidden} of them in hidden rows` : ""}`, false);
}

async function hsUndoOnSheet(step, redo) {
    // backwards when undoing: a cell changed twice in one step ends with its first value
    const cells = (redo ? step.cells : [...step.cells].reverse())
        .map(cell => ({ ...cell, value: redo ? cell.after : cell.before }));
    await hsRunSteps(hsWriteSheet(cells, []), cells.length, redo ? "Redoing…" : "Undoing…");
    const seen = step.cells.find(cell => hsShownRow(cell.rowIndex) >= 0);
    if (seen) hsUndoShow(hsShownRow(seen.rowIndex), seen.field);
}

async function hsUndoInWorkbook(file, step, redo) {
    const cells = step.cells.map(cell => ({ ...cell, value: redo ? cell.after : cell.before }));
    hsRefresh.writes += 1;
    try {
        const body = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(file)}/cells`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cells: cells.map(({ coords, value }) => ({ coords, value: value ?? null })) }),
        }, file);
        const first = hsShowWritten(file, cells, body.values);
        if (first) hsUndoShow(first.rowIndex, first.field);
    } finally {
        hsWriteFinished();
    }
}

// Put the server's answer into the cells that are still at their place (the refresh does the
// rest). Without this, a number typed right now would remember the value before the write.
function hsShowWritten(file, cells, values) {
    const table = hsState.lastResult;
    if (!table || table.file !== file) return null;
    const nodes = new Map();
    gridApi.forEachNode(node => nodes.set(node.data._r, node));
    const key = coords => JSON.stringify(Object.entries(coords).sort());
    let first = null;
    cells.forEach((cell, i) => {
        const node = nodes.get(cell.row);
        if (i >= values.length || !node || Number(cell.field.slice(1)) >= table.column_headers.length) return;
        const coords = hsCellCoords(cell.row, cell.field);
        if (key(coords) !== key(cell.coords) || hsLastWrite.has(JSON.stringify([file, coords]))) return;
        node.data[cell.field] = values[i];
        hsKeepInResult(node, cell.field, values[i]);
        if (!first && node.rowIndex !== null) first = { rowIndex: node.rowIndex, field: cell.field };
    });
    gridApi.refreshCells({ force: true });
    return first;
}

// Go to the first cell that changed, unless the user is already typing somewhere
function hsUndoShow(rowIndex, field) {
    if (gridApi.getEditingCells().length || isTextEditorTarget(document.activeElement)) return;
    gridApi.ensureIndexVisible(rowIndex);
    gridApi.ensureColumnVisible(field);
    gridApi.setFocusedCell(rowIndex, field);
    selectionStartCell = { rowIndex, columnId: field };
    selectionEndCell = { rowIndex, columnId: field };
    gridApi.refreshCells({ force: true });
}
