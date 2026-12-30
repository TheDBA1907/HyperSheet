// Excel-like typing in the blank sheet (Workbench):
// - as the text gets longer the whole column widens with it (Yuri, 6 Dec), up to the
//   edge of the sheet; past the edge the box wraps and grows downwards. Formulas
//   (=...) don't widen the column: only their result matters;
// - after Enter, text that is longer than its column spills over the empty cells on its
//   right (Excel does the same); a filled neighbour cuts it.
// Loaded before hypersheet.js: the blank sheet's columns name this editor.

(function () {
    "use strict";

    let measureCanvas = null;

    function textWidth(text, font) {
        measureCanvas = measureCanvas || document.createElement("canvas");
        const ctx = measureCanvas.getContext("2d");
        ctx.font = font;
        return Math.max(...String(text).split("\n").map(line => ctx.measureText(line).width), 0);
    }

    class HsGrowEditor {
        init(params) {
            this.params = params;
            const ta = document.createElement("textarea");
            ta.className = "hs-grow-editor";
            ta.rows = 1;
            ta.spellcheck = false;
            ta.setAttribute("aria-label", "Cell");
            let start = params.value === null || params.value === undefined ? "" : String(params.value);
            const key = params.eventKey;
            if (key && key.length === 1) start = key;                     // typing over the cell
            else if (key === "Backspace" || key === "Delete") start = "";
            ta.value = start;
            this.openedByTab = Boolean(window.event && window.event.key === "Tab");   // AG Grid gives no eventKey for Tab
            this.cellWidth = params.column.getActualWidth();
            this.cellHeight = params.node.rowHeight || 20;
            const cellEl = params.eGridCell;
            this.font = cellEl ? getComputedStyle(cellEl).font : "12px sans-serif";
            ta.style.font = this.font;
            ta.style.width = `${this.cellWidth}px`;
            ta.style.height = `${this.cellHeight}px`;
            ta.addEventListener("input", () => this.resize());
            this.ta = ta;
        }

        getGui() {
            return this.ta;
        }

        isPopup() {
            return true;
        }

        getPopupPosition() {
            return "over";
        }

        afterGuiAttached() {
            const ta = this.ta;
            ta.focus();
            const end = ta.value.length;
            // Came with Tab: the old value is selected, so typing replaces it (Excel, and the Workbook)
            ta.setSelectionRange(this.openedByTab ? 0 : end, end);
            this.resize();
        }

        resize() {
            const ta = this.ta;
            const viewport = document.querySelector("#hypersheet-grid .ag-body-viewport")
                || document.querySelector("#hypersheet-grid");
            const left = ta.getBoundingClientRect().left;
            const right = viewport ? viewport.getBoundingClientRect().right : window.innerWidth;
            const maxWidth = Math.max(this.cellWidth, right - left - 6);
            const wanted = Math.max(this.cellWidth, Math.ceil(textWidth(ta.value, this.font)) + 14);
            // widen the whole column while typing (never narrower; formulas excluded)
            if (wanted > this.cellWidth && !ta.value.trim().startsWith("=") && this.params.api) {
                const w = Math.min(wanted, maxWidth);
                if (w > this.cellWidth) {
                    this.params.api.setColumnWidths([{ key: this.params.column.getColId(), newWidth: w }]);
                    this.cellWidth = w;
                }
            }
            if (wanted <= maxWidth && !ta.value.includes("\n")) {
                ta.style.whiteSpace = "pre";
                ta.style.width = `${wanted}px`;
                ta.style.height = `${this.cellHeight}px`;
            } else {
                ta.style.whiteSpace = "pre-wrap";
                ta.style.width = `${Math.min(wanted, maxWidth)}px`;
                ta.style.height = "auto";
                ta.style.height = `${Math.max(this.cellHeight, ta.scrollHeight)}px`;
            }
        }

        getValue() {
            return this.ta.value;
        }
    }

    window.HsGrowEditor = HsGrowEditor;

    // Text longer than its column spills over the empty cells on its right (not numbers).
    function isNumberLike(v) {
        return typeof v === "number" || /^[-+]?[\d.,%₺$€\s]+$/.test(String(v).trim());
    }

    window.hsSpillClass = function (params) {
        if (window.hsPivotMode || !params.data || !params.colDef || !params.colDef.field) return "";
        const v = params.data[params.colDef.field];
        if (v === undefined || v === null || String(v) === "") return "";
        const s = String(v);
        if (s.trim().startsWith("=") || isNumberLike(s)) return "";
        const next = `col_${Number(params.colDef.field.replace("col_", "")) + 1}`;
        const n = params.data[next];
        return n === undefined || n === null || String(n) === "" ? "hs-spill" : "";
    };
})();
