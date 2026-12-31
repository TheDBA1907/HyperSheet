// Fill by dragging the small square at the corner of the selection, down or to the right, like Excel:
// - two or more numbers go on with the same step; one number is repeated (with Ctrl: 1, 2, 3 …);
// - dates, month and day names, quarters (2026 Q1) and texts with a number (Ürün 1) go on from one cell;
// - with Ctrl the cells are repeated instead; anything that is no series is repeated;
// - a formula moves its addresses along ($ keeps them), on the Workbench;
// - in a workbook totals and formula cells are left out: they do not use up a step.
// The whole fill is one step for Ctrl+Z. Loaded after pivot.js.

// ---------------------------------------------------------------------- what comes next

const HS_NAME_LISTS = [
    ["tr", "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık"],
    ["tr", "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara"],
    ["en", "January February March April May June July August September October November December"],
    ["en", "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec"],
    ["tr", "Pazartesi Salı Çarşamba Perşembe Cuma Cumartesi Pazar"],
    ["tr", "Pzt Sal Çar Per Cum Cmt Paz"],
    ["en", "Monday Tuesday Wednesday Thursday Friday Saturday Sunday"],
    ["en", "Mon Tue Wed Thu Fri Sat Sun"],
].map(([locale, names]) => ({ locale, names: names.split(" ") }));

const hsMod = (n, m) => ((n % m) + m) % m;
const hsDayNumber = (y, m, d) => Date.UTC(y, m, d) / 86400000;

// Every reader: text -> null, or { key, at, write }: its place in a series, and the text of any place.
// Texts belong to one series when the same reader gives them the same key.
function hsReadDate(text) {
    let m = /^(\d{1,2})([./-])(\d{1,2})\2(\d{4})( \d{1,2}:\d{2}(?::\d{2})?)?$/.exec(text);
    const iso = !m && /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
    if (!m && !iso) return null;
    const [y, mo, d] = iso ? [+iso[1], +iso[2] - 1, +iso[3]] : [+m[4], +m[3] - 1, +m[1]];
    const day = new Date(Date.UTC(y, mo, d));
    if (day.getUTCMonth() !== mo || day.getUTCDate() !== d) return null;   // 31.02.2026
    const short = m && (m[1].length === 1 || m[3].length === 1);
    const two = n => (short ? String(n) : String(n).padStart(2, "0"));
    return {
        key: iso ? "iso" : `${m[2]}${m[5] || ""}`,
        at: hsDayNumber(y, mo, d),
        month: y * 12 + mo, day: d, last: hsDayNumber(y, mo + 1, 0) === hsDayNumber(y, mo, d),
        write: at => {
            const x = new Date(at * 86400000);
            const parts = [two(x.getUTCDate()), two(x.getUTCMonth() + 1), x.getUTCFullYear()];
            return iso ? parts.reverse().join("-") : parts.join(m[2]) + (m[5] || "");
        },
    };
}

function hsReadName(list, text) {   // Ocak, Ocak 2026, Oca 26, Pazartesi
    const m = /^(\p{L}+)(?:([ .\/-])(\d{4}|\d{2}))?$/u.exec(text);
    if (!m) return null;
    const { locale, names } = list;
    const at = names.findIndex(n => n.toLocaleLowerCase(locale) === m[1].toLocaleLowerCase(locale));
    if (at < 0 || (m[3] && names.length !== 12)) return null;
    const asTyped = m[1] === m[1].toLocaleUpperCase(locale) ? n => n.toLocaleUpperCase(locale)
        : m[1] === m[1].toLocaleLowerCase(locale) ? n => n.toLocaleLowerCase(locale) : n => n;
    return {
        key: m[3] ? m[2] + m[3].length : "", at: m[3] ? m[3] * 12 + at : at,
        write: i => asTyped(names[hsMod(i, names.length)])
            + (m[3] ? m[2] + String(Math.floor(i / 12)).padStart(m[3].length, "0").slice(-m[3].length) : ""),
    };
}

function hsReadPeriod(text) {   // Q1, 2026 Q1, Q1 2026, Ç1, 2026 H1, 1. Çeyrek
    const m = /^(\d{4}[ -])?([QÇH]?)([1-4])(\. ?Çeyrek)?([ -]\d{4})?$/i.exec(text);
    if (!m || Boolean(m[2]) === Boolean(m[4]) || (m[1] && m[5])) return null;
    const count = m[2].toUpperCase() === "H" ? 2 : 4;
    if (m[3] > count) return null;
    const year = /\d{4}/.exec(m[1] || m[5] || "");
    const part = (piece, y) => (piece ? piece.replace(/\d{4}/, y) : "");
    return {
        key: [m[2], m[4], part(m[1], "y"), part(m[5], "y")].join("|"),
        at: (year ? year[0] * count : 0) + (m[3] - 1),
        write: i => {
            const y = Math.floor(i / count);
            return part(m[1], y) + m[2] + (hsMod(i, count) + 1) + (m[4] || "") + part(m[5], y);
        },
    };
}

function hsReadWeek(text) {   // 2026 W05: ISO weeks, a year has 52 or 53
    const m = /^(\d{4})([ -]W)(\d{2})$/.exec(text);
    if (!m) return null;
    const firstThursday = y => { const jan4 = hsDayNumber(y, 0, 4); return jan4 - hsMod(jan4 + 3, 7) + 3; };
    return {
        key: m[2], at: firstThursday(+m[1]) / 7 + (m[3] - 1),
        write: i => {
            const y = new Date(Math.round(i * 7) * 86400000).getUTCFullYear();
            return y + m[2] + String(Math.round(i - firstThursday(y) / 7) + 1).padStart(2, "0");
        },
    };
}

function hsReadCode(text) {   // Ürün 1, A-007, 1. Hafta, 007
    const m = /^(.*\p{L}.*[^\d.,:\/]|.*\p{L})(\d{1,15})()$/u.exec(text)
        || /^()(\d{1,15})(\.?\s+\D*\p{L}\D*)$/u.exec(text) || /^()(\d{1,15})()$/.exec(text);
    if (!m) return null;
    const width = m[2][0] === "0" ? m[2].length : 0;
    return { key: `${m[1]}|${m[3]}`, at: Number(m[2]), write: i => m[1] + String(Math.abs(i)).padStart(width, "0") + m[3] };
}

const HS_READERS = [hsReadDate, ...HS_NAME_LISTS.map(list => text => hsReadName(list, text)), hsReadPeriod, hsReadWeek, hsReadCode];

// place(i): the i-th place after the first one, when the places are evenly spaced; else null
function hsEvenSteps(places) {
    const step = places.length > 1 ? places[1] - places[0] : 1;
    const even = places.every((p, i) => Math.abs(p - places[0] - step * i) <= 1e-9 * Math.max(1, Math.abs(p)));
    return even ? i => places[0] + step * i : null;
}

function hsTextSeries(texts) {
    for (const read of HS_READERS) {
        const items = texts.map(read);
        if (!items.every(x => x && x.key === items[0].key)) continue;
        if (items[0].month !== undefined && items.length > 1) {   // 01.01, 01.02 or 31.01, 28.02: months, not days
            const sameDay = items.every(x => x.day === items[0].day);
            const months = hsEvenSteps(items.map(x => x.month));
            if (months && items[1].month !== items[0].month && (sameDay || items.every(x => x.last))) {
                return i => {
                    const end = hsDayNumber(Math.floor(months(i) / 12), hsMod(months(i), 12) + 1, 0);
                    const day = new Date(end * 86400000).getUTCDate();
                    return items[0].write(sameDay ? end - day + Math.min(items[0].day, day) : end);
                };
            }
        }
        const place = hsEvenSteps(items.map(x => x.at));
        return place && (i => items[0].write(place(i)));
    }
    return null;
}

// A number as typed: { n, body, before, after }, the % sign apart. null: not a number.
function hsReadNumber(value) {
    if (typeof value === "number") return { n: value };
    const m = /^(%?)\s*([-+\d.,\se]*\d)\s*(%?)$/i.exec(String(value).trim());
    if (!m || /^0\d+$/.test(m[2])) return null;   // 007 is a code
    const n = window.hsParseNumber(m[2]);
    return n === null ? null : { n, body: m[2], before: m[1], after: m[3] };
}

// Written like the numbers it goes on from: 1.500 -> 1.600, 0,5 -> 0,6, %18 -> %19
function hsNumberText(n, decimals, like) {
    let [whole, part] = (decimals === null ? String(Number(n.toPrecision(12))) : n.toFixed(decimals)).split(".");
    if (/^-0*$/.test(whole) && !/[1-9]/.test(part || "")) whole = "0";
    const body = like.body.replace(/\s/g, "");
    const turkish = /^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(body), english = !turkish && /^-?\d{1,3}(,\d{3})+\.\d+$|^-?\d{1,3}(,\d{3}){2,}$/.test(body);
    const group = turkish ? "." : english ? "," : "";
    const point = english || /^-?\d*\.\d+$/.test(body) && !turkish ? "." : ",";
    const text = whole.replace(/\B(?=(\d{3})+$)/g, group) + (part ? point + part : "");
    const safe = window.hsParseNumber(text) === Number(`${whole}.${part || 0}`) ? text : whole + (part ? `,${part}` : "");
    return like.before + safe + like.after;
}

function hsNumberSeries(numbers) {
    const values = numbers.map(x => x.n);
    const even = hsEvenSteps(values);
    const digits = numbers.map(({ n, body }) => {
        if (/e/i.test(String(n))) return Infinity;
        const typed = body && Number(body.replace(/\D/g, "")) !== Math.abs(n) && /[.,](\d+)$/.exec(body);   // 2,00 keeps two
        return typed ? typed[1].length : (String(n).split(".")[1] || "").length;
    });
    const decimals = Math.max(...digits), same = digits.every(d => d === decimals);   // 0,50 0,60 -> 0,70; 0,5 1 -> 1,5 2
    let place = even;
    if (!even) {   // the straight line closest to the numbers, as Excel does
        const middle = (values.length - 1) / 2, mean = values.reduce((a, b) => a + b, 0) / values.length;
        const slope = values.reduce((s, v, i) => s + (i - middle) * (v - mean), 0) / values.reduce((s, v, i) => s + (i - middle) ** 2, 0);
        place = i => mean + slope * (i - middle);
    }
    const exact = even && decimals <= 12 ? decimals : null;
    const like = numbers.find(x => x.body && /[.,]/.test(x.body)) || numbers.find(x => x.body);
    return i => {
        const n = place(i);
        if (like) return hsNumberText(n, exact !== null && !same ? null : exact, like);
        return exact === null ? Number(n.toPrecision(12)) : Number(n.toFixed(exact));
    };
}

// The `count` values that come after `source`. other: Ctrl is held.
// shift(formula, from, to): the formula of the from-th source cell, written in the to-th cell.
function hsFillValues(source, count, other, shift) {
    const texts = source.map(v => String(v ?? "").trim());
    const numbers = texts.every(t => t !== "") ? source.map(hsReadNumber) : [null];
    let next = null;
    if (numbers.every(Boolean)) {
        if (other === (source.length === 1)) next = hsNumberSeries(numbers);
    } else if (!other && texts.every(t => t !== "" && !t.startsWith("="))) {
        next = hsTextSeries(texts);
    }
    return Array.from({ length: count }, (_, i) => {
        const to = source.length + i, from = i % source.length;
        if (next) return next(to);
        return texts[from].startsWith("=") && shift ? shift(source[from], from, to) : source[from];
    });
}

// =B2*$C$1 one row down: =B3*$C$1. Texts in "…" stay.
function hsShiftFormula(formula, rows, columns) {
    const letters = "A-Za-zÇĞİÖŞÜçğıöşü0-9_.";
    const ref = new RegExp(`(?<![${letters}$])(\\$?)([A-Za-z]{1,3})(\\$?)(\\d+)(?![${letters}(])`, "g");
    return formula.split(/("[^"]*")/).map(piece => piece.startsWith('"') ? piece
        : piece.replace(ref, (_, keepColumn, name, keepRow, row) => {
            const column = [...name.toUpperCase()].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0);
            return keepColumn + (keepColumn ? name : getExcelColumnName(column + columns)) + keepRow + (keepRow ? row : Number(row) + rows);
        })).join("");
}

// ---------------------------------------------------------------------- writing it

const hsFill = { bounds: null, target: null, x: 0, y: 0, timer: null, blockClick: false };

// target: { down, count }: how many rows (or columns) after the selection
function hsFillCells(bounds, target, other) {
    const { displayedColumns, firstRow, lastRow, firstColumn, lastColumn } = bounds;
    const down = target.down;
    const lines = [];
    let left = 0;
    for (let line = down ? firstColumn : firstRow; line <= (down ? lastColumn : lastRow); line++) {
        const first = down ? firstRow : firstColumn, last = down ? lastRow : lastColumn;
        const cells = [];
        for (let i = first; i <= last + target.count; i++) {
            const node = gridApi.getDisplayedRowAtIndex(down ? i : line);
            const column = displayedColumns[down ? line : i];
            const field = column && column.getColDef().field;
            if (!node || !field || node.data._group) continue;   // a group line of the Workbench
            const cell = { node, column, field, source: i <= last };
            if (window.hsPivotMode) {
                if (!field.startsWith("c")) continue;   // a row label
                cell.coords = hsCellCoords(node.data._r, field);
                if (node.data._sub || hsCoordsFormula(cell.coords)) {
                    left += cell.source ? 0 : 1;
                    continue;
                }
            }
            cells.push(cell);
        }
        const source = cells.filter(c => c.source), targets = cells.filter(c => !c.source);
        if (!source.length || !targets.length) continue;
        const columnNumber = cell => Number(cell.field.replace("col_", ""));
        const shift = (formula, from, to) => hsShiftFormula(formula,
            hsRowOfNode(cells[to].node) - hsRowOfNode(cells[from].node), columnNumber(cells[to]) - columnNumber(cells[from]));
        const values = hsFillValues(source.map(c => c.node.data[c.field]), targets.length, other, window.hsPivotMode ? null : shift);
        lines.push(...targets.map((cell, i) => ({ ...cell, value: values[i] ?? null })));
    }
    if (!lines.length) {
        hsShowMessage("Nothing filled: totals and formulas are calculated. Open the group and fill the rows inside it.", true);
        return;
    }
    selectionStartCell = { rowIndex: firstRow, columnId: displayedColumns[firstColumn].getColId() };
    selectionEndCell = {
        rowIndex: lastRow + (down ? target.count : 0),
        columnId: displayedColumns[lastColumn + (down ? 0 : target.count)].getColId(),
    };
    gridApi.setFocusedCell(firstRow, selectionStartCell.columnId);
    if (window.hsPivotMode) {
        hsWriteBlock(lines.map(c => ({ coords: c.coords, value: c.value })),
            lines.map(c => ({ row: c.node.data._r, field: c.field, coords: c.coords, before: c.node.data[c.field] ?? null, after: c.value })),
            "filled", left ? ` · ${left} total or formula cells were left unchanged` : "");
        return;
    }
    hsUndoGroup(() => lines.forEach(c => c.node.setDataValue(c.column, c.value ?? "")));
    gridApi.refreshCells({ force: true });
    hsShowMessage(`Filled ${lines.length} cell${lines.length > 1 ? "s" : ""}${hsHiddenNote(firstRow, selectionEndCell.rowIndex)}`, false);
}

// ---------------------------------------------------------------------- the mouse

// Used by getCellSelectionClass (hypersheet.js): the square, and the cells a drag would fill
window.hsFillClass = function (params, bounds, rowIndex, columnIndex) {
    if (hsFill.target) {
        const { down, count } = hsFill.target, b = hsFill.bounds;
        const inside = down ? rowIndex > b.lastRow && rowIndex <= b.lastRow + count && columnIndex >= b.firstColumn && columnIndex <= b.lastColumn
            : columnIndex > b.lastColumn && columnIndex <= b.lastColumn + count && rowIndex >= b.firstRow && rowIndex <= b.lastRow;
        if (inside) return "hypersheet-fill-target";
    }
    if (rowIndex !== bounds.lastRow || columnIndex !== bounds.lastColumn) return "";
    if (window.hsPivotMode && !(hsState.writable && (params.colDef.field || "").startsWith("c"))) return "";
    return "hypersheet-fill-corner";
};

function hsFillTrack() {
    const grid = document.querySelector("#hypersheet-grid");
    const area = (grid.querySelector(".ag-grid-viewport, .ag-body-viewport") || grid).getBoundingClientRect();
    const b = hsFill.bounds, before = JSON.stringify(hsFill.target);
    let row = b.lastRow + (hsFill.target && hsFill.target.down ? hsFill.target.count : 0);
    let column = b.lastColumn + (hsFill.target && !hsFill.target.down ? hsFill.target.count : 0);
    const under = document.elementFromPoint(hsFill.x, hsFill.y);
    const cell = under && under.closest("#hypersheet-grid .ag-cell");
    if (hsFill.y > area.bottom - 4) {          // past the edge: the table scrolls along
        row = Math.min(row + 1, gridApi.getDisplayedRowCount() - 1);
        gridApi.ensureIndexVisible(row);
    } else if (hsFill.x > area.right - 4) {
        column = Math.min(column + 1, b.displayedColumns.length - 1);
        gridApi.ensureColumnVisible(b.displayedColumns[column]);
    } else if (cell) {
        row = Number(cell.closest(".ag-row").getAttribute("row-index"));
        column = b.displayedColumns.findIndex(c => c.getColId() === cell.getAttribute("col-id"));
    }
    const rows = row - b.lastRow, columns = column - b.lastColumn;
    const down = rows > 0 && (columns <= 0 || rows * 20 >= columns * 64);   // the side dragged further
    hsFill.target = rows > 0 || columns > 0 ? { down, count: down ? rows : columns } : null;
    if (JSON.stringify(hsFill.target) !== before) gridApi.refreshCells({ force: true });
}

function hsFillEnd() {
    clearInterval(hsFill.timer);
    hsFill.bounds = hsFill.target = null;
    gridApi.refreshCells({ force: true });
}

(function () {
    const stop = event => { event.preventDefault(); event.stopPropagation(); };
    const onSquare = event => {
        const cell = event.button === 0 && event.target.closest && event.target.closest(".hypersheet-fill-corner");
        if (!cell || cell.classList.contains("ag-cell-inline-editing")) return false;
        const box = cell.getBoundingClientRect();
        return event.clientX > box.right - 9 && event.clientX <= box.right && event.clientY > box.bottom - 9;
    };
    // On the window, before the grid: pressing the square must not start a selection
    window.addEventListener("pointerdown", event => {
        hsFill.blockClick = false;
        if (hsFill.bounds) hsFillEnd();
        if (!gridApi || !onSquare(event)) return;
        event.stopPropagation();
        gridApi.stopEditing();
        hsFill.bounds = getSelectionBounds();
        if (!hsFill.bounds) return;
        hsFill.blockClick = true;
        hsFill.x = event.clientX;
        hsFill.y = event.clientY;
        hsFill.timer = setInterval(hsFillTrack, 60);
    }, true);
    window.addEventListener("mousedown", event => { if (hsFill.bounds) stop(event); }, true);
    window.addEventListener("click", event => {
        if (hsFill.blockClick) stop(event);
        hsFill.blockClick = false;
    }, true);
    window.addEventListener("pointermove", event => {
        if (!hsFill.bounds) return;
        if (!(event.buttons & 1)) {   // let go where the page could not see it: nothing is filled
            hsFillEnd();
            return;
        }
        hsFill.x = event.clientX;
        hsFill.y = event.clientY;
        hsFillTrack();
    }, true);
    window.addEventListener("pointerup", event => {
        if (!hsFill.bounds) return;
        const { bounds, target } = hsFill;
        hsFillEnd();
        if (target) hsFillCells(bounds, target, event.ctrlKey || event.metaKey);
    }, true);
    window.addEventListener("pointercancel", () => { if (hsFill.bounds) hsFillEnd(); }, true);
    window.addEventListener("keydown", event => {
        if (!hsFill.bounds) return;
        if (event.key === "Escape") hsFillEnd();
        if (event.key !== "Control" && event.key !== "Meta") stop(event);
    }, true);
})();
