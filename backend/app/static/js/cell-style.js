// Cell styles (Yuri, 6–7 Dec): Bold, Italic, Text color, Fill, Borders, Conditional
// ("highlight cells greater than ..."). Palette and rules: app/services/cellstyles.py.
//
// Workbench: per cell (like Excel), kept when visiting Market Data, shifted by
// Insert / Delete row and column, written into the Excel file of Make a Model
// (so the model's measures keep them).
// Workbook: the format follows the item (Improv): it is stored on the member —
// a value cell -> its measure; a row label -> that label's item — and every cell of
// that item shows it, however the pivot is turned. Saved in the workbook.
// Drawn with CSS classes through window.hsAlignClass (hypersheet.js asks it for every cell).
// Loaded after pivot.js (uses hsFormats, hsSelectedCells, hsAlignTarget, hsCellCoords ...).

(function () {
    "use strict";

    const COLORS = { red: "Red", orange: "Orange", green: "Green", blue: "Blue", purple: "Purple", gray: "Gray", white: "White" };
    const FILLS = { yellow: "Yellow", green: "Green", red: "Red", blue: "Blue", orange: "Orange", gray: "Gray", purple: "Purple", navy: "Dark blue" };
    const COND_NAMES = {
        red: "Light red fill, dark red text", green: "Green fill, dark green text",
        yellow: "Yellow fill, dark yellow text", redtext: "Red text",
    };
    const OP_NAMES = { gt: "greater than", lt: "less than", between: "between", eq: "equal to", neg: "negative" };

    // Workbench: "row:field" -> style / [rule]
    const blankStyle = {};
    const blankCond = {};
    window.hsBlankStyle = blankStyle;
    window.hsBlankCond = blankCond;

    const key = (r, f) => `${r}:${f}`;

    function fmt() {
        const f = hsFormats();
        f.styles = f.styles || {};
        f.cond = f.cond || {};
        return f;
    }

    function mergeStyle(into, s) {
        if (!s) return into;
        const bd = new Set([...(into.bd || ""), ...(s.bd || "")]);
        Object.assign(into, s);
        if (bd.size) into.bd = "trbl".split("").filter(c => bd.has(c)).join("");
        return into;
    }

    function rowLabel(rowIndex, field) {
        const node = gridApi.getDisplayedRowAtIndex(rowIndex);
        const res = hsState.lastResult;
        if (!node || !node.data || !res) return null;
        const i = Number(field.slice(1));
        const dim = hsState.layout.rows[i];
        const headers = res.row_headers[node.data._r];
        if (node.data._sub < 0 && headers && !hsMembers(dim).includes(headers[i])) return null;   // Grand Total: not an item
        return dim && headers ? { dim, member: headers[i] } : null;
    }

    function coordsOf(rowIndex, field) {
        const node = gridApi.getDisplayedRowAtIndex(rowIndex);
        if (!node || !node.data || !hsState.lastResult) return null;
        return hsCellCoords(node.data._r, field);
    }

    // style shown on a cell
    function styleOf(rowIndex, field) {
        if (!window.hsPivotMode) return blankStyle[key(rowIndex, field)] || null;
        const styles = fmt().styles;
        if (field.startsWith("r")) {
            const t = rowLabel(rowIndex, field);
            return t ? (styles[t.dim] || {})[t.member] || null : null;
        }
        if (!field.startsWith("c")) return null;
        const coords = coordsOf(rowIndex, field);
        if (!coords) return null;
        const measure = hsState.model && hsState.model.measure_dimension;
        const out = {};
        Object.keys(coords).sort((a, b) => (a === measure) - (b === measure))
            .forEach(d => mergeStyle(out, (styles[d] || {})[coords[d]]));
        return Object.keys(out).length ? out : null;
    }

    function rulesOf(rowIndex, field) {
        if (!window.hsPivotMode) return blankCond[key(rowIndex, field)] || null;
        if (!field.startsWith("c")) return null;
        const t = hsAlignTarget(rowIndex, field);
        if (!t || t.kind !== "member") return null;
        return (fmt().cond[t.dim] || {})[t.member] || null;
    }

    function matches(rule, n) {
        switch (rule.op) {
            case "gt": return n > rule.v;
            case "lt": return n < rule.v;
            case "eq": return Math.abs(n - rule.v) < 1e-9;
            case "between": return n >= Math.min(rule.v, rule.v2) && n <= Math.max(rule.v, rule.v2);
            case "neg": return n < 0;
            default: return false;
        }
    }

    function numberOf(params, rowIndex, field) {
        if (window.hsPivotMode) return typeof params.value === "number" ? params.value : null;
        return window.hsSheetNumber ? window.hsSheetNumber(rowIndex, field) : null;
    }

    function styleClasses(params) {
        if (!params.colDef || params.node == null || params.node.rowIndex == null) return "";
        const field = params.colDef.field || params.column.getColId();
        if (!field || field === "rowNumber") return "";
        const r = hsRowOfNode(params.node);
        const out = [];
        const s = styleOf(r, field);
        if (s) {
            if (s.b) out.push("hs-b");
            if (s.i) out.push("hs-i");
            if (s.c) out.push(`hs-c-${s.c}`);
            if (s.f) out.push(`hs-f-${s.f}`);
            if (s.bd) out.push(`hs-bd-${s.bd}`);
        }
        const rules = rulesOf(r, field);
        if (rules && rules.length) {
            const n = numberOf(params, r, field);
            if (n !== null && n !== undefined) {
                const hit = rules.find(rule => matches(rule, n));
                if (hit) out.push(`hs-cf-${hit.s}`);
            }
        }
        return out.join(" ");
    }

    const alignClass = window.hsAlignClass;
    window.hsAlignClass = params => [alignClass ? alignClass(params) : "", styleClasses(params)].join(" ").trim();

    // ------------------------------------------------------------------ applying

    function selection() {
        return hsSelectedCells().filter(c => c.field && c.field !== "rowNumber");
    }

    // Workbook: where a cell's style is written (the item)
    function writeTarget(c) {
        if (c.field.startsWith("r")) return rowLabel(c.rowIndex, c.field);
        const t = hsAlignTarget(c.rowIndex, c.field);
        return t && t.kind === "member" ? { dim: t.dim, member: t.member } : null;
    }

    async function saveFormats(f, what) {
        try {
            const saved = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/formats`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(f),
            });
            hsState.model.formats = saved;
            gridApi.refreshCells({ force: true });
            updateButtons();
            if (what) hsShowMessage(what, false);
        } catch (error) {
            hsShowMessage(`Format not saved: ${error.message}`, true);
        }
    }

    function clean(s) {
        Object.keys(s).forEach(k => { if (s[k] === undefined || s[k] === false || s[k] === "") delete s[k]; });
        return s;
    }

    // change(style, cell, bounds) edits the style object in place
    async function applyStyle(change, label) {
        const cells = selection();
        if (!cells.length) {
            hsShowMessage("Select cells first.", true);
            return;
        }
        const bounds = typeof getSelectionBounds === "function" ? getSelectionBounds() : null;
        if (!window.hsPivotMode) {
            cells.forEach(c => {
                const k = key(c.rowIndex, c.field);
                const s = clean(change({ ...(blankStyle[k] || {}) }, c, bounds));
                if (Object.keys(s).length) blankStyle[k] = s; else delete blankStyle[k];
            });
            gridApi.refreshCells({ force: true });
            updateButtons();
            return;
        }
        const f = JSON.parse(JSON.stringify(fmt()));
        const done = new Map();
        cells.forEach(c => {
            const t = writeTarget(c);
            if (!t || t.member === null || t.member === undefined || done.has(`${t.dim}\u0000${t.member}`)) return;
            done.set(`${t.dim}\u0000${t.member}`, t.member);
            f.styles[t.dim] = f.styles[t.dim] || {};
            const s = clean(change({ ...(f.styles[t.dim][t.member] || {}) }, null, null));
            if (Object.keys(s).length) f.styles[t.dim][t.member] = s; else delete f.styles[t.dim][t.member];
        });
        if (!done.size) {
            hsShowMessage("Select cells of the table first.", true);
            return;
        }
        await saveFormats(f, `${label}: ${[...done.values()].join(", ")} (follows the item wherever it appears)`);
    }

    function firstStyle() {
        const c = selection()[0];
        return c ? styleOf(c.rowIndex, c.field) || {} : {};
    }

    function toggle(prop, label) {
        const on = !firstStyle()[prop];
        return applyStyle(s => { s[prop] = on || undefined; return s; }, on ? label : `No ${label.toLowerCase()}`);
    }

    function borderSides(kind, c, b) {
        if (kind === "all") return "trbl";
        if (kind === "none") return "";
        if (!c || !b) {
            // Workbook: the item gets the side (outside -> all four)
            return { outside: "trbl", top: "t", bottom: "b", left: "l", right: "r" }[kind] || "";
        }
        const col = b.displayedColumns.findIndex(x => (x.getColDef().field || x.getColId()) === c.field);
        const top = c.line === b.firstRow, bottom = c.line === b.lastRow;
        const left = col === b.firstColumn, right = col === b.lastColumn;
        const want = {
            outside: (top ? "t" : "") + (right ? "r" : "") + (bottom ? "b" : "") + (left ? "l" : ""),
            top: top ? "t" : "", bottom: bottom ? "b" : "", left: left ? "l" : "", right: right ? "r" : "",
        };
        return want[kind] || "";
    }

    const BORDER_NAMES = {
        all: "All borders", outside: "Outside borders", top: "Top border", bottom: "Bottom border",
        left: "Left border", right: "Right border", none: "No border",
    };

    function setBorder(kind) {
        return applyStyle((s, c, b) => {
            if (kind === "none") {
                delete s.bd;
                return s;
            }
            const add = borderSides(kind, c, b);
            const sides = new Set([...(s.bd || ""), ...add]);
            s.bd = "trbl".split("").filter(x => sides.has(x)).join("");
            return s;
        }, BORDER_NAMES[kind]);
    }

    // ------------------------------------------------------------------ conditional

    async function addRule(rule) {
        const cells = selection();
        if (!cells.length) {
            hsShowMessage("Select the number cells first.", true);
            return false;
        }
        if (!window.hsPivotMode) {
            cells.forEach(c => {
                const k = key(c.rowIndex, c.field);
                if (rule) blankCond[k] = [...(blankCond[k] || []).filter(r => r.op !== rule.op), rule];
                else delete blankCond[k];
            });
            gridApi.refreshCells({ force: true });
            hsShowMessage(rule ? `Rule added: ${ruleText(rule)} (${cells.length} cell${cells.length > 1 ? "s" : ""})` : "Rules cleared", false);
            return true;
        }
        const f = JSON.parse(JSON.stringify(fmt()));
        const names = new Set();
        cells.forEach(c => {
            if (!c.field.startsWith("c")) return;
            const t = hsAlignTarget(c.rowIndex, c.field);
            if (!t || t.kind !== "member") return;
            f.cond[t.dim] = f.cond[t.dim] || {};
            if (rule) f.cond[t.dim][t.member] = [...(f.cond[t.dim][t.member] || []).filter(r => r.op !== rule.op), rule];
            else delete f.cond[t.dim][t.member];
            names.add(t.member);
        });
        if (!names.size) {
            hsShowMessage("Select number cells (not the labels) first.", true);
            return false;
        }
        await saveFormats(f, rule
            ? `Rule added: ${ruleText(rule)} on ${[...names].join(", ")} (follows the item wherever it appears)`
            : `Rules cleared: ${[...names].join(", ")}`);
        return true;
    }

    function shown(n) {
        return Number(n).toLocaleString("tr-TR", { maximumFractionDigits: 4 });
    }

    function ruleText(r) {
        if (r.op === "neg") return "negative numbers red";
        if (r.op === "between") return `between ${shown(r.v)} and ${shown(r.v2)}`;
        return `${OP_NAMES[r.op]} ${shown(r.v)}`;
    }

    // The rules on the selected cells, one line each: Workbook {name, dim, member, rule};
    // Workbench {rule, keys, of}: the same rule on many cells is one line
    function ruleLines() {
        const lines = new Map();
        const cells = selection();
        cells.forEach(c => {
            let owner = null;
            if (window.hsPivotMode) {
                const t = c.field.startsWith("c") ? hsAlignTarget(c.rowIndex, c.field) : null;
                if (!t || t.kind !== "member") return;
                owner = t;
            }
            const k = key(c.rowIndex, c.field);
            const rules = owner ? (fmt().cond[owner.dim] || {})[owner.member] : blankCond[k];
            (rules || []).forEach(rule => {
                const id = JSON.stringify([owner && owner.dim, owner && owner.member, rule]);
                if (!lines.has(id)) lines.set(id, { rule, keys: [], of: cells.length, ...(owner && { dim: owner.dim, member: owner.member }) });
                lines.get(id).keys.push(k);
            });
        });
        return [...lines.values()];
    }

    async function removeRule(line) {
        const same = r => JSON.stringify(r) === JSON.stringify(line.rule);
        if (line.member === undefined) {
            line.keys.forEach(k => {
                const left = (blankCond[k] || []).filter(r => !same(r));
                if (left.length) blankCond[k] = left; else delete blankCond[k];
            });
            gridApi.refreshCells({ force: true });
            hsShowMessage(`Rule deleted: ${ruleText(line.rule)}`, false);
            return;
        }
        const f = JSON.parse(JSON.stringify(fmt()));
        f.cond[line.dim][line.member] = f.cond[line.dim][line.member].filter(r => !same(r));
        await saveFormats(f, `Rule deleted: ${ruleText(line.rule)} on ${line.member}`);
    }

    function drawRules() {
        const box = document.querySelector("#condRules");
        const lines = ruleLines();
        const measures = new Set(lines.map(l => l.member));
        box.innerHTML = `<h3>${lines.length ? "Rules on these cells" : "No rules on these cells"}</h3>` + lines.map((l, i) => {
            const text = ruleText(l.rule);
            const where = l.member !== undefined ? `<b>${hsEscape(l.member)}</b> `
                : l.keys.length < l.of ? `<span class="cond-count">${l.keys.length} of ${l.of} cells</span>` : "";
            return `<div class="cond-rule"><span class="cond-sample cond-sample-${hsEscape(l.rule.s)}" title="${COND_NAMES[l.rule.s] || ""}">123</span>
                <span class="cond-text">${l.member !== undefined ? where : ""}${hsEscape(text)}${l.member === undefined ? " " + where : ""}</span>
                <button class="icon-button danger" type="button" data-rule="${i}" title="Delete this rule" aria-label="Delete rule: ${hsEscape(text)}">×</button></div>`;
        }).join("") + (lines.length > measures.size ? '<p class="hint">When a number fits more than one rule, the upper one gives the color.</p>' : "");
        box.querySelectorAll("[data-rule]").forEach(btn => btn.addEventListener("click", async () => {
            await removeRule(lines[Number(btn.dataset.rule)]);
            drawRules();
            (box.querySelector("[data-rule]") || document.querySelector("#condCancel")).focus();
        }));
    }

    // op null: only the list of rules, without the form for a new one
    function openRuleDialog(op) {
        const modal = document.querySelector("#condModal");
        if (!selection().length) {
            hsShowMessage("Select the number cells first.", true);
            return;
        }
        modal.querySelector("#condForm").hidden = !op;
        modal.querySelector("#condSave").hidden = !op;
        modal.querySelector("#condCancel").textContent = op ? "Cancel" : "Close";
        modal.querySelector("#condOp").value = op || "gt";
        modal.querySelector("#condV1").value = "";
        modal.querySelector("#condV2").value = "";
        modal.querySelector("#condError").textContent = "";
        modal.querySelector("#condTarget").textContent = window.hsPivotMode
            ? "A rule goes on the item (measure) of the selected cells and follows it everywhere."
            : "A rule goes on the selected cells.";
        syncDialog();
        drawRules();
        modal.hidden = false;
        modal.querySelector(op ? "#condV1" : "#condCancel").focus();
    }

    function syncDialog() {
        const between = document.querySelector("#condOp").value === "between";
        document.querySelector("#condV2").hidden = !between;
        document.querySelector("#condAnd").hidden = !between;
    }

    async function saveRuleDialog() {
        const modal = document.querySelector("#condModal");
        const op = modal.querySelector("#condOp").value;
        const first = selection()[0];
        const parse = id => window.hsPivotMode || !first ? window.hsParseNumber(modal.querySelector(id).value)
            : window.hsParseNumberLike(modal.querySelector(id).value, first.rowIndex, first.field);
        const v = parse("#condV1");
        const v2 = op === "between" ? parse("#condV2") : null;
        if (v === null || v === undefined || (op === "between" && (v2 === null || v2 === undefined))) {
            modal.querySelector("#condError").textContent = "Write a number (for example 1.000.000, 0,4 or %40).";
            return;
        }
        const rule = { op, v, s: modal.querySelector("#condStyle").value };
        if (op === "between") rule.v2 = v2;
        if (await addRule(rule)) modal.hidden = true;
    }

    function setupDialog() {
        const modal = document.querySelector("#condModal");
        if (!modal) return;
        modal.querySelector("#condOp").addEventListener("change", syncDialog);
        modal.querySelector("#condSave").addEventListener("click", saveRuleDialog);
        modal.querySelector("#condCancel").addEventListener("click", () => { modal.hidden = true; });
        modal.addEventListener("keydown", e => {
            if (e.key === "Escape") modal.hidden = true;
            if (e.key === "Enter" && !e.target.closest("button")) { e.preventDefault(); saveRuleDialog(); }
        });
    }

    // ------------------------------------------------------------------ clear formats

    async function clearFormats() {
        const cells = selection();
        if (!cells.length) return;
        if (!window.hsPivotMode) {
            cells.forEach(c => {
                const k = key(c.rowIndex, c.field);
                delete blankStyle[k];
                delete blankCond[k];
                delete hsBlankNumber[k];
                delete hsBlankAlign[k];
            });
            window.hsSheetRecalc();
            updateButtons();
            hsShowMessage(`Formats cleared: ${cells.length} cell${cells.length > 1 ? "s" : ""}`, false);
            return;
        }
        const f = JSON.parse(JSON.stringify(fmt()));
        const names = new Set();
        cells.forEach(c => {
            const t = writeTarget(c);
            if (!t) return;
            ["styles", "cond", "numbers", "members"].forEach(part => {
                if (f[part] && f[part][t.dim]) delete f[part][t.dim][t.member];
            });
            names.add(t.member);
        });
        if (names.size) await saveFormats(f, `Formats cleared: ${[...names].join(", ")}`);
    }

    // ------------------------------------------------------------------ menus, buttons, keys

    // hsRunAction (pivot.js) passes verbs it does not know here; true = handled
    window.hsStyleAction = function (verb, kind) {
        if (verb === "style") {
            if (kind === "bold") toggle("b", "Bold");
            else if (kind === "italic") toggle("i", "Italic");
            else if (kind === "clear") clearFormats();
            else return false;
            return true;
        }
        if (verb === "color") {
            applyStyle(s => { s.c = kind === "none" ? undefined : kind; return s; },
                kind === "none" ? "Automatic text color" : `Text ${COLORS[kind].toLowerCase()}`);
            return true;
        }
        if (verb === "fill") {
            applyStyle(s => { s.f = kind === "none" ? undefined : kind; return s; },
                kind === "none" ? "No fill" : `Fill ${FILLS[kind].toLowerCase()}`);
            return true;
        }
        if (verb === "border") {
            setBorder(kind);
            return true;
        }
        if (verb === "cond") {
            if (kind === "neg") addRule({ op: "neg", s: "redtext" });
            else if (kind === "clear") addRule(null);
            else if (kind === "list") openRuleDialog(null);
            else openRuleDialog(kind);
            return true;
        }
        return false;
    };

    function updateButtons() {
        const focused = gridApi && gridApi.getFocusedCell();
        const s = focused && focused.column
            ? styleOf(hsRowOf(focused.rowIndex), focused.column.getColDef().field || focused.column.getColId()) || {}
            : {};
        document.querySelectorAll("[data-style-toggle]").forEach(btn => {
            btn.setAttribute("aria-pressed", String(!!s[btn.dataset.styleToggle]));
        });
        // Number format menu: mark the format of the selected cell
        const code = focused && focused.column && typeof hsNumberFormatOf === "function"
            ? hsNumberFormatOf(hsRowOf(focused.rowIndex), focused.column.getColDef().field || focused.column.getColId()) || "general"
            : null;
        document.querySelectorAll('.source-dropdown [data-action^="numfmt-"]').forEach(btn => {
            btn.classList.toggle("current", btn.dataset.action === `numfmt-${code}`);
        });
    }

    function setup() {
        if (typeof gridApi === "undefined" || !gridApi) {
            setTimeout(setup, 200);
            return;
        }
        document.querySelectorAll("[data-style-toggle]").forEach(btn => {
            btn.addEventListener("mousedown", e => e.preventDefault());
            btn.addEventListener("click", () => toggle(btn.dataset.styleToggle, btn.dataset.styleToggle === "b" ? "Bold" : "Italic"));
        });
        gridApi.addEventListener("cellFocused", updateButtons);
        const grid = document.querySelector("#hypersheet-grid");
        grid.addEventListener("keydown", e => {
            const ctrl = e.ctrlKey || e.metaKey;
            if (!ctrl || e.shiftKey || e.altKey) return;
            if (typeof isTextEditorTarget === "function" && isTextEditorTarget(e.target)) return;
            const k = e.key.toLowerCase();
            if (k === "b" || k === "i") {
                e.preventDefault();
                e.stopPropagation();
                toggle(k, k === "b" ? "Bold" : "Italic");
            }
        }, true);
        setupDialog();
    }
    setup();

    // ------------------------------------------------------------------ Workbench helpers

    // Insert / Delete row or column on the Workbench: formats move with their cells
    window.hsShiftBlankFormats = function (kind, at, count, removing, cols) {
        [hsBlankNumber, hsBlankAlign, hsBlankMarks, blankStyle, blankCond].forEach(map => {
            const moved = {};
            Object.entries(map).forEach(([k, v]) => {
                const [r0, field] = k.split(":");
                let r = Number(r0);
                let f = field;
                if (kind === "row") {
                    if (removing && r >= at && r < at + count) return;
                    if (r >= at) r += removing ? -count : count;
                } else {
                    const i = cols.indexOf(field);
                    if (i < 0) { moved[k] = v; return; }
                    if (removing && i >= at && i < at + count) return;
                    let j = i;
                    if (i >= at) j = removing ? i - count : i + count;
                    if (j < 0 || j >= cols.length) return;
                    f = cols[j];
                }
                moved[`${r}:${f}`] = v;
            });
            Object.keys(map).forEach(k => delete map[k]);
            Object.assign(map, moved);
        });
    };

    // Rows moved to other places: to(row) = the new row, null = it is gone
    window.hsMoveBlankFormats = function (to) {
        [hsBlankNumber, hsBlankAlign, hsBlankMarks, blankStyle, blankCond].forEach(map => {
            const cells = Object.entries(map);
            cells.forEach(([k]) => delete map[k]);
            cells.forEach(([k, v]) => {
                const [r, field] = k.split(":"), row = to(Number(r));
                if (row !== null) map[key(row, field)] = v;
            });
        });
    };

    // Make a Model: {"row,col": style} / {"row,col": [rules]} for the Excel file
    window.hsBenchStyles = function (fields, rowCount, width) {
        const pick = map => {
            const out = {};
            Object.entries(map).forEach(([k, v]) => {
                const [r, field] = k.split(":");
                const c = fields.indexOf(field);
                if (Number(r) < rowCount && c >= 0 && c < width) out[`${r},${c}`] = v;
            });
            return out;
        };
        return { styles: pick(blankStyle), cond: pick(blankCond) };
    };

    window.hsUpdateStyleButtons = () => updateButtons();

    window.hsClearBlankStyles = function () {
        Object.keys(blankStyle).forEach(k => delete blankStyle[k]);
        Object.keys(blankCond).forEach(k => delete blankCond[k]);
    };
})();
