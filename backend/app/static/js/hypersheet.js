let gridApi = null;

let selectionStartCell = null;
let selectionEndCell = null;
let isSelectingCells = false;

const EMPTY_ROW_COUNT = 1000;
const DEFAULT_COLUMN_COUNT = 100;
let EMPTY_COLUMN_COUNT = DEFAULT_COLUMN_COUNT;   // a Workbench sheet with a wider table has more

document.addEventListener("DOMContentLoaded", function () {
    const gridElement = document.querySelector("#hypersheet-grid");

    if (!gridElement) {
        console.error("HyperSheet grid element could not be found.");
        return;
    }

    const gridOptions = {
        columnDefs: createGridColumns(createEmptyColumns()),
        rowData: createEmptyRows(EMPTY_ROW_COUNT),

        defaultColDef: {
            sortable: false,
            filter: false,
            resizable: true,
            editable: true,
            width: 64,
            minWidth: 20,
            maxWidth: 400,
            cellClass: getCellSelectionClass,
        },

        // Excel defaults: rows 20 px (15 pt), column headers 20 px, columns 64 px (8.43 chars)
        rowHeight: 20,
        headerHeight: 20,
        groupHeaderHeight: 20,

        rowSelection: "multiple",
        animateRows: false,
        enableCellTextSelection: true,
        suppressRowClickSelection: true,

        tabToNextCell: tabToNextCell,

        onCellMouseDown: handleCellMouseDown,
        onCellMouseOver: handleCellMouseOver,
        onCellClicked: handleCellClicked,

        onGridReady: function (params) {
            gridApi = params.api;
            focusFirstEditableCell();
        }
    };

    gridApi = agGrid.createGrid(gridElement, gridOptions);

gridElement.addEventListener(
    "keydown",
    handleGridNavigationKey,
    true
);

// Ctrl+C / Ctrl+X / Ctrl+V and the paste event are listened to on the whole page, not only
// on the grid: after a refresh (or a click on the toolbar) the keyboard focus is not in the
// grid, and Ctrl+V then did nothing. Typing boxes (cell editor, formula bar, dialogs) keep
// their own copy/paste (isTextEditorTarget).
document.addEventListener(
    "keydown",
    handleClipboardKeyDown,
    true
);

document.addEventListener(
    "paste",
    handleNativePaste,
    true
);

document.addEventListener(
    "mouseup",
    handleDocumentMouseUp,
    true   // before anything that stops the event, such as the ▸ / ▾ arrows
);
// Excel import is handled by pivot.js (HyperSheet files)
});

function navigateToNextCell(params) {
    const previousCell = params.previousCellPosition;
    const suggestedCell = params.nextCellPosition;

    if (!previousCell) {
        return suggestedCell;
    }

    if (params.key !== "Enter") {
        return suggestedCell;
    }

    const shiftPressed =
        params.event &&
        params.event.shiftKey === true;

    const direction = shiftPressed ? -1 : 1;
    const nextRowIndex = previousCell.rowIndex + direction;
    const rowCount = params.api.getDisplayedRowCount();

    if (nextRowIndex < 0 || nextRowIndex >= rowCount) {
        return previousCell;
    }

    return {
        rowIndex: nextRowIndex,
        rowPinned: previousCell.rowPinned,
        column: previousCell.column
    };
}

// While a cell is edited, AG Grid keeps asking from the cell given back here until it finds one
// that can be edited: giving back the same read-only cell every time froze the page.
function tabToNextCell(params) {
    const nextCell = params.nextCellPosition;

    if (!nextCell) {
        // the edge of the table: stay in the cell that was being edited
        return (params.editing && params.api.getFocusedCell()) ||
            params.previousCellPosition;
    }

    if (nextCell.column.getColId() === "rowNumber") {
        const displayedColumns = params.api.getAllDisplayedColumns();
        const firstDataColumn = displayedColumns.find(function (column) {
            return column.getColId() !== "rowNumber";
        });

        if (!firstDataColumn) {
            return params.previousCellPosition;
        }

        if (
            params.editing &&
            !firstDataColumn.isCellEditable(
                params.api.getDisplayedRowAtIndex(nextCell.rowIndex)
            )
        ) {
            return nextCell; // a row label: go on looking past the row number
        }

        return {
            rowIndex: nextCell.rowIndex,
            rowPinned: nextCell.rowPinned,
            column: firstDataColumn
                    };
    }

    return nextCell;
}

function focusFirstEditableCell() {
    if (!gridApi) {
        return;
    }

    const displayedColumns = gridApi.getAllDisplayedColumns();

    const firstEditableColumn = displayedColumns.find(function (column) {
        return column.getColId() !== "rowNumber";
    });

    if (!firstEditableColumn) {
        return;
    }

    setTimeout(function () {
        gridApi.setFocusedCell(
            0,
            firstEditableColumn.getColId()
        );
    }, 0);
}

function createRowNumberColumn() {
    return {
        headerName: "",
        colId: "rowNumber",

        valueGetter: function (params) {
            if (!params.node) {
                return "";
            }

            return params.node.rowIndex + 1;
        },

        width: 36,
        minWidth: 36,
        maxWidth: 36,

        pinned: "left",
        lockPosition: true,
        lockPinned: true,

        suppressMovable: true,
        suppressNavigable: true,

        sortable: false,
        filter: false,
        editable: false,
        resizable: false,

        cellClass: "row-number-cell",
        headerClass: "row-number-header",
        headerTooltip: "Select all (Ctrl+A)"
    };
}

function createGridColumns(dataColumns) {
    return [
        createRowNumberColumn(),
        ...dataColumns
    ];
}

function createEmptyColumns() {
    const columns = [];

    for (
        let columnIndex = 1;
        columnIndex <= EMPTY_COLUMN_COUNT;
        columnIndex++
    ) {
        columns.push({
            headerName: getExcelColumnName(columnIndex),
            field: `col_${columnIndex}`,
            colId: `col_${columnIndex}`,

            width: 64,
            minWidth: 20,
            maxWidth: 400,

            editable: true,
            sortable: false,
            filter: false,
            resizable: true,

            // =B3/B2 shows its result; the cell keeps the formula (sheet-formula.js)
            valueFormatter: params => (window.hsSheetFormat ? window.hsSheetFormat(params) : params.value),
            valueSetter: params => hsUndoValueSetter(params),   // remembers the change for Ctrl+Z (cell-undo.js)
            // the typing box grows with the text; long text spills over empty cells (cell-editor.js)
            cellEditor: window.HsGrowEditor || undefined,
            cellClass: params => [getCellSelectionClass(params), window.hsSpillClass ? window.hsSpillClass(params) : ""].join(" "),

            suppressMovable: false
        });
    }

    return columns;
}

function createEmptyRows(rowCount) {
    const rows = [];

    for (
        let rowIndex = 0;
        rowIndex < rowCount;
        rowIndex++
    ) {
        const row = {};

        for (
            let columnIndex = 1;
            columnIndex <= EMPTY_COLUMN_COUNT;
            columnIndex++
        ) {
            row[`col_${columnIndex}`] = "";
        }

        rows.push(row);
    }

    return rows;
}

function getExcelColumnName(index) {
    let name = "";
    let number = index;

    while (number > 0) {
        const remainder = (number - 1) % 26;

        name =
            String.fromCharCode(65 + remainder) +
            name;

        number = Math.floor(
            (number - 1) / 26
        );
    }

    return name;
}

function setPageTitle(title) {
    const titleElement =
        document.querySelector(".title");

    if (!titleElement) {
        return;
    }

    titleElement.innerText = title;
}

function escapeHtml(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}
// Is there a cell that can be edited after (backwards: before) this one, in Tab order?
function hasEditableCellAfter(cell, backwards) {
    if (!cell) {
        return true; // not known: leave Tab to the grid
    }

    const columns = gridApi.getAllDisplayedColumns();
    const step = backwards ? -1 : 1;
    let columnIndex = columns.indexOf(cell.column) + step;

    for (
        let row = cell.rowIndex;
        row >= 0 && row < gridApi.getDisplayedRowCount();
        row += step
    ) {
        const node = gridApi.getDisplayedRowAtIndex(row);
        for (; columnIndex >= 0 && columnIndex < columns.length; columnIndex += step) {
            if (columns[columnIndex].isCellEditable(node)) {
                return true;
            }
        }
        columnIndex = backwards ? columns.length - 1 : 0;
    }

    return false;
}

// The cell where Tab saved a number and had nowhere to go. The next digit was meant for a next
// cell: typed here it would replace the number that was just saved.
let tabStoppedAt = null;

function typedAfterLastTab(event) {
    if (!tabStoppedAt || event.key === "Tab" || event.key === "Shift") {
        return false;
    }
    const cell = gridApi.getFocusedCell();
    const typed = event.key.length === 1 && !event.ctrlKey && !event.metaKey;
    if (typed && cell && cell.rowIndex === tabStoppedAt.rowIndex && cell.column === tabStoppedAt.column) {
        return true;
    }
    tabStoppedAt = null; // any other key: the user goes on on purpose
    return false;
}

function handleGridNavigationKey(event) {
    if (!gridApi) {
        return;
    }

    if (typedAfterLastTab(event)) {
        event.preventDefault();
        event.stopPropagation();
        event.stopImmediatePropagation();
        hsShowMessage("There is no next cell: the number before Tab is saved, this key was not typed. Click the cell to change it.", true);
        return;
    }

    if (event.key === "Escape" && gridApi.getEditingCells().length > 0) {
        // AG Grid closes the editor a moment later; a key already waiting would still go into it
        const cell = gridApi.getFocusedCell();
        event.preventDefault();
        event.stopPropagation();
        event.stopImmediatePropagation();
        gridApi.stopEditing(true);
        if (cell) {
            gridApi.setFocusedCell(cell.rowIndex, cell.column.getColId());
        }
        return;
    }

    if (
        event.key === "Tab" &&
        window.hsPivotMode &&
        gridApi.getEditingCells().length > 0 &&
        !hasEditableCellAfter(gridApi.getFocusedCell(), event.shiftKey)
    ) {
        // The last (or first) number of the table: save it and move on as Tab does when nothing is
        // edited. Opening the same cell again would let the next digit replace the saved number.
        event.preventDefault();
        event.stopPropagation();
        event.stopImmediatePropagation();
        const cell = gridApi.getFocusedCell();
        gridApi.stopEditing();
        if (event.shiftKey) {
            gridApi.tabToPreviousCell();
        } else {
            gridApi.tabToNextCell();
        }
        const now = gridApi.getFocusedCell();
        if (now && now.rowIndex === cell.rowIndex && now.column === cell.column) {
            tabStoppedAt = cell;
        }
        return;
    }

    const supportedKeys = [
        "Enter",
        "Home",
        "End",
        "PageUp",
        "PageDown"
    ];

    if (!supportedKeys.includes(event.key)) {
        return;
    }

    const focusedCell = gridApi.getFocusedCell();

    if (!focusedCell) {
        return;
    }

    const displayedColumns = gridApi
        .getAllDisplayedColumns()
        .filter(function (column) {
            return column.getColId() !== "rowNumber";
        });

    if (displayedColumns.length === 0) {
        return;
    }

    const rowCount = gridApi.getDisplayedRowCount();

    if (rowCount === 0) {
        return;
    }

    const currentRowIndex = focusedCell.rowIndex;
    const currentColumnId = focusedCell.column.getColId();

    let targetRowIndex = currentRowIndex;
    let targetColumnId = currentColumnId;

    const controlPressed =
        event.ctrlKey === true ||
        event.metaKey === true;

    if (event.key === "Enter") {
        targetRowIndex =
            currentRowIndex +
            (event.shiftKey ? -1 : 1);
    }

    if (event.key === "Home") {
        targetColumnId =
            displayedColumns[0].getColId();

        if (controlPressed) {
            targetRowIndex = 0;
        }
    }

    if (event.key === "End") {
        targetColumnId =
            displayedColumns[
                displayedColumns.length - 1
            ].getColId();

        if (controlPressed) {
            targetRowIndex = rowCount - 1;
        }
    }

    if (event.key === "PageUp") {
        targetRowIndex =
            currentRowIndex - 20;
    }

    if (event.key === "PageDown") {
        targetRowIndex =
            currentRowIndex + 20;
    }

    targetRowIndex = Math.max(
        0,
        Math.min(
            targetRowIndex,
            rowCount - 1
        )
    );

    event.preventDefault();
    event.stopPropagation();
    event.stopImmediatePropagation();

    gridApi.stopEditing();

    // At once, not in a setTimeout: keys pressed while the browser was busy wait in line, and
    // the next one would still go to the old cell.
    gridApi.ensureIndexVisible(
        targetRowIndex,
        "middle"
    );

    gridApi.ensureColumnVisible(
        targetColumnId
    );

    gridApi.setFocusedCell(
        targetRowIndex,
        targetColumnId
    );
}
function handleCellMouseDown(params) {
    tabStoppedAt = null;

    if (!params.column || params.column.getColId() === "rowNumber") {
        return;
    }

    if (params.rowIndex == null) {
        return;
    }

    const mouseEvent = params.event;

    if (mouseEvent && mouseEvent.shiftKey && selectionStartCell) {
        selectionEndCell = {
            rowIndex: params.rowIndex,
            columnId: params.column.getColId()
        };
    } else {
        selectionStartCell = {
            rowIndex: params.rowIndex,
            columnId: params.column.getColId()
        };

        selectionEndCell = {
            rowIndex: params.rowIndex,
            columnId: params.column.getColId()
        };
    }

    isSelectingCells = true;

    refreshCellSelection();
}

function handleCellMouseOver(params) {
    if (!isSelectingCells) {
        return;
    }

    if (params.event && !(params.event.buttons & 1)) {
        // The button is up, but its mouseup never came (let go outside the window, for example)
        isSelectingCells = false;
        return;
    }

    if (!params.column || params.column.getColId() === "rowNumber") {
        return;
    }

    if (params.rowIndex == null) {
        return;
    }

    selectionEndCell = {
        rowIndex: params.rowIndex,
        columnId: params.column.getColId()
    };

    refreshCellSelection();
}

function handleCellClicked(params) {
    if (!params.column || params.column.getColId() === "rowNumber") {
        return;
    }

    if (params.rowIndex == null) {
        return;
    }

    if (params.event && params.event.shiftKey && selectionStartCell) {
        selectionEndCell = {
            rowIndex: params.rowIndex,
            columnId: params.column.getColId()
        };

        refreshCellSelection();
    }
}

function handleDocumentMouseUp() {
    isSelectingCells = false;
}

function refreshCellSelection() {
    if (!gridApi || !selectionStartCell || !selectionEndCell) {
        return;
    }

    gridApi.refreshCells({
        force: true
    });
}

function getSelectionBounds() {
    if (!gridApi || !selectionStartCell || !selectionEndCell) {
        return null;
    }

    const displayedColumns = gridApi
        .getAllDisplayedColumns()
        .filter(function (column) {
            return column.getColId() !== "rowNumber";
        });

    const startColumnIndex = displayedColumns.findIndex(
        function (column) {
            return column.getColId() === selectionStartCell.columnId;
        }
    );

    const endColumnIndex = displayedColumns.findIndex(
        function (column) {
            return column.getColId() === selectionEndCell.columnId;
        }
    );

    if (startColumnIndex === -1 || endColumnIndex === -1) {
        return null;
    }

    return {
        firstRow: Math.min(
            selectionStartCell.rowIndex,
            selectionEndCell.rowIndex
        ),

        lastRow: Math.max(
            selectionStartCell.rowIndex,
            selectionEndCell.rowIndex
        ),

        firstColumn: Math.min(
            startColumnIndex,
            endColumnIndex
        ),

        lastColumn: Math.max(
            startColumnIndex,
            endColumnIndex
        ),

        displayedColumns: displayedColumns
    };
}

function getCellSelectionClass(params) {
    if (
        !params.column ||
        params.column.getColId() === "rowNumber" ||
        params.node.rowIndex == null
    ) {
        return "";
    }

    // user-chosen alignment (pivot.js)
    const alignClass = window.hsAlignClass ? window.hsAlignClass(params) : "";

    const bounds = getSelectionBounds();

    if (!bounds) {
        return alignClass;
    }

    const columnIndex = bounds.displayedColumns.findIndex(
        function (column) {
            return column.getColId() === params.column.getColId();
        }
    );

    const rowIndex = params.node.rowIndex;

    const isSelected =
        rowIndex >= bounds.firstRow &&
        rowIndex <= bounds.lastRow &&
        columnIndex >= bounds.firstColumn &&
        columnIndex <= bounds.lastColumn;

    // the square to drag, and the cells it would fill (cell-fill.js)
    const fillClass = window.hsFillClass ? window.hsFillClass(params, bounds, rowIndex, columnIndex) : "";

    if (!isSelected) {
        return fillClass ? `${alignClass} ${fillClass}` : alignClass;
    }

    const classes = [
        "hypersheet-selected-cell"
    ];

    if (alignClass) {
        classes.push(alignClass);
    }

    if (fillClass) {
        classes.push(fillClass);
    }

    if (rowIndex === bounds.firstRow) {
        classes.push("hypersheet-selection-top");
    }

    if (rowIndex === bounds.lastRow) {
        classes.push("hypersheet-selection-bottom");
    }

    if (columnIndex === bounds.firstColumn) {
        classes.push("hypersheet-selection-left");
    }

    if (columnIndex === bounds.lastColumn) {
        classes.push("hypersheet-selection-right");
    }

    if (
        selectionStartCell &&
        rowIndex === selectionStartCell.rowIndex &&
        params.column.getColId() === selectionStartCell.columnId
    ) {
        classes.push("hypersheet-active-cell");
    }

    return classes.join(" ");
}

function handleClipboardKeyDown(event) {
    if (!gridApi) {
        return;
    }

    if (document.querySelector(".modal-backdrop:not([hidden]), dialog[open]")) {
        return; // a dialog is open: its own copy/paste
    }

    if (isTextEditorTarget(event.target)) {
        return;
    }

    const controlPressed =
        event.ctrlKey === true ||
        event.metaKey === true;

    const key = event.key.toLowerCase();

    if (controlPressed && key === "c") {
        event.preventDefault();
        copySelectedCells(false);
        return;
    }

    if (controlPressed && key === "x") {
        event.preventDefault();
        copySelectedCells(true);
        return;
    }

    // Ctrl+Z / Ctrl+Y (or Ctrl+Shift+Z). Not with Alt: AltGr is Ctrl+Alt.
    if (controlPressed && !event.altKey && (key === "z" || key === "y")) {
        event.preventDefault();
        window.hsUndoCells(key === "y" || event.shiftKey);
        return;
    }

    if (controlPressed && key === "v") {
        // Let the browser fire a native "paste" event (handleNativePaste).
        // navigator.clipboard.readText() only works on https/localhost,
        // the paste event works everywhere (e.g. http://192.168.x.x).
        // If the browser never sends it, say so instead of doing nothing.
        clearTimeout(window.hsPasteWait);
        window.hsPasteWait = setTimeout(() => {
            if (typeof hsShowMessage === "function") {
                hsShowMessage("Ctrl+V: the browser did not hand over the clipboard (no paste event). Please tell us your browser.", true);
            }
            console.warn("HyperSheet paste: keydown Ctrl+V but no paste event", document.activeElement);
        }, 800);
        return;
    }

    if (
        (event.key === "Delete" ||
        event.key === "Backspace") &&
        event.target.closest && event.target.closest("#hypersheet-grid")
    ) {
        event.preventDefault();
        clearSelectedCells();
    }
}

function isTextEditorTarget(target) {
    if (!target) {
        return false;
    }

    const tagName =
        target.tagName
            ? target.tagName.toLowerCase()
            : "";

    return (
        tagName === "input" ||
        tagName === "textarea" ||
        target.isContentEditable === true
    );
}

async function copySelectedCells(clearAfterCopy) {
    const clipboardText =
        buildSelectedCellsClipboardText();

    if (clipboardText === null) {
        return;
    }

    try {
        await navigator.clipboard.writeText(
            clipboardText
        );

        if (clearAfterCopy) {
            clearSelectedCells();
        }
    } catch (error) {
        console.error(
            "Clipboard copy failed:",
            error
        );

        fallbackCopyText(
            clipboardText
        );

        if (clearAfterCopy) {
            clearSelectedCells();
        }
    }
}

// The numbers behind the text copied last. As text 1.234 can be read as 1234 (Turkish thousands),
// so a number copied here is pasted as the number itself.
const copiedCells = { text: null, rows: [] };

function rememberCopied(text, rows) {
    copiedCells.text = text;
    copiedCells.rows = rows;
    return text;
}

// The number copied from this place of the text; undefined: the text comes from somewhere else, or was no number
function copiedNumber(text, row, column) {
    const value = copiedCells.text === text && copiedCells.rows[row] ? copiedCells.rows[row][column] : undefined;
    return typeof value === "number" ? value : undefined;
}

// One copied value and several selected cells: every selected cell gets it, as in Excel.
// null: paste as a block from one cell. (The arrow keys leave the old selection behind.)
function getPasteFillBounds(text) {
    const bounds = getSelectionBounds();
    const focused = gridApi.getFocusedCell();
    if (!bounds || !focused || /[\t\n]/.test(text.replace(/\n$/, "")) ||
        (bounds.firstRow === bounds.lastRow && bounds.firstColumn === bounds.lastColumn)) {
        return null;
    }
    const column = bounds.displayedColumns.findIndex(c => c.getColId() === focused.column.getColId());
    const inside = focused.rowIndex >= bounds.firstRow && focused.rowIndex <= bounds.lastRow &&
        column >= bounds.firstColumn && column <= bounds.lastColumn;
    return inside ? bounds : null;
}

function buildSelectedCellsClipboardText() {
    const bounds = getSelectionBounds();

    if (!bounds) {
        return buildFocusedCellClipboardText();
    }

    const clipboardRows = [];
    const copiedRows = [];

    for (
        let rowIndex = bounds.firstRow;
        rowIndex <= bounds.lastRow;
        rowIndex++
    ) {
        const rowNode =
            gridApi.getDisplayedRowAtIndex(
                rowIndex
            );

        if (!rowNode) {
            continue;
        }

        const clipboardColumns = [];
        const copiedColumns = [];

        for (
            let columnIndex = bounds.firstColumn;
            columnIndex <= bounds.lastColumn;
            columnIndex++
        ) {
            const column =
                bounds.displayedColumns[
                    columnIndex
                ];

            const value =
                gridApi.getCellValue({
                    rowNode: rowNode,
                    colKey: column
                });

            clipboardColumns.push(
                normalizeClipboardValue(value)
            );
            copiedColumns.push(value);
        }

        clipboardRows.push(
            clipboardColumns.join("\t")
        );
        copiedRows.push(copiedColumns);
    }

    return rememberCopied(clipboardRows.join("\n"), copiedRows);
}

function buildFocusedCellClipboardText() {
    const focusedCell =
        gridApi.getFocusedCell();

    if (
        !focusedCell ||
        focusedCell.column.getColId() ===
            "rowNumber"
    ) {
        return null;
    }

    const rowNode =
        gridApi.getDisplayedRowAtIndex(
            focusedCell.rowIndex
        );

    if (!rowNode) {
        return null;
    }

    const value =
        gridApi.getCellValue({
            rowNode: rowNode,
            colKey: focusedCell.column
        });

    return rememberCopied(normalizeClipboardValue(value), [[value]]);
}

function normalizeClipboardValue(value) {
    if (
        value === null ||
        value === undefined
    ) {
        return "";
    }

    return String(value)
        .replaceAll("\r\n", "\n")
        .replaceAll("\r", "\n");
}

function fallbackCopyText(text) {
    const textArea =
        document.createElement("textarea");

    textArea.value = text;
    textArea.style.position = "fixed";
    textArea.style.opacity = "0";
    textArea.style.pointerEvents = "none";

    document.body.appendChild(textArea);

    textArea.focus();
    textArea.select();

    document.execCommand("copy");

    document.body.removeChild(textArea);
}

function handleNativePaste(event) {
    clearTimeout(window.hsPasteWait);
    console.info("HyperSheet paste: event on", event.target && (event.target.id || event.target.className || event.target.tagName));
    if (isTextEditorTarget(event.target)) {
        return; // pasting inside a cell editor: let the browser do it
    }

    const text = event.clipboardData
        ? event.clipboardData.getData("text/plain")
        : "";

    if (document.querySelector(".modal-backdrop:not([hidden]), dialog[open]")) {
        return;
    }

    event.preventDefault();

    if (!text) {
        if (typeof hsShowMessage === "function") {
            hsShowMessage("Nothing to paste: the clipboard has no text.", true);
        }
        return;
    }

    if (window.hsPivotMode && window.hsPasteText) {
        window.hsPasteText(text);
        return;
    }

    pasteClipboardText(text);
}

async function pasteIntoSelectedCell() {
    let clipboardText;

    try {
        clipboardText =
            await navigator.clipboard.readText();
    } catch (error) {
        console.error(
            "Clipboard read failed:",
            error
        );

        alert(
            "Clipboard could not be read. Please allow clipboard access in the browser."
        );

        return;
    }

    if (!clipboardText) {
        return;
    }

    pasteClipboardText(
        clipboardText
    );
}

function pasteClipboardText(text) {
    if (window.hsPivotMode) {
        return; // multi-cell paste into the pivot view is not supported yet
    }

    const startCell =
        selectionStartCell ||
        getFocusedCellPosition();

    if (!startCell) {
        if (typeof hsShowMessage === "function") {
            hsShowMessage("Click the cell to paste into first, then press Ctrl+V.", true);
        }
        return;
    }

    const displayedColumns = gridApi
        .getAllDisplayedColumns()
        .filter(function (column) {
            return (
                column.getColId() !==
                "rowNumber"
            );
        });

    const startColumnIndex =
        displayedColumns.findIndex(
            function (column) {
                return (
                    column.getColId() ===
                    startCell.columnId
                );
            }
        );

    if (startColumnIndex === -1) {
        return;
    }

    const clipboardRows = text
        .replaceAll("\r\n", "\n")
        .replaceAll("\r", "\n")
        .split("\n");

    if (
        clipboardRows.length > 1 &&
        clipboardRows[
            clipboardRows.length - 1
        ] === ""
    ) {
        clipboardRows.pop();
    }

    const fill = getPasteFillBounds(clipboardRows.join("\n"));
    if (fill) {
        hsUndoGroup(() => {
            for (let row = fill.firstRow; row <= fill.lastRow; row++) {
                const rowNode = gridApi.getDisplayedRowAtIndex(row);
                for (let column = fill.firstColumn; rowNode && column <= fill.lastColumn; column++) {
                    rowNode.setDataValue(displayedColumns[column], clipboardRows[0]);
                }
            }
        });
        gridApi.refreshCells({ force: true });
        return;
    }

    // More rows than the sheet has: the sheet grows. More columns: refuse, never drop them silently.
    const pastedColumns = clipboardRows.reduce(
        (most, row) => Math.max(most, row.split("\t").length), 0);
    if (startColumnIndex + pastedColumns > displayedColumns.length) {
        if (typeof hsShowMessage === "function") {
            hsShowMessage(`Nothing pasted: the table has ${pastedColumns} columns, there is room for ${displayedColumns.length - startColumnIndex} from this cell.`, true);
        }
        return;
    }
    const missingRows = startCell.rowIndex + clipboardRows.length - gridApi.getDisplayedRowCount();
    if (missingRows > 0) {
        gridApi.applyTransaction({ add: createEmptyRows(missingRows) });
    }

    let lastRowIndex =
        startCell.rowIndex;

    let lastColumnIndex =
        startColumnIndex;

    hsUndoGroup(() => clipboardRows.forEach(
        function (clipboardRow, rowOffset) {
            const targetRowIndex =
                startCell.rowIndex +
                rowOffset;

            const rowNode =
                gridApi.getDisplayedRowAtIndex(
                    targetRowIndex
                );

            if (!rowNode) {
                return;
            }

            const clipboardColumns =
                clipboardRow.split("\t");

            clipboardColumns.forEach(
                function (
                    clipboardValue,
                    columnOffset
                ) {
                    const targetColumnIndex =
                        startColumnIndex +
                        columnOffset;

                    const targetColumn =
                        displayedColumns[
                            targetColumnIndex
                        ];

                    if (!targetColumn) {
                        return;
                    }

                    rowNode.setDataValue(
                        targetColumn,
                        clipboardValue
                    );

                    lastRowIndex =
                        Math.max(
                            lastRowIndex,
                            targetRowIndex
                        );

                    lastColumnIndex =
                        Math.max(
                            lastColumnIndex,
                            targetColumnIndex
                        );
                }
            );
        }
    ));

    selectionStartCell = {
        rowIndex: startCell.rowIndex,
        columnId:
            displayedColumns[
                startColumnIndex
            ].getColId()
    };

    selectionEndCell = {
        rowIndex: lastRowIndex,
        columnId:
            displayedColumns[
                lastColumnIndex
            ].getColId()
    };

    hsFitColumns(
        displayedColumns.slice(startColumnIndex, lastColumnIndex + 1).map(column => column.getColId()),
        startCell.rowIndex, lastRowIndex);

    gridApi.refreshCells({
        force: true
    });

    gridApi.setFocusedCell(
        startCell.rowIndex,
        startCell.columnId
    );
}

// Columns grow until the text and numbers in these rows can be read, up to their maxWidth. They
// never get narrower. All rows count, not only those on screen (AG Grid's autosize sees only these).
function hsFitColumns(fields, firstRow, lastRow) {
    const cell = document.querySelector('#hypersheet-grid .ag-cell[col-id^="col_"]');
    if (!cell || !fields.length) {
        return;
    }
    const pen = document.createElement("canvas").getContext("2d");
    const style = getComputedStyle(cell);
    pen.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    const columns = fields.map(field => ({ field, colDef: { field }, width: 0, seen: 0 }));

    for (let row = firstRow; row <= lastRow; row++) {
        const node = gridApi.getDisplayedRowAtIndex(row);
        if (!node) {
            break;
        }
        const filled = Object.values(node.data).filter(v => String(v ?? "") !== "").length;
        columns.forEach(column => {
            const value = node.data[column.field];
            // a title alone in its row spills over the empty cells next to it, as in Excel
            if (String(value ?? "") === "" || (filled === 1 && !/^[-+=\d]/.test(String(value)))) {
                return;
            }
            const shown = String(window.hsSheetFormat({ value, colDef: column.colDef, node }) ?? "");
            if (shown.length * 2 > column.seen) { // a text half as long cannot be the widest
                column.width = Math.max(column.width, pen.measureText(shown).width);
                column.seen = Math.max(column.seen, shown.length);
            }
        });
    }

    const wider = columns.map(({ field, width }) => {
        const column = gridApi.getColumn(field);
        const newWidth = Math.min(Math.ceil(width) + 12, column.getColDef().maxWidth || 400);
        return newWidth > column.getActualWidth() ? { key: field, newWidth } : null;
    }).filter(Boolean);
    if (wider.length) {
        gridApi.setColumnWidths(wider);
    }
}

function clearSelectedCells() {
    if (window.hsPivotMode) {
        if (window.hsClearFocused) {
            window.hsClearFocused();
        }
        return;
    }

    const bounds =
        getSelectionBounds();

    if (!bounds) {
        clearFocusedCell();
        return;
    }

    hsUndoGroup(() => {
        for (
            let rowIndex = bounds.firstRow;
            rowIndex <= bounds.lastRow;
            rowIndex++
        ) {
            const rowNode =
                gridApi.getDisplayedRowAtIndex(
                    rowIndex
                );

            if (!rowNode) {
                continue;
            }

            for (
                let columnIndex =
                    bounds.firstColumn;
                columnIndex <=
                    bounds.lastColumn;
                columnIndex++
            ) {
                const column =
                    bounds.displayedColumns[
                        columnIndex
                    ];

                rowNode.setDataValue(
                    column,
                    ""
                );
            }
        }
    });

    gridApi.refreshCells({
        force: true
    });
}

function clearFocusedCell() {
    if (window.hsPivotMode) {
        if (window.hsClearFocused) {
            window.hsClearFocused();
        }
        return;
    }

    const focusedCell =
        gridApi.getFocusedCell();

    if (
        !focusedCell ||
        focusedCell.column.getColId() ===
            "rowNumber"
    ) {
        return;
    }

    const rowNode =
        gridApi.getDisplayedRowAtIndex(
            focusedCell.rowIndex
        );

    if (!rowNode) {
        return;
    }

    rowNode.setDataValue(
        focusedCell.column,
        ""
    );

    gridApi.refreshCells({
        rowNodes: [rowNode],
        columns: [
            focusedCell.column
        ],
        force: true
    });
}

function getFocusedCellPosition() {
    const focusedCell =
        gridApi.getFocusedCell();

    if (
        !focusedCell ||
        focusedCell.column.getColId() ===
            "rowNumber"
    ) {
        return null;
    }

    return {
        rowIndex:
            focusedCell.rowIndex,

        columnId:
            focusedCell.column.getColId()
    };
}