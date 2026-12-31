// Point mode (Yuri, 9 Dec): build a formula by clicking cells, like Excel.
//
// Workbench: typing "=" (or "+", "(", ";" …) in a cell or in the formula bar, then clicking
// another cell puts its address in the formula (=A3+B4); dragging gives a range (B2:B13);
// the arrow keys do the same from the cell being edited; clicking another cell right away
// replaces the address just put in. Every address in the formula gets a coloured frame.
// Workbook: while writing a named formula in the formula bar (=Gelir - …), clicking a
// row label or a number puts the item's NAME in it (Gelir), not a cell address.
// Loaded after pivot.js.

(function () {
    "use strict";

    const COLORS = ["#2563eb", "#dc2626", "#7c3aed", "#059669", "#d97706", "#db2777"];
    const POINTABLE = /[=+\-*/^(,;<>&:]$/;
    const REF = /(^|[^A-Za-z0-9_$.])(\$?[A-Z]{1,3}\$?\d+)(?::(\$?[A-Z]{1,3}\$?\d+))?/g;

    const state = {
        el: null,          // the textarea / input being typed in
        last: null,        // {start, end}: what point mode put in last (replaced by the next click)
        drag: null,        // {anchor: {row, col}}
        cursor: null,      // {row, col} of the arrow keys
        blockClick: false,
    };
    let overlay = null;

    function editingElement() {
        const a = document.activeElement;
        if (!a) return null;
        if (a.classList && a.classList.contains("hs-grow-editor")) return a;
        if (a.id === "formulaInput" && !a.readOnly) return a;
        return null;
    }

    function isFormula(el) {
        return el && el.value.trimStart().startsWith("=");
    }

    // can a reference go where the caret is?
    function pointable(el) {
        if (!isFormula(el) || el.selectionStart !== el.selectionEnd) return false;
        const p = el.selectionStart;
        if (state.el === el && state.last && state.last.end === p) return true;   // replace the last one
        const before = el.value.slice(0, p).replace(/\s+$/, "");
        return POINTABLE.test(before);
    }

    function colLetter(col) {        // col: 1 -> A
        let s = "", n = col;
        while (n > 0) { const m = (n - 1) % 26; s = String.fromCharCode(65 + m) + s; n = Math.floor((n - 1) / 26); }
        return s;
    }

    function colNumber(letters) {
        let n = 0;
        for (const ch of letters.replace(/\$/g, "")) n = n * 26 + (ch.charCodeAt(0) - 64);
        return n;
    }

    function cellOf(target) {
        const cell = target && target.closest ? target.closest("#hypersheet-grid .ag-cell") : null;
        if (!cell) return null;
        const row = cell.closest(".ag-row");
        const colId = cell.getAttribute("col-id");
        if (!row || !colId) return null;
        return { row: Number(row.getAttribute("row-index")), colId, el: cell };
    }

    // what point mode writes for a cell (Workbench: address; Workbook: the item's name)
    function textFor(from, to) {
        if (!window.hsPivotMode) {
            const c1 = Number(from.colId.replace("col_", ""));
            if (!c1) return null;
            const row = hsRowOf(from.row), end = to ? hsRowOf(to.row) : row;   // rows of the sheet (sheet-view.js)
            if (row < 0) return null;     // a group line
            const a = `${colLetter(c1)}${row + 1}`;
            if (!to || (to.row === from.row && to.colId === from.colId)) return a;
            const c2 = Number(to.colId.replace("col_", ""));
            if (!c2) return a;
            // grouped: the rows between two lines on screen may be others in the sheet. No range then.
            if (end < 0 || (hsViewLive() && hsSheetView.group && end - row !== to.row - from.row)) return a;
            const r1 = Math.min(row, end) + 1, r2 = Math.max(row, end) + 1;
            const l1 = colLetter(Math.min(c1, c2)), l2 = colLetter(Math.max(c1, c2));
            return `${l1}${r1}:${l2}${r2}`;
        }
        // Workbook: a row label -> that item; a number -> its measure (the item it belongs to)
        if (from.colId.startsWith("r")) {
            const node = gridApi.getDisplayedRowAtIndex(from.row);
            const res = hsState.lastResult;
            if (!node || !node.data || !res) return null;
            if (node.data._sub < 0) return null;    // Grand Total is not an item
            const h = res.row_headers[node.data._r];
            const label = h ? h[Number(from.colId.slice(1))] : null;
            return label || null;
        }
        if (from.colId.startsWith("c") && typeof hsAlignTarget === "function") {
            const t = hsAlignTarget(from.row, from.colId);
            return t && t.kind === "member" ? t.member : null;
        }
        return null;
    }

    function put(el, text) {
        const v = el.value;
        let start = el.selectionStart, end = el.selectionEnd;
        if (state.el === el && state.last && state.last.end === start) start = state.last.start;
        el.value = v.slice(0, start) + text + v.slice(end);
        const caret = start + text.length;
        el.setSelectionRange(caret, caret);
        state.el = el;
        state.last = { start, end: caret };
        el.dispatchEvent(new Event("input", { bubbles: true }));   // the cell editor grows
        state.last = { start, end: caret };                         // (the input handler cleared it)
        drawFrames();
    }

    // ------------------------------------------------------------------ mouse

    function onMouseDown(event) {
        if (event.button !== 0) return;
        const el = editingElement();
        if (!el || !pointable(el)) return;
        const cell = cellOf(event.target);
        if (!cell) return;
        const text = textFor(cell);
        if (!text) return;
        event.preventDefault();               // keep typing in the formula
        event.stopPropagation();              // the grid must not end the editing
        state.blockClick = true;
        state.cursor = { row: cell.row, colId: cell.colId };
        put(el, text);
        if (!window.hsPivotMode) state.drag = { from: cell };
    }

    function onMouseMove(event) {
        if (!state.drag) return;
        const el = editingElement();
        if (!el) { state.drag = null; return; }
        const under = cellOf(document.elementFromPoint(event.clientX, event.clientY));
        if (!under) return;
        const text = textFor(state.drag.from, under);
        if (text) put(el, text);
    }

    function onMouseUp(event) {
        if (state.drag) {
            event.stopPropagation();
            state.drag = null;
        }
    }

    function onClick(event) {
        if (state.blockClick) {
            state.blockClick = false;
            if (cellOf(event.target)) {
                event.preventDefault();
                event.stopPropagation();
            }
        }
    }

    // ------------------------------------------------------------------ arrow keys (Workbench)

    function startCell(el) {
        if (el.classList.contains("hs-grow-editor")) {
            const e = gridApi.getEditingCells()[0];
            return e ? { row: e.rowIndex, colId: e.column.getColId() } : null;
        }
        const f = gridApi.getFocusedCell();
        return f ? { row: f.rowIndex, colId: f.column.getColId() } : null;
    }

    function onKeyDown(event) {
        const el = editingElement();
        if (!el || event.target !== el || window.hsPivotMode) return;
        const moves = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
        const m = moves[event.key];
        if (!m || event.altKey || event.ctrlKey || event.metaKey) return;
        if (!pointable(el)) return;
        const fresh = !(state.el === el && state.last && state.last.end === el.selectionStart);
        let cur = fresh ? startCell(el) : state.cursor;
        if (!cur) return;
        const col = Math.max(1, Number(cur.colId.replace("col_", "")) + m[1]);
        let row = Math.max(0, Math.min(gridApi.getDisplayedRowCount() - 1, cur.row + m[0]));
        while (m[0] && hsRowOf(row) < 0) row += m[0];     // past a group line (the header is above, empty rows below)
        const next = { row, colId: `col_${col}` };
        event.preventDefault();
        event.stopPropagation();
        if (event.shiftKey && !fresh && state.cursorAnchor) {
            put(el, textFor(state.cursorAnchor, next));
        } else {
            put(el, textFor(next));
            state.cursorAnchor = next;
        }
        state.cursor = next;
        gridApi.ensureIndexVisible(row);
        const column = gridApi.getColumn(next.colId);
        if (column) gridApi.ensureColumnVisible(column);
    }

    // ------------------------------------------------------------------ coloured frames

    function frameLayer() {
        if (!overlay) {
            overlay = document.createElement("div");
            overlay.className = "hs-ref-layer";
            document.body.appendChild(overlay);
        }
        return overlay;
    }

    function clearFrames() {
        if (overlay) overlay.innerHTML = "";
    }

    function drawFrames() {
        const el = editingElement();
        clearFrames();
        if (!el || window.hsPivotMode || !isFormula(el)) return;
        const layer = frameLayer();
        const grid = document.querySelector("#hypersheet-grid .ag-grid-viewport, #hypersheet-grid .ag-body-viewport");
        const clip = grid ? grid.getBoundingClientRect() : null;
        let i = 0;
        const seen = new Map();
        for (const m of el.value.matchAll(REF)) {
            const a = m[2], b = m[3] || m[2];
            const key = `${a}:${b}`;
            if (!seen.has(key)) seen.set(key, COLORS[i++ % COLORS.length]);
            const color = seen.get(key);
            const pa = a.replace(/\$/g, "").match(/([A-Z]+)(\d+)/), pb = b.replace(/\$/g, "").match(/([A-Z]+)(\d+)/);
            const c1 = Math.min(colNumber(pa[1]), colNumber(pb[1])), c2 = Math.max(colNumber(pa[1]), colNumber(pb[1]));
            const r1 = Math.min(+pa[2], +pb[2]) - 1, r2 = Math.max(+pa[2], +pb[2]) - 1;
            let box = null;
            document.querySelectorAll("#hypersheet-grid .ag-row[row-index]").forEach(rowEl => {
                const r = hsRowOf(Number(rowEl.getAttribute("row-index")));
                if (r < r1 || r > r2) return;
                rowEl.querySelectorAll(".ag-cell").forEach(cellEl => {
                    const c = Number((cellEl.getAttribute("col-id") || "").replace("col_", ""));
                    if (!c || c < c1 || c > c2) return;
                    const rc = cellEl.getBoundingClientRect();
                    box = box ? {
                        left: Math.min(box.left, rc.left), top: Math.min(box.top, rc.top),
                        right: Math.max(box.right, rc.right), bottom: Math.max(box.bottom, rc.bottom),
                    } : { left: rc.left, top: rc.top, right: rc.right, bottom: rc.bottom };
                });
            });
            if (!box) continue;
            if (clip) {
                box.left = Math.max(box.left, clip.left); box.top = Math.max(box.top, clip.top);
                box.right = Math.min(box.right, clip.right); box.bottom = Math.min(box.bottom, clip.bottom);
                if (box.right <= box.left || box.bottom <= box.top) continue;
            }
            const f = document.createElement("div");
            f.className = "hs-ref-frame";
            Object.assign(f.style, {
                left: `${box.left}px`, top: `${box.top}px`,
                width: `${box.right - box.left}px`, height: `${box.bottom - box.top}px`,
                borderColor: color, backgroundColor: `${color}14`,
            });
            layer.appendChild(f);
        }
    }

    // ------------------------------------------------------------------ wiring

    function onInput(event) {
        const el = editingElement();
        if (!el || event.target !== el) return;
        state.last = null;          // the user typed: the next click adds, it does not replace
        requestAnimationFrame(drawFrames);
    }

    function onFocusOut(event) {
        const t = event.target;
        if (t && (t.classList?.contains("hs-grow-editor") || t.id === "formulaInput")) {
            setTimeout(() => {
                if (!editingElement()) {
                    state.last = null;
                    state.el = null;
                    state.drag = null;
                    clearFrames();
                }
            }, 0);
        }
    }

    // pointer events: the grid moves the focus on pointerdown, so point mode must act there
    window.addEventListener("pointerdown", onMouseDown, true);
    window.addEventListener("pointermove", onMouseMove, true);
    window.addEventListener("pointerup", onMouseUp, true);
    window.addEventListener("mousedown", event => { if (state.blockClick && cellOf(event.target)) { event.preventDefault(); event.stopPropagation(); } }, true);
    window.addEventListener("click", onClick, true);
    window.addEventListener("keydown", onKeyDown, true);
    document.addEventListener("input", onInput, true);
    document.addEventListener("focusout", onFocusOut, true);
    document.addEventListener("focusin", () => requestAnimationFrame(drawFrames), true);
    document.addEventListener("scroll", () => requestAnimationFrame(drawFrames), true);
    window.addEventListener("resize", () => requestAnimationFrame(drawFrames));
    window.hsPointFrames = drawFrames;
})();
