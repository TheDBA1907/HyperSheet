// "1,000" is a thousand in an English Excel and one in a Turkish one. The cell alone cannot tell;
// the rest of the table usually can ("4.0%", "1,234.50"). The same rules as settle_marks in
// app/services/workbench.py (Make a Model), so formulas, Format and Highlight cells read a cell as
// the model will. What was settled when a table was pasted is kept per cell in hsBlankMarks.
// Loaded before hypersheet.js and sheet-formula.js.

// "row:field" -> { text, mark }: mark is the decimal mark. It counts only while the cell still holds this text.
const hsBlankMarks = {};

const HS_NUMBERISH = /^\s*\(?[-+]?\s*(%|₺|\$|€)?\s*\d[\d.,]*(?:[   ]\d{3}[\d.,]*)*\s*(%|TL|₺|\$|€)?\s*\)?\s*$/;
const HS_CODE_NAME = /yıl|yil|year|(^|[^\p{L}\d_])ay([^\p{L}\d_]|$)|ay$|month|çeyrek|ceyrek|quarter|dönem|donem|period|kod|code|(^|[^\p{L}\d_])id([^\p{L}\d_]|$)|no([^\p{L}\d_]|$)|numara|number|tarih|date|hafta|week|gün|gun|day/iu;

// { mark: the decimal mark this number proves, strong }; mark "": 1,000 or 1.000, which proves
// nothing; null: not a number with a comma or a point
function hsDecimalMark(text) {
    if (typeof text !== "string" || !/[.,]/.test(text) || !HS_NUMBERISH.test(text)) return null;
    const m = /^[-+]?(\d+)((?:[.,]\d+)+)$/.exec(text.replace(/[\s()%₺$€]|TL/g, ""));
    if (!m) return null;
    const marks = m[2].match(/[.,]/g), groups = m[2].split(/[.,]/).slice(1), last = marks.length - 1;
    if (!last) {
        if (groups[0].length === 3 && m[1].length <= 3) {
            if (!m[1].startsWith("0")) return { mark: "", strong: false };
            if (m[1] === "0" && marks[0] === ".") return { mark: ".", strong: false };   // 0.125 is never 125
        }
        return { mark: marks[0], strong: text.includes("%") };
    }
    const before = marks.slice(0, last);
    if (m[1].length > 3 || new Set(before).size > 1 || groups.slice(0, last).some(g => g.length !== 3)) return null;
    if (marks[last] !== marks[0]) return { mark: marks[last], strong: true };             // 1,234.50
    return groups[last].length === 3 ? { mark: marks[0] === "," ? "." : ",", strong: true } : null;   // 1,234,567
}

// What a table proves. cells: [{ column, text, mark? }] (mark: already settled); codes: columns whose
// name says code / year / date: 120.01 under "Hesap Kodu" says nothing about the amounts
function hsMarkProofs(cells, codes = new Set()) {
    const proofs = { columns: new Map(), table: {} };
    for (const { column, text, mark } of cells) {
        const found = mark ? { mark, strong: true } : hsDecimalMark(text);
        if (!found || !found.mark) continue;
        if (!proofs.columns.has(column)) proofs.columns.set(column, {});
        const own = proofs.columns.get(column);
        own[found.mark] = own[found.mark] || found.strong;
        if (found.strong || !codes.has(column)) proofs.table[found.mark] = proofs.table[found.mark] || found.strong;
    }
    return proofs;
}

// The decimal mark of a 1,000 / 1.000 in this column, or null: the table does not say
function hsProvenMark(proofs, column, text) {
    const only = marks => {      // a 0,5 typed under 1,234.50 does not make 1,000 one
        const all = Object.keys(marks), strong = all.filter(m => marks[m]);
        return strong.length === 1 ? strong[0] : all.length === 1 ? all[0] : null;
    };
    const own = only(proofs.columns.get(column) || {});
    if (own) return own;
    const table = only(proofs.table);
    return table && (!text.includes(table) || proofs.table[table]) ? table : null;
}

// 1,000 / 1.000 written so that it can be read in one way only
function hsUnmistakable(text, mark) {
    if (mark === ".") return text.includes(",") ? text.replace(/,/g, "") : text.replace(".", ",");
    return text.replace(/\./g, "");
}

// ------------------------------------------------------------------ what Excel puts on the clipboard
// Besides the text there is an HTML table. Since Excel 2007 it holds the numbers as shown too (not the
// full value), but also each cell's number format: it tells 1,000 apart and whether decimals were hidden.

function hsExcelFormats(html) {
    const formats = new Map();
    for (const [, name, body] of String(html || "").matchAll(/(?:^|[\s}>])(?:\.(\w+)|td)\s*\{([^}]*)\}/g)) {
        const m = /mso-number-format:\s*(?:"([^"]*)"|([^;\s]+))/.exec(body);
        if (!m) continue;
        const format = (m[1] ?? m[2]).replace(/\\([0-9a-f]{4}) ?/gi, (_, hex) => String.fromCharCode(parseInt(hex, 16)))
            .replace(/\\(.)/g, "$1");
        formats.set(name || "", format.split(";")[0].replace(/"[^"]*"|\[[^\]]*\]|\\.|_./g, ""));
    }
    return formats;
}

const hsFormatGroups = format => /#[.,]##0/.test(format);
const hsFormatWhole = format => /0/.test(format) && !/[a-z@]/i.test(format) && !/0[.,][0#]/.test(format.replace(/#[.,]##0/g, "0"));

// Some pasted cells have a format without decimals: Excel gave them rounded
function hsDecimalsHidden(html) {
    return [...hsExcelFormats(html)].some(([name, format]) => name && hsFormatWhole(format)
        && new RegExp(`<td[^>]*class=["']?${name}(?![\\w-])`, "i").test(html));
}

// The decimal mark that the formats give to the "1,000"s of the table; null: they do not say, or not the same
function hsFormatMark(rows, places, html) {
    const formats = hsExcelFormats(html);
    if (!formats.size) return null;
    const grid = [];
    new DOMParser().parseFromString(html, "text/html").querySelectorAll("tr").forEach((tr, r) => {
        grid[r] = grid[r] || [];
        let c = 0;
        [...tr.children].forEach(td => {
            while (grid[r][c]) c++;
            for (let i = 0; i < (td.rowSpan || 1); i++) {
                grid[r + i] = grid[r + i] || [];
                for (let j = 0; j < (td.colSpan || 1); j++) grid[r + i][c + j] = td;
            }
        });
    });
    const marks = new Set(places.map(([r, c]) => {
        const td = grid[r] && grid[r][c], text = rows[r][c].trim();
        if (!td || td.textContent.trim() !== text) return null;
        const format = formats.get(td.className) ?? formats.get("") ?? "";
        const mark = text.includes(",") ? "," : ".";
        if (hsFormatGroups(format)) return hsFormatWhole(format) ? (mark === "," ? "." : ",") : null;
        return format === "General" ? mark : null;       // General never writes a thousands separator
    }));
    return marks.size === 1 ? [...marks][0] : null;
}

// What the 1,000s of a pasted table mean: { marks: Map "r,c" -> decimal mark, ask: the first one nobody
// can tell, or null }. known(r, c, text): what the sheet it goes into says.
function hsPastedMarks(rows, html, known = () => null) {
    const cells = [], open = [];
    rows.forEach((row, r) => row.forEach((text, c) => {
        const found = hsDecimalMark(text);
        if (!found) return;
        if (found.mark) cells.push({ column: c, text }); else open.push([r, c]);
    }));
    const marks = new Map();
    if (!open.length) return { marks, ask: null };
    const codes = new Set((rows[0] || []).map((name, c) => HS_CODE_NAME.test(name) ? c : -1));
    const proofs = hsMarkProofs(cells, codes);
    let left = open.filter(([r, c]) => {
        const mark = hsProvenMark(proofs, c, rows[r][c]);
        if (mark) marks.set(`${r},${c}`, mark);
        return !mark;
    });
    const format = left.length && html ? hsFormatMark(rows, left, html) : null;
    left = left.filter(([r, c]) => {
        const mark = format || known(r, c, rows[r][c]);
        if (mark) marks.set(`${r},${c}`, mark);
        return !mark;
    });
    // 1.000 is read as a thousand here anyway (Turkish), as before; only the comma has to be asked
    const at = left.find(([r, c]) => rows[r][c].includes(","));
    const name = at && at[0] > 0 && !HS_NUMBERISH.test(rows[0][at[1]]) ? rows[0][at[1]].trim() : "";
    return { marks, left, ask: at ? { text: rows[at[0]][at[1]].trim(), mark: ",", column: name } : null };
}
