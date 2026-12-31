// Double-click a number of the Workbook: the rows it is made of (Yuri, 31 Dec, item 14).
// Only where a cell cannot be typed in (added together, a total, a formula): a cell that can be
// typed in is one number of the workbook, and the double-click opens it for typing as before.
// Read-only; closing it leaves nothing behind.

// The table's filters narrowed to one cell: its row, its column. A group's total has fewer row labels.
function hsCellFilters(result, r, field) {
    const l = result.layout;
    const cell = {};
    const sub = result.sub ? result.sub[r] : 0;
    const headers = result.row_headers[r] || [];
    l.rows.forEach((dim, i) => {
        // Grand Total: its first label is the words "Grand Total", the others are empty or a measure
        const inTotal = sub > 0 ? i < sub : sub < 0 ? i > 0 && headers[i] !== "" : true;
        if (inTotal) cell[dim] = [headers[i]];
    });
    const column = result.column_headers[Number(field.slice(1))] || [];
    l.columns.forEach((dim, i) => { cell[dim] = [column[i]]; });
    const picked = Object.fromEntries(Object.entries(l.filters).filter(([, members]) => members.length));
    return { ...cell, ...picked, ...cell }; // the row and the column first, also in the title
}

// The last line of the list. It says Total only when the rows really add up to the number clicked.
function hsRowsSummary(found, number) {
    const formulas = Object.entries(found.formulas).map(([name, text]) => `${name} = ${text}`);
    const same = (a, b) => typeof a === "number" && typeof b === "number"
        && Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
    const about = formulas.length ? `Calculated: ${formulas.join("; ")}. ` : "";
    if (found.usd && found.total === null && found.count) {
        return { label: "", value: null, note: `${about}Some of these months have no TCMB dollar rate, so there is no total.` };
    }
    if (!found.count) return { label: "", value: null, note: `${about}There are no rows behind this cell.` };
    if (same(found.total, number)) return { label: "Total", value: found.total, note: about.trim() };
    if (formulas.length) {
        return { label: "", value: null, note: `${about}These are the rows it uses; they do not add up to the number.` };
    }
    if (found.rule === "average" && same(found.average, number)) {
        return { label: "Average", value: found.average, note: "This measure is an average, not a sum."
            + (found.weighted ? " Some rows are themselves the average of several rows of your file and count more." : "") };
    }
    if (found.rule === "none") return { label: "", value: null, note: "This measure has no total: its rows are not added together." };
    if (found.rule === "mixed") {
        return { label: "", value: null, note: "Some of these measures are averages or have no total, so the rows do not add up to the number." };
    }
    return { label: "", value: null, note: "These rows do not add up to the number in the table. It may have changed: close this and look again." };
}

let hsRowsRequestId = 0;

async function hsShowCellRows(params) {
    const field = params.colDef.field;
    const result = params.data && params.data._result;
    if (!window.hsPivotMode || !result || params.colDef.editable(params) || hsIsTyping()) return;
    const requestId = ++hsRowsRequestId;
    const number = params.data[field];
    const filters = hsCellFilters(result, params.data._r, field);
    let found;
    try {
        found = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(result.file)}/rows`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ filters }),
        });
    } catch (error) {
        hsShowMessage(`The rows could not be read: ${error.message}`, true);
        return;
    }
    // another double-click, or another table, came in between
    if (requestId !== hsRowsRequestId || !window.hsPivotMode || params.data._result !== result) return;

    const box = document.querySelector("#cellRows");
    const summary = hsRowsSummary(found, number);
    const shown = hsFormatValue({ ...params, value: number });
    const place = Object.values(filters).map(m => (m.length > 3 ? `${m.length} items` : m.join(", "))).join(" / ");
    const rows = found.count > found.rows.length
        ? `First ${hsNumber.format(found.rows.length)} of ${hsNumber.format(found.count)} rows`
        : `${hsNumber.format(found.count)} row${found.count === 1 ? "" : "s"}`;
    box.querySelector("#cellRowsTitle").textContent = `${place || "All"}${shown ? `: ${shown}` : ""}`;
    box.querySelector("#cellRowsNote").textContent = [rows, summary.note].filter(Boolean).join(" · ");
    // in dollars: the amount in the workbook, the rate of its month, then the dollars
    const usd = found.usd, extra = usd ? 2 : 0;
    const dollars = row => (row[row.length - 1] === null ? "no rate" : window.hsFormatCode(row[row.length - 1], "usd2"));
    box.querySelector("thead").innerHTML = `<tr>${found.columns.map(c => `<th>${hsEscape(c)}</th>`).join("")}${usd
        ? '<th class="num">Value</th><th class="num">TCMB rate</th><th class="num">USD</th>' : '<th class="num">Value</th>'}</tr>`;
    box.querySelector("tbody").innerHTML = found.rows.map((row, r) => `<tr>${
        row.slice(0, found.columns.length).map(v => `<td>${hsEscape(v)}</td>`).join("")}${(usd
            ? [hsNumber.format(usd[r][0]), usd[r][1] === null ? "no rate" : window.hsFormatCode(usd[r][1], "rate4"), dollars(row)]
            : [hsNumber.format(row[row.length - 1])]).map(v => `<td class="num">${v}</td>`).join("")}</tr>`).join("");
    box.querySelector("tfoot").innerHTML = summary.label
        ? `<tr><td colspan="${found.columns.length + extra}">${summary.label}</td><td class="num">${hsEscape(
            hsFormatValue({ ...params, value: summary.value }))}</td></tr>` : "";
    box.hidden = false;
    box.querySelector(".modal-table-wrap").scrollTop = 0;
    box.querySelector("#cellRowsClose").focus();
}

function hsCloseCellRows() {
    const box = document.querySelector("#cellRows");
    box.hidden = true;
    box.querySelectorAll("thead, tbody, tfoot").forEach(part => { part.innerHTML = ""; });
    const focused = gridApi.getFocusedCell();
    if (focused) gridApi.setFocusedCell(focused.rowIndex, focused.column.getColId()); // the arrow keys go on from there
}

document.addEventListener("DOMContentLoaded", () => {
    const box = document.querySelector("#cellRows");
    box.querySelector("#cellRowsClose").addEventListener("click", hsCloseCellRows);
    box.addEventListener("mousedown", event => { if (event.target === box) hsCloseCellRows(); });
    box.addEventListener("keydown", event => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        hsCloseCellRows();
    });
});
