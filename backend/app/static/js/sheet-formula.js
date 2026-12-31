// Formulas in the blank sheet (Workbench), like Excel: the cell keeps what you typed
// (=B3/B2), the grid shows the result. Only for the blank sheet; the Workbook (pivot)
// has its own formulas on measures.
//
// Supported: numbers, cell references (B3, $B$3), ranges (B2:B4) in functions,
// + - * / ^, %, parentheses, unary minus, & (join text), comparisons = <> < > <= >=,
// SUM / TOPLA, AVERAGE / ORTALAMA, MIN, MAX, COUNT / BAĞ_DEĞ_SAY, ROUND / YUVARLA, ABS / MUTLAK,
// IF / EĞER, AND / VE, OR / YADA, NOT / DEĞİL, IFERROR / EĞERHATA, TRUE / DOĞRU, FALSE / YANLIŞ.
// Arguments are separated with ; (Turkish Excel) or , ; a comma between digits is a decimal comma (0,5).
// Numbers typed in cells may be Turkish (86.092.168 / 0,5) or English (1234.5); %18 = 0,18.

(function () {
    "use strict";

    const ERR = {
        div0: "#DIV/0!", value: "#VALUE!", ref: "#REF!", name: "#NAME?", cycle: "#CYCLE!", syntax: "#ERROR!",
    };
    let cache = new Map();
    const evaluating = new Set();

    class FormulaError extends Error {
        constructor(code) { super(code); this.code = code; }
    }

    function colIndex(letters) {
        let n = 0;
        for (const ch of letters.toUpperCase()) n = n * 26 + (ch.charCodeAt(0) - 64);
        return n;   // 1-based
    }

    function parseNumberText(text) {
        const s = String(text).trim();
        if (s === "") return 0;
        let t = s.replace(/\s/g, "");
        let percent = false;
        if (t.endsWith("%") || t.startsWith("%")) { percent = true; t = t.replace(/%/g, ""); }
        let n;
        if (/^-?[1-9]\d{0,2}(\.\d{3})+(,\d+)?$/.test(t)) n = Number(t.replace(/\./g, "").replace(",", "."));   // 86.092.168 / 1.234,5
        else if (/^-?\d+,\d+$/.test(t)) n = Number(t.replace(",", "."));                                   // 0,5
        else if (/^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(t)) n = Number(t.replace(/,/g, ""));                  // 1,234.5
        else if (/^-?\d*\.?\d+(e-?\d+)?$/i.test(t)) n = Number(t);
        else return null;
        return percent ? n / 100 : n;
    }

    // ---- 1,000: a thousand or one? (number-marks.js) ----
    let proofs = null, proofsFor = null;   // of the sheet on screen, as long as the cache lives
    function sheetProofs() {
        if (proofsFor === cache) return proofs;
        const cells = [], codes = new Set();
        hsEachSheetRow((data, row) => {
            for (const field in data) {
                const text = data[field];
                if (typeof text !== "string" || text === "") continue;
                if (row === 0 && HS_CODE_NAME.test(text)) codes.add(field);
                if (!text.includes(",") && !text.includes(".")) continue;
                const code = window.hsBlankNumberOf ? window.hsBlankNumberOf(row, field) : null;
                if (code === "text" || code === "date") continue;
                const settled = hsBlankMarks[`${row}:${field}`];
                cells.push({ column: field, text, mark: settled && settled.text === text ? settled.mark : undefined });
            }
        });
        proofs = hsMarkProofs(cells, codes);
        proofsFor = cache;
        return proofs;
    }

    // the decimal mark of a 1,000 / 1.000 in this cell; null: nothing says it, or it can be read in one way only
    window.hsSheetMark = function (row, field, text) {
        const found = hsDecimalMark(text);
        if (!found || found.mark) return null;
        const settled = hsBlankMarks[`${row}:${field}`];
        return settled && settled.text === text ? settled.mark : hsProvenMark(sheetProofs(), field, text);
    };

    function parseCell(text, row, field) {
        const mark = window.hsSheetMark(row, field, text);
        return parseNumberText(mark ? hsUnmistakable(text, mark) : text);
    }

    // ---- reading cells -------------------------------------------------------
    function rawAt(row, col) {
        if (row < 0 || col < 1 || col > EMPTY_COLUMN_COUNT) throw new FormulaError(ERR.ref);
        const data = hsSheetData(row);     // also of a row that a filter hides
        if (!data) throw new FormulaError(ERR.ref);
        return data[`col_${col}`];
    }

    // value of a cell: number, text, "" (empty) — formulas evaluated (with cycle check)
    function cellValue(row, col) {
        const key = `${row},${col}`;
        if (cache.has(key)) {
            const v = cache.get(key);
            if (v instanceof FormulaError) throw v;
            return v;
        }
        const raw = rawAt(row, col);
        if (raw === undefined || raw === null || String(raw).trim() === "") return "";
        const text = String(raw);
        if (window.hsBlankNumberOf && window.hsBlankNumberOf(row, `col_${col}`) === "text") return text;   // a text cell is never a formula
        if (text.trim().startsWith("=") && text.trim().length > 1) {
            if (evaluating.has(key)) throw new FormulaError(ERR.cycle);
            evaluating.add(key);
            try {
                const v = evaluate(text.trim().slice(1));
                cache.set(key, v);
                return v;
            } catch (e) {
                const err = e instanceof FormulaError ? e : new FormulaError(ERR.syntax);
                cache.set(key, err);
                throw err;
            } finally {
                evaluating.delete(key);
            }
        }
        const n = parseCell(text, row, `col_${col}`);
        return n === null ? text : n;
    }

    function toNumber(v) {
        if (v === "") return 0;
        if (typeof v === "boolean") return v ? 1 : 0;
        if (typeof v === "number") return v;
        const n = parseNumberText(v);
        if (n === null) throw new FormulaError(ERR.value);
        return n;
    }

    // ---- tokenizer -------------------------------------------------------------
    function tokenize(src) {
        const tokens = [];
        let i = 0;
        // a comma between digits is a decimal comma (Turkish Excel: =B2*0,25 and =EĞER(A1>0,5;…));
        // in English-style formulas with ( and no ; it separates arguments (=IF(B2=0,0,B4/B2))
        const decimalComma = src.includes(";") || !src.includes("(");
        while (i < src.length) {
            const ch = src[i];
            if (/\s/.test(ch)) { i++; continue; }
            let m;
            const rest = src.slice(i);
            if ((m = /^"([^"]*)"/.exec(rest))) { tokens.push({ t: "str", v: m[1] }); i += m[0].length; continue; }
            if ((m = /^\$?([A-Za-z]{1,3})\$?(\d+)(?::\$?([A-Za-z]{1,3})\$?(\d+))?(?![A-Za-z0-9_(])/.exec(rest))) {
                const a = { r: Number(m[2]) - 1, c: colIndex(m[1]) };
                if (m[3]) tokens.push({ t: "range", a, b: { r: Number(m[4]) - 1, c: colIndex(m[3]) } });
                else tokens.push({ t: "ref", a });
                i += m[0].length; continue;
            }
            if ((m = /^[A-Za-zÇĞİÖŞÜçğıöşü_][A-Za-zÇĞİÖŞÜçğıöşü_0-9.]*(?=\s*\()/.exec(rest))) {
                tokens.push({ t: "fn", v: m[0].toLocaleUpperCase("tr-TR") }); i += m[0].length; continue;
            }
            if ((m = (decimalComma ? /^\d+(?:[.,]\d+)?(?:e-?\d+)?/i : /^\d+(?:\.\d+)?(?:e-?\d+)?/i).exec(rest))) {
                tokens.push({ t: "num", v: Number(m[0].replace(",", ".")) }); i += m[0].length; continue;
            }
            if ((m = /^(<=|>=|<>|=|<|>)/.exec(rest))) { tokens.push({ t: "cmp", v: m[0] }); i += m[0].length; continue; }
            if ((m = /^(TRUE|FALSE|DOĞRU|YANLIŞ)(?![A-Za-zÇĞİÖŞÜçğıöşü_0-9(])/i.exec(rest))) {
                tokens.push({ t: "bool", v: /^(TRUE|DOĞRU)$/i.test(m[0]) }); i += m[0].length; continue;
            }
            if ("+-*/^&%()".includes(ch)) { tokens.push({ t: ch }); i++; continue; }
            if (ch === ";" || ch === ",") { tokens.push({ t: "sep" }); i++; continue; }
            throw new FormulaError(ERR.syntax);
        }
        return tokens;
    }

    // ---- parser / evaluator (recursive descent) ---------------------------------
    function evaluate(src) {
        const tokens = tokenize(src);
        let pos = 0;
        const peek = () => tokens[pos];
        const take = t => { const tok = tokens[pos]; if (!tok || (t && tok.t !== t)) throw new FormulaError(ERR.syntax); pos++; return tok; };

        function compare() {
            let v = concat();
            while (peek() && peek().t === "cmp") {
                const op = take().v; const r = concat();
                v = compareValues(v, r, op);
            }
            return v;
        }
        function compareValues(a, b, op) {
            let x = a, y = b;
            const na = typeof a === "number" || typeof a === "boolean" || (a !== "" && parseNumberText(a) !== null);
            const nb = typeof b === "number" || typeof b === "boolean" || (b !== "" && parseNumberText(b) !== null);
            if ((na || a === "") && (nb || b === "")) { x = toNumber(a); y = toNumber(b); }
            else { x = String(a).toLocaleLowerCase("tr-TR"); y = String(b).toLocaleLowerCase("tr-TR"); }
            switch (op) {
                case "=": return x === y;
                case "<>": return x !== y;
                case "<": return x < y;
                case ">": return x > y;
                case "<=": return x <= y;
                default: return x >= y;
            }
        }
        function concat() {
            let v = additive();
            while (peek() && peek().t === "&") { take(); const r = additive(); v = textOf(v) + textOf(r); }
            return v;
        }
        function additive() {
            let v = term();
            while (peek() && (peek().t === "+" || peek().t === "-")) {
                const op = take().t; const r = term();
                v = op === "+" ? toNumber(v) + toNumber(r) : toNumber(v) - toNumber(r);
            }
            return v;
        }
        function term() {
            let v = power();
            while (peek() && (peek().t === "*" || peek().t === "/")) {
                const op = take().t; const r = power();
                if (op === "*") v = toNumber(v) * toNumber(r);
                else {
                    const d = toNumber(r);
                    if (d === 0) throw new FormulaError(ERR.div0);
                    v = toNumber(v) / d;
                }
            }
            return v;
        }
        function power() {
            let v = unary();
            while (peek() && peek().t === "^") { take(); v = Math.pow(toNumber(v), toNumber(unary())); }
            return v;
        }
        function unary() {
            if (peek() && (peek().t === "-" || peek().t === "+")) {
                const op = take().t; const v = unary();
                return op === "-" ? -toNumber(v) : toNumber(v);
            }
            return postfix();
        }
        function postfix() {
            let v = primary();
            while (peek() && peek().t === "%") { take(); v = toNumber(v) / 100; }
            return v;
        }
        function primary() {
            const tok = take();
            if (tok.t === "num") return tok.v;
            if (tok.t === "str") return tok.v;
            if (tok.t === "bool") return tok.v;
            if (tok.t === "ref") return cellValue(tok.a.r, tok.a.c);
            if (tok.t === "range") throw new FormulaError(ERR.value);   // a range only inside a function
            if (tok.t === "(") { const v = compare(); take(")"); return v; }
            if (tok.t === "fn") return callFunction(tok.v);
            throw new FormulaError(ERR.syntax);
        }
        function args() {
            take("(");
            const list = [];
            if (peek() && peek().t === ")") { take(); return list; }
            for (;;) {
                const next = peek() && peek().t === "range" && tokens[pos + 1] && ["sep", ")"].includes(tokens[pos + 1].t);
                if (next) list.push(rangeValues(take()));
                else list.push([compare()]);
                if (peek() && peek().t === "sep") { take(); continue; }
                take(")");
                return list;
            }
        }
        // IF / IFERROR: evaluate only the branch that is used (errors in the other one do not matter)
        function lazyArgs() {
            take("(");
            const spans = [];
            let depth = 0, start = pos;
            for (;;) {
                const tok = tokens[pos];
                if (!tok) throw new FormulaError(ERR.syntax);
                if (tok.t === "(") depth++;
                if (tok.t === ")" && depth === 0) { if (pos > start || spans.length) spans.push([start, pos]); pos++; return spans; }
                if (tok.t === ")") depth--;
                if (tok.t === "sep" && depth === 0) { spans.push([start, pos]); start = pos + 1; }
                pos++;
            }
        }
        function evalSpan(span) {
            if (!span || span[0] === span[1]) return "";
            const save = pos, prev = tokens.slice();
            const sub = tokens.slice(span[0], span[1]);
            tokens.length = 0; tokens.push(...sub);
            pos = 0;
            try {
                const v = compare();
                if (pos < tokens.length) throw new FormulaError(ERR.syntax);
                return v;
            } finally {
                tokens.length = 0; tokens.push(...prev);
                pos = save;
            }
        }
        function truthy(v) {
            if (typeof v === "boolean") return v;
            if (v === "") return false;
            if (typeof v === "number") return v !== 0;
            const n = parseNumberText(v);
            if (n !== null) return n !== 0;
            throw new FormulaError(ERR.value);
        }
        function callFunction(name) {
            if (name === "IF" || name === "EĞER") {
                const spans = lazyArgs();
                return truthy(evalSpan(spans[0])) ? evalSpan(spans[1]) : (spans[2] ? evalSpan(spans[2]) : false);
            }
            if (name === "IFERROR" || name === "EĞERHATA") {
                const spans = lazyArgs();
                try { return evalSpan(spans[0]); } catch (e) { if (e instanceof FormulaError) return evalSpan(spans[1]); throw e; }
            }
            const list = args();
            const flat = list.flat();
            const nums = () => flat.filter(v => v !== "" && (typeof v === "number" || parseNumberText(v) !== null)).map(toNumber);
            switch (name) {
                case "SUM": case "TOPLA": return nums().reduce((a, b) => a + b, 0);
                case "AVERAGE": case "ORTALAMA": {
                    const n = nums(); if (!n.length) throw new FormulaError(ERR.div0);
                    return n.reduce((a, b) => a + b, 0) / n.length;
                }
                case "MIN": { const n = nums(); return n.length ? Math.min(...n) : 0; }
                case "MAX": { const n = nums(); return n.length ? Math.max(...n) : 0; }
                case "COUNT": case "BAĞ_DEĞ_SAY": return nums().length;
                case "ROUND": case "YUVARLA": {
                    const x = toNumber((list[0] || [""])[0]); const d = list[1] ? toNumber(list[1][0]) : 0;
                    const f = Math.pow(10, d); return Math.round(x * f) / f;
                }
                case "ABS": case "MUTLAK": return Math.abs(toNumber((list[0] || [""])[0]));
                case "AND": case "VE": return flat.every(truthy);
                case "OR": case "YADA": return flat.some(truthy);
                case "NOT": case "DEĞİL": return !truthy((list[0] || [""])[0]);
                default: throw new FormulaError(ERR.name);
            }
        }
        function rangeValues(tok) {
            const r1 = Math.min(tok.a.r, tok.b.r), r2 = Math.max(tok.a.r, tok.b.r);
            const c1 = Math.min(tok.a.c, tok.b.c), c2 = Math.max(tok.a.c, tok.b.c);
            if ((r2 - r1 + 1) * (c2 - c1 + 1) > 100000) throw new FormulaError(ERR.ref);
            const out = [];
            for (let r = r1; r <= r2; r++) for (let c = c1; c <= c2; c++) out.push(cellValue(r, c));
            return out;
        }
        function textOf(v) {
            if (typeof v === "boolean") return v ? "DOĞRU" : "YANLIŞ";
            return typeof v === "number" ? formatNumber(v) : String(v);
        }

        const result = compare();
        if (pos < tokens.length) throw new FormulaError(ERR.syntax);
        return result;
    }

    function formatNumber(n) {
        if (!isFinite(n)) return ERR.div0;
        return n.toLocaleString("tr-TR", { maximumFractionDigits: Math.abs(n) < 1 ? 4 : 2 });
    }

    // Number format codes (app/services/numformats.py): shown, the value does not change
    function fixed(n, d) {
        return n.toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d });
    }
    window.hsFormatCode = function (n, code) {
        if (typeof n !== "number" || !isFinite(n)) return null;
        const sign = n < 0 ? "-" : "";
        const a = Math.abs(n);
        switch (code) {
            case "int": return fixed(n, 0);
            case "dec2": return fixed(n, 2);
            case "pct0": return `${sign}%${fixed(a * 100, 0)}`;
            case "pct1": return `${sign}%${fixed(a * 100, 1)}`;
            case "pct2": return `${sign}%${fixed(a * 100, 2)}`;
            case "try": return `${sign}₺${fixed(a, 0)}`;
            case "usd": return `${sign}$${fixed(a, 0)}`;
            case "eur": return `${sign}€${fixed(a, 0)}`;
            case "try2": return `${sign}₺${fixed(a, 2)}`;
            case "usd2": return `${sign}$${fixed(a, 2)}`;
            case "eur2": return `${sign}€${fixed(a, 2)}`;
            case "rate4": return fixed(n, 4);              // exchange rate
            case "pctv": return `${sign}%${fixed(a, 2)}`;   // 7.92 in the file is 7.92%
            case "acc": return n === 0 ? "-" : n < 0 ? `(${fixed(a, 0)})` : fixed(n, 0);
            case "k": return `${fixed(n / 1000, 1)} B`;
            case "m": return `${fixed(n / 1e6, 1)} Mn`;
            default: return null;
        }
    };

    // ---- grid hooks --------------------------------------------------------------
    // valueFormatter of the blank sheet's columns: show the result, keep the formula in the cell
    window.hsSheetFormat = function (params) {
        const raw = params.value;
        if (window.hsPivotMode) return raw;
        const field = String(params.colDef.field || "");
        const col = Number(field.replace("col_", ""));
        const group = params.node && params.node.data && params.node.data._group;
        if (group) {     // a group line (sheet-view.js)
            if (field === group.field) return `${hsSheetView.closed.has(group.key) ? "▸" : "▾"} ${raw} (${group.rows.length.toLocaleString("tr-TR")})`;
            if (typeof raw !== "number") return raw;
            const shown = group.codes[field] ? window.hsFormatCode(raw, group.codes[field]) : null;
            return shown === null ? formatNumber(raw) : shown;
        }
        const row = params.node ? hsRowOfNode(params.node) : null;
        if (!col || row === null || row === undefined) return raw;
        const code = window.hsBlankNumberOf ? window.hsBlankNumberOf(row, field) : null;
        if (code === "text" || code === "date") return raw;
        const isFormula = typeof raw === "string" && raw.trim().startsWith("=") && raw.trim().length > 1;
        if (!isFormula) {
            if (!code || raw === undefined || raw === null || String(raw).trim() === "") return raw;
            const n = typeof raw === "number" ? raw : parseCell(String(raw), row, field);
            const shown = n === null ? null : window.hsFormatCode(n, code);
            return shown === null ? raw : shown;
        }
        try {
            const v = cellValue(row, col);
            if (typeof v === "boolean") return v ? "DOĞRU" : "YANLIŞ";
            if (typeof v === "number") {
                const shown = code ? window.hsFormatCode(v, code) : null;
                return shown === null ? formatNumber(v) : shown;
            }
            return String(v);
        } catch (e) {
            return e instanceof FormulaError ? e.code : ERR.syntax;
        }
    };

    // the number a blank-sheet cell shows (formula result or typed number), for conditional formats
    window.hsSheetNumber = function (row, field) {
        const col = Number(String(field).replace("col_", ""));
        if (!col || row === null || row === undefined) return null;
        try {
            const v = cellValue(row, col);
            if (typeof v === "number") return isFinite(v) ? v : null;
            if (typeof v === "string" && v.trim() !== "") return parseNumberText(v);
        } catch (e) {
            return null;
        }
        return null;
    };
    // what a cell counts as in a subtotal or a number filter: { n }, { error }, or null (no number; 007 is a code)
    window.hsSheetResult = function (row, field) {
        const code = window.hsBlankNumberOf ? window.hsBlankNumberOf(row, field) : null;
        if (code === "text" || code === "date") return null;
        try {
            const v = cellValue(row, Number(field.replace("col_", "")));
            return typeof v === "number" && !/^\s*0\d+\s*$/.test(String(hsSheetData(row)[field])) ? { n: v } : null;
        } catch (e) {
            return { error: e instanceof FormulaError ? e.code : ERR.syntax };
        }
    };
    window.hsSheetForget = () => { cache = new Map(); };     // other rows are on their way: nothing read before counts

    window.hsParseNumber = text => (String(text).trim() === "" ? null : parseNumberText(text));

    // typed in a dialog about this cell: 1,000 means what it means in the cell's column
    window.hsParseNumberLike = (text, row, field) => (String(text).trim() === "" ? null : parseCell(String(text), row, field));

    window.hsSheetIsFormula = raw => typeof raw === "string" && raw.trim().startsWith("=") && raw.trim().length > 1;

    // any change in the blank sheet: recompute every visible formula
    window.hsSheetRecalc = function () {
        cache = new Map();
        if (!window.hsPivotMode && typeof gridApi !== "undefined" && gridApi) {
            hsViewTotals();
            gridApi.refreshCells({ force: true });
        }
    };

    function hook() {
        if (typeof gridApi === "undefined" || !gridApi) { setTimeout(hook, 200); return; }
        // Delete or a drag over many cells reports each one: they share one refresh
        let waiting = false;
        gridApi.addEventListener("cellValueChanged", () => {
            cache = new Map();
            if (window.hsPivotMode || waiting) return;
            waiting = true;
            setTimeout(() => { waiting = false; window.hsSheetRecalc(); }, 0);
        });
        gridApi.addEventListener("rowDataUpdated", () => { cache = new Map(); });
    }
    hook();

    // for tests
    window.hsSheetEvaluate = function (formula) {
        cache = new Map();
        try { return evaluate(String(formula).replace(/^=/, "")); } catch (e) { return e.code || ERR.syntax; }
    };
})();
