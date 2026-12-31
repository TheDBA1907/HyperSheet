// Filter and group on the Workbench: they change only what is seen. The rows of the sheet, their order and
// their addresses (A2, B7) stay, and clearing both gives the sheet back as it was.
//
// While a filter or a group is on, the grid holds only the lines on screen: the header, the rows that pass,
// the group lines, and everything under the table. The whole sheet is in hsSheetView.rows. So there are two
// row numbers: the line on screen (AG Grid's rowIndex; selection and focus use it) and the row of the sheet
// (formulas, formats, Ctrl+Z use it). hsRowOf / hsRowOfNode / hsShownRow go from one to the other. With
// nothing on they are the same, and nothing here is in the way.
//
// As in Excel, a row is not hidden while it is edited: Reapply does that. Loaded before hypersheet.js.

const HS_FILTER_LIST = 1000;   // values listed at most; the search finds the others
const HS_FILTER_OPS = { gt: "greater than", lt: "less than", between: "between", eq: "equal to" };

// filters: column -> { keep: Set of shown texts } or { op, v, v2 }; closed: names of the closed groups
function hsEmptyView() {
    return { filters: {}, group: null, closed: new Set(), widths: {},
        rows: null, at: null, place: null, hidden: new Set(), groups: [], fields: [], head: 0, last: -1 };
}
let hsSheetView = hsEmptyView();

const hsViewOn = () => Boolean(hsSheetView.group || Object.keys(hsSheetView.filters).length);
const hsViewLive = () => Boolean(hsSheetView.rows && !window.hsPivotMode);
// what a sheet remembers while another one is on screen
const hsViewSpec = () => (({ filters, group, closed }) => ({ filters, group, closed }))(hsSheetView);

// ---------------------------------------------------------------------- line on screen <-> row of the sheet

// -1: a group line, which is no row of the sheet
function hsRowOfNode(node) {
    return hsViewLive() ? hsSheetView.at.get(node.data) ?? -1 : node.rowIndex;
}

function hsRowOf(line) {
    if (!hsViewLive()) return line;
    const node = gridApi.getDisplayedRowAtIndex(line);
    return node ? hsRowOfNode(node) : -1;
}

// The rows a selected line stands for when it is formatted: a closed group is formatted with its rows
function hsRowsUnder(line) {
    if (!hsViewLive()) return [line];
    const node = gridApi.getDisplayedRowAtIndex(line), group = node && node.data._group;
    if (!group) return node ? [hsRowOfNode(node)] : [];
    return hsSheetView.closed.has(group.key) ? group.rows.map(row => hsSheetView.at.get(row)) : [];
}

function hsSheetData(row) {
    if (hsViewLive()) return hsSheetView.rows[row];
    const node = gridApi.getDisplayedRowAtIndex(row);
    return node ? node.data : undefined;
}

// The line of a row, -1 when it is hidden
function hsShownRow(row) {
    return hsViewLive() ? hsSheetView.place.get(hsSheetView.rows[row]) ?? -1 : row;
}

function hsEachSheetRow(work) {
    if (hsViewLive()) hsSheetView.rows.forEach(work);
    else gridApi.forEachNode(node => work(node.data, node.rowIndex));
}

const hsSheetRowCount = () => (hsViewLive() ? hsSheetView.rows.length : gridApi.getDisplayedRowCount());

// Empty rows at the end of the sheet
function hsGrowSheet(count) {
    const rows = createEmptyRows(count);
    if (hsViewLive()) {
        const { rows: all, at, place } = hsSheetView;
        rows.forEach(row => { at.set(row, all.length); place.set(row, place.size); all.push(row); });
    }
    gridApi.applyTransaction({ add: rows });
}

function hsGroupClass(params) {
    const group = params.data && params.data._group;
    return !group ? "" : group.field === params.colDef.field ? "hs-group-line hs-group-name" : "hs-group-line";
}

const hsSheetEditable = params => !(params.data && params.data._group);

// The rows a pasted table goes into, one for each of its lines; or a text that says why not. It never
// touches a hidden row, and is not cut in two when there are fewer rows on screen.
function hsPasteRows(line, count) {
    const first = hsRowOf(line);
    if (!hsViewLive()) return Array.from({ length: count }, (_, i) => first + i);
    if (first < 0) return "Nothing pasted: a group line is not a row of the sheet. Click a cell in a row.";
    const { last } = hsSheetView, rows = [];
    if (first > last) return Array.from({ length: count }, (_, i) => first + i);
    for (let at = line; rows.length < count; at++) {
        const node = gridApi.getDisplayedRowAtIndex(at), row = node ? hsRowOfNode(node) : last + 1;
        if (row > last) {
            return `Nothing pasted: the table has ${count} rows and only ${rows.length} are shown from this cell to the end. Clear the filter and the grouping, then paste.`;
        }
        if (row >= 0) rows.push(row);
    }
    return rows;
}

// " · 12 hidden rows were not changed", for the lines first..last on screen
function hsHiddenNote(first, last) {
    if (!hsViewLive()) return "";
    let low = Infinity, high = -1, shown = 0, closed = 0;
    for (let line = first; line <= last; line++) {
        const node = gridApi.getDisplayedRowAtIndex(line);
        if (!node) break;
        const row = hsRowOfNode(node), group = node.data._group;
        if (group) closed += hsSheetView.closed.has(group.key) ? group.rows.length : 0;
        else { low = Math.min(low, row); high = Math.max(high, row); shown += 1; }
    }
    const count = hsSheetView.group ? closed : shown ? high - low + 1 - shown : 0;
    return count ? ` · ${count.toLocaleString("tr-TR")} hidden row${count > 1 ? "s were" : " was"} not changed` : "";
}

// ---------------------------------------------------------------------- what is hidden, what is grouped

// Where the table is: head = the row with the column names, last = its last row, fields = columns in use.
// Titles above the table have fewer cells than the names do.
function hsViewTable(rows) {
    const fields = new Set(), filled = [];
    let last = -1;
    rows.forEach((row, i) => {
        let count = 0;
        for (const field in row) {
            const value = row[field];
            if (value === "" || value === null || value === undefined || String(value).trim() === "") continue;
            count += 1;
            fields.add(field);
        }
        if (count) last = i;
        filled.push(count);
    });
    const first = Math.max(0, filled.findIndex(Boolean));
    const most = Math.max(...filled.slice(first, first + 30), 0);
    return { head: first + Math.max(0, filled.slice(first).findIndex(count => count * 2 >= most)), last, fields: [...fields] };
}

// The text a cell shows; for a formula its result
function hsViewText(rows, row, field) {
    const value = rows[row][field];
    if (value === "" || value === null || value === undefined) return "";
    return String(window.hsSheetFormat({ value, colDef: { field }, node: { rowIndex: row, data: rows[row] } }) ?? "").trim();
}

function hsFilterPasses(filter, rows, row, field) {
    if (filter.keep) return filter.keep.has(hsViewText(rows, row, field));
    const found = window.hsSheetResult(row, field), n = found && found.n;
    if (typeof n !== "number") return false;
    const { op, v, v2 } = filter;
    return op === "gt" ? n > v : op === "lt" ? n < v : op === "eq" ? Math.abs(n - v) < 1e-9
        : n >= Math.min(v, v2) && n <= Math.max(v, v2);
}

function hsViewIndex() {
    hsSheetView.at = new Map(hsSheetView.rows.map((row, i) => [row, i]));
}

function hsViewCompute() {
    const v = hsSheetView, rows = v.rows;
    hsViewIndex();
    Object.assign(v, hsViewTable(rows), { hidden: new Set(), groups: [] });
    const filters = Object.entries(v.filters), groups = new Map();
    for (let i = v.head + 1; i <= v.last; i++) {
        if (!filters.every(([field, filter]) => hsFilterPasses(filter, rows, i, field))) {
            v.hidden.add(rows[i]);
        } else if (v.group) {
            const key = hsViewText(rows, i, v.group);
            if (!groups.has(key)) groups.set(key, []);
            groups.get(key).push(rows[i]);
        }
    }
    v.groups = [...groups].map(([key, own]) => ({ [v.group]: key || "(Blanks)", _group: { key, rows: own, field: v.group, codes: {} } }));
}

// Subtotals of the number columns. Not for years and codes (by the column's name) and not for percentages:
// their sum means nothing. Called again after every change (hsSheetRecalc).
function hsViewTotals() {
    const v = hsSheetView;
    if (!hsViewLive() || !v.group) return;
    v.fields.filter(field => field !== v.group).forEach(field => {
        let filled = 0, numbers = 0, percent = HS_CODE_NAME.test(hsViewText(v.rows, v.head, field));
        const totals = percent ? [] : v.groups.map(({ _group }) => {
            let sum = null, error = null;
            _group.codes[field] = null;
            _group.rows.forEach(data => {
                const raw = data[field];
                if (percent || raw === "" || raw === null || raw === undefined) return;
                const row = v.at.get(data), code = window.hsBlankNumberOf(row, field);
                filled += 1;
                if (String(raw).includes("%") || (code && code.startsWith("pct"))) percent = true;
                const found = window.hsSheetResult(row, field);
                if (!found) return;
                numbers += 1;
                _group.codes[field] = _group.codes[field] || code;
                if (found.error) error = error || found.error; else sum += found.n;
            });
            return error || (sum === null ? "" : Number(sum.toPrecision(15)));
        });
        const show = !percent && numbers * 2 > filled;
        v.groups.forEach((group, i) => { group[field] = show ? totals[i] : ""; });
    });
    hsFitGroups();
}

// Columns grow for the group lines: 51.852.780 cut to 51.852.78 would be read as another number.
// widths: what they were, for the way back (hsGroupBy).
function hsFitGroups() {
    const v = hsSheetView, cell = document.querySelector('#hypersheet-grid .ag-cell[col-id^="col_"]');
    if (!cell || !v.groups.length) return;
    const pen = document.createElement("canvas").getContext("2d"), style = getComputedStyle(cell);
    pen.font = `700 ${style.fontSize} ${style.fontFamily}`;
    const wider = v.fields.map(field => {
        const texts = v.groups.map(data => String(window.hsSheetFormat({ value: data[field], colDef: { field }, node: { data } }) ?? ""));
        const longest = Math.max(...texts.map(text => text.length)), column = gridApi.getColumn(field);
        const width = Math.max(...texts.filter(text => text.length > longest - 3).map(text => pen.measureText(text).width));
        const now = Math.min(Math.ceil(width) + 12, 400), was = column.getActualWidth();
        if (now <= was) return null;
        v.widths[field] = { was: (v.widths[field] || { was }).was, now };
        return { key: field, newWidth: now };
    }).filter(Boolean);
    if (wider.length) gridApi.setColumnWidths(wider);
}

// ---------------------------------------------------------------------- on screen

function hsViewDraw(keepScroll) {
    const v = hsSheetView;
    const focused = gridApi.getFocusedCell();
    const data = focused && (gridApi.getDisplayedRowAtIndex(focused.rowIndex) || {}).data;
    let lines = v.rows;
    if (hsViewOn()) {
        const table = v.group
            ? v.groups.flatMap(group => (v.closed.has(group._group.key) ? [group] : [group, ...group._group.rows]))
            : v.rows.slice(v.head + 1, v.last + 1).filter(row => !v.hidden.has(row));
        lines = [...v.rows.slice(0, v.head + 1), ...table, ...v.rows.slice(v.last + 1)];
    }
    v.place = new Map(lines.map((row, i) => [row, i]));
    hsViewTotals();
    const place = v.place;
    if (!hsViewOn()) v.rows = null;
    const area = document.querySelector("#hypersheet-grid .ag-grid-viewport, #hypersheet-grid .ag-body-viewport");
    const top = area ? area.scrollTop : 0;
    gridApi.setGridOption("rowData", lines);
    if (keepScroll && area) area.scrollTop = top;
    // the same cell stays selected; when it is hidden, the first line is
    if (focused && focused.column) {
        const rowIndex = place.get(data) ?? 0, columnId = focused.column.getColId();
        selectionStartCell = { rowIndex, columnId };
        selectionEndCell = { rowIndex, columnId };
        gridApi.setFocusedCell(rowIndex, columnId);
    } else {
        selectionStartCell = selectionEndCell = null;
    }
    gridApi.refreshCells({ force: true });
    hsViewStrip();
}

// The rows of a Workbench sheet that comes on screen (hsShowBlankGrid)
function hsViewShow(rows) {
    window.hsSheetForget();
    hsSheetView.rows = null;
    if (window.hsView !== "workbench" || !hsViewOn()) {
        gridApi.setGridOption("rowData", rows);
        hsViewStrip();
        return;
    }
    hsSheetView.rows = rows;
    hsViewCompute();
    hsViewDraw(false);
}

// A filter or the group changed, or Reapply
function hsViewApply() {
    gridApi.stopEditing();
    window.hsSheetForget();
    const v = hsSheetView;
    if (!v.rows) {
        const rows = [];
        gridApi.forEachNode(node => rows.push(node.data));
        v.rows = rows;
    }
    hsViewCompute();
    hsViewDraw(false);
    gridApi.refreshHeader();
}

function hsGroupBy(field) {
    const v = hsSheetView;
    // back to the widths before the group lines, unless the user changed them
    const back = Object.entries(v.widths).filter(([key, { now }]) => gridApi.getColumn(key).getActualWidth() === now);
    if (back.length) gridApi.setColumnWidths(back.map(([key, { was }]) => ({ key, newWidth: was })));
    v.widths = {};
    v.group = field;
    v.closed = new Set();
    hsViewApply();
}

function hsClearFilters() {
    hsSheetView.filters = {};
    hsViewApply();
}

function hsViewToggleGroup(key) {
    const { closed } = hsSheetView;
    if (!closed.delete(key)) closed.add(key);
    gridApi.stopEditing();
    hsViewDraw(true);
}

function hsViewToggleAll(open) {
    hsSheetView.closed = new Set(open ? [] : hsSheetView.groups.map(group => group._group.key));
    gridApi.stopEditing();
    hsViewDraw(false);
}

const hsColumnName = field => (hsSheetView.rows && hsViewText(hsSheetView.rows, hsSheetView.head, field)) || getExcelColumnName(Number(field.slice(4)));

// What is on, above the sheet, with the way back
function hsViewStrip() {
    const box = document.querySelector("#benchView"), v = hsSheetView, on = hsViewLive() && hsViewOn();
    document.querySelector("#benchBar .bench-text").hidden = on;
    box.hidden = !on;
    if (!on) return;
    const count = n => n.toLocaleString("tr-TR"), all = v.last - v.head, names = Object.keys(v.filters).map(hsColumnName);
    const text = [];
    if (names.length) text.push(`Filter: <b>${names.map(escapeHtml).join(", ")}</b> · ${count(all - v.hidden.size)} of ${count(all)} rows`);
    if (v.group) text.push(`Grouped by <b>${escapeHtml(hsColumnName(v.group))}</b> · ${count(v.groups.length)} group${v.groups.length === 1 ? "" : "s"}`);
    const button = (action, name, title) => `<button type="button" class="btn" data-view-action="${action}" title="${title}">${name}</button>`;
    box.innerHTML = `<span>${text.join(" · ")}</span>`
        + (v.group ? button("open", "Open all groups", "Show the rows of every group") + button("close", "Close all groups", "Show only the group lines") : "")
        + button("apply", "Reapply", "Look at the rows again after you changed something")
        + (names.length ? button("filter", "Clear filter", "Show all rows again") : "")
        + (v.group ? button("group", "Clear grouping", "Put the rows back in their own order") : "");
}

// ---------------------------------------------------------------------- rows and columns come and go

function hsViewInsertRows(line, count) {
    const v = hsSheetView, at = hsRowOf(line);
    if (v.group) return "Not inserted: clear the grouping first. Then you see where the new row goes.";
    v.rows.splice(at, 0, ...createEmptyRows(count));
    window.hsMoveBlankFormats(row => (row >= at ? row + count : row));
    if (at <= v.head) v.head += count;
    if (at <= v.last) v.last += count;
    hsViewIndex();
    window.hsSheetForget();
    hsViewDraw(true);
    return null;
}

// Only the rows on screen. Gives back how many.
function hsViewDeleteRows(first, last) {
    const v = hsSheetView, doomed = new Set();
    for (let line = first; line <= last; line++) {
        const row = hsRowOf(line);
        if (row >= 0) doomed.add(v.rows[row]);
    }
    if (!doomed.size) return 0;
    const to = [];
    let next = 0;
    v.rows.forEach(row => to.push(doomed.has(row) ? null : next++));
    const headGone = to[v.head] === null;
    window.hsMoveBlankFormats(row => (row < to.length ? to[row] : row));
    v.last -= v.rows.slice(0, v.last + 1).filter(row => doomed.has(row)).length;
    v.head -= v.rows.slice(0, v.head).filter(row => doomed.has(row)).length;
    v.rows = v.rows.filter(row => !doomed.has(row));
    if (headGone) {
        hsViewApply();
        return doomed.size;
    }
    v.groups.forEach(group => { group._group.rows = group._group.rows.filter(row => !doomed.has(row)); });
    v.groups = v.groups.filter(group => group._group.rows.length);
    hsViewIndex();
    window.hsSheetForget();
    hsViewDraw(true);
    return doomed.size;
}

// The cells moved to other columns: the filter and the group move along. to(field): the new column, or null
function hsViewMoveColumns(to) {
    if (!hsViewOn()) return;
    const v = hsSheetView;
    v.filters = Object.fromEntries(Object.entries(v.filters).map(([field, filter]) => [to(field), filter]).filter(([field]) => field));
    v.group = v.group && to(v.group);
    v.widths = {};
    hsViewApply();
}

// ---------------------------------------------------------------------- the box under a column's arrow

// Numbers, dates, month names and "Ürün 2" in their own order, else by the alphabet; blanks last
function hsSortedTexts(texts) {
    const some = texts.filter(Boolean), blank = texts.filter(text => !text);
    let order = null;
    if (some.every(text => window.hsParseNumber(text) !== null)) order = window.hsParseNumber;
    for (const read of order || some.length > 5000 ? [] : HS_READERS) {
        const first = some.length && read(some[0]);
        if (first && some.every(text => { const item = read(text); return item && item.key === first.key; })) {
            order = text => read(text).at;
            break;
        }
    }
    if (order) {
        const at = new Map(some.map(text => [text, order(text)]));
        some.sort((a, b) => at.get(a) - at.get(b));
    } else {
        some.sort(new Intl.Collator("tr-TR", { numeric: true }).compare);
    }
    return [...some, ...blank];
}

let hsFilterBox = null;

function hsCloseFilter() {
    if (!hsFilterBox) return;
    hsFilterBox.remove();
    hsFilterBox = null;
    document.removeEventListener("mousedown", hsFilterOutside, true);
}

function hsFilterOutside(event) {
    if (hsFilterBox && !hsFilterBox.contains(event.target)) hsCloseFilter();
}

function hsOpenFilter(field) {
    hsCloseFilter();
    gridApi.stopEditing();
    const v = hsSheetView;
    let rows = v.rows;
    if (!rows) {
        rows = [];
        gridApi.forEachNode(node => rows.push(node.data));
    }
    window.hsSheetForget();
    const { head, last } = hsViewTable(rows);
    if (last <= head) {
        hsShowMessage("Nothing to filter yet: type or paste a table first, with the column names in its first row.", true);
        return;
    }
    const others = Object.entries(v.filters).filter(([name]) => name !== field), counts = new Map();
    let numbers = 0, filled = 0, sample = head + 1;
    for (let i = head + 1; i <= last; i++) {
        if (!others.every(([name, filter]) => hsFilterPasses(filter, rows, i, name))) continue;
        const text = hsViewText(rows, i, field);
        counts.set(text, (counts.get(text) || 0) + 1);
        if (!text) continue;
        filled += 1;
        const found = window.hsSheetResult(i, field);
        if (found && !found.error) { numbers += 1; sample = i; }
    }
    const texts = hsSortedTexts([...counts.keys()]), now = v.filters[field] || {};
    const name = hsViewText(rows, head, field) || getExcelColumnName(Number(field.slice(4)));
    let checked = new Set(now.keep ? texts.filter(text => now.keep.has(text)) : texts), shown = texts;

    const box = hsFilterBox = document.createElement("div");
    box.className = "hs-filter";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", `Filter ${name}`);
    const options = Object.entries(HS_FILTER_OPS).map(([op, label]) => `<option value="${op}"${now.op === op ? " selected" : ""}>${label}</option>`).join("");
    const typed = n => (n === undefined || n === null ? "" : String(n).replace(".", ","));
    box.innerHTML = `
        <div class="hs-filter-title"><b>${escapeHtml(name)}</b> · rows ${(head + 2).toLocaleString("tr-TR")} to ${(last + 1).toLocaleString("tr-TR")}</div>
        <button type="button" class="btn" data-do="group">${v.group === field ? "Clear grouping" : "Group by this column"}</button>
        ${numbers * 2 > filled ? `<div class="hs-filter-number"><select aria-label="Number filter"><option value="">Number is…</option>${options}</select>
            <input type="text" aria-label="Number" value="${typed(now.v)}"><span>and</span><input type="text" aria-label="Second number" value="${typed(now.v2)}"></div>` : ""}
        <div class="hs-filter-values">
            <input type="search" placeholder="Search" aria-label="Search the values">
            <label><input type="checkbox" data-all> <span>(Select all)</span></label>
            <div class="hs-filter-list"></div>
            <p class="hs-filter-note"></p>
        </div>
        <p class="import-error"></p>
        <div class="hs-filter-actions">
            <button type="button" class="btn" data-do="clear"${v.filters[field] ? "" : " disabled"}>Clear filter</button>
            <button type="button" class="btn" data-do="cancel">Cancel</button>
            <button type="button" class="btn primary" data-do="ok">OK</button>
        </div>`;
    document.body.appendChild(box);
    const find = selector => box.querySelector(selector);
    const list = find(".hs-filter-list"), all = find("[data-all]"), search = find("[type=search]"), op = find("select");
    const marks = () => {
        const on = shown.filter(text => checked.has(text)).length;
        all.checked = on > 0 && on === shown.length;
        all.indeterminate = on > 0 && on < shown.length;
        find("[data-do=ok]").disabled = !(op && op.value) && !on;
    };
    const draw = () => {
        list.innerHTML = shown.slice(0, HS_FILTER_LIST).map((text, i) => `<label><input type="checkbox" data-at="${i}"${checked.has(text) ? " checked" : ""}> <span>${escapeHtml(text || "(Blanks)")}</span><small>${counts.get(text).toLocaleString("tr-TR")}</small></label>`).join("");
        find(".hs-filter-note").textContent = !shown.length ? "No value has this text."
            : shown.length > HS_FILTER_LIST ? `The first ${HS_FILTER_LIST.toLocaleString("tr-TR")} of ${shown.length.toLocaleString("tr-TR")} values. Search to find the others.` : "";
        marks();
    };
    const byNumber = () => {
        if (!op) return;
        const inputs = box.querySelectorAll(".hs-filter-number input");
        inputs[0].hidden = !op.value;
        inputs[1].hidden = find(".hs-filter-number span").hidden = op.value !== "between";
        find(".hs-filter-values").hidden = Boolean(op.value);
        marks();
    };
    const apply = () => {
        if (find("[data-do=ok]").disabled) return;
        if (op && op.value) {
            const [a, b] = [...box.querySelectorAll(".hs-filter-number input")].map(input => window.hsParseNumberLike(input.value, sample, field));
            if (a === null || (op.value === "between" && b === null)) {
                find(".import-error").textContent = "Write a number (for example 1.000 or 0,4).";
                return;
            }
            v.filters[field] = { op: op.value, v: a, ...(op.value === "between" && { v2: b }) };
        } else {
            const keep = new Set(shown.filter(text => checked.has(text)));
            if (keep.size === texts.length) delete v.filters[field]; else v.filters[field] = { keep };
        }
        hsCloseFilter();
        hsViewApply();
    };
    list.addEventListener("change", event => {
        const text = shown[Number(event.target.dataset.at)];
        if (event.target.checked) checked.add(text); else checked.delete(text);
        marks();
    });
    all.addEventListener("change", () => {
        checked = new Set(all.checked ? shown : []);
        draw();
    });
    search.addEventListener("input", () => {   // as in Excel: what is found is what OK keeps
        const wanted = search.value.trim().toLocaleLowerCase("tr-TR");
        shown = texts.filter(text => (text || "(Blanks)").toLocaleLowerCase("tr-TR").includes(wanted));
        checked = new Set(wanted || !now.keep ? shown : texts.filter(text => now.keep.has(text)));
        draw();
    });
    if (op) op.addEventListener("change", byNumber);
    box.addEventListener("keydown", event => {
        event.stopPropagation();
        if (event.key === "Escape") hsCloseFilter();
        if (event.key === "Enter" && !event.target.closest("button")) { event.preventDefault(); apply(); }
    });
    box.addEventListener("click", event => {
        const button = event.target.closest("[data-do]"), what = button && button.dataset.do;
        if (what === "ok") apply();
        else if (what === "cancel") hsCloseFilter();
        else if (what === "clear") { delete v.filters[field]; hsCloseFilter(); hsViewApply(); }
        else if (what === "group") { hsCloseFilter(); hsGroupBy(v.group === field ? null : field); }
    });
    draw();
    byNumber();
    const header = document.querySelector(`#hypersheet-grid .ag-header-cell[col-id="${field}"]`);
    const from = header ? header.getBoundingClientRect() : { left: 40, bottom: 200 }, size = box.getBoundingClientRect();
    box.style.left = `${Math.max(4, Math.min(from.left, window.innerWidth - size.width - 4))}px`;
    box.style.top = `${Math.max(4, Math.min(from.bottom, window.innerHeight - size.height - 4))}px`;
    document.addEventListener("mousedown", hsFilterOutside, true);
    search.focus();
}

// The column header on the Workbench: its letter and the arrow that opens the box
class HsSheetHeader {
    init(params) {
        this.gui = document.createElement("span");
        this.gui.className = "hs-head";
        this.refresh(params);
    }

    getGui() {
        return this.gui;
    }

    refresh(params) {
        const field = params.column.getColId(), on = hsSheetView.filters[field], grouped = hsSheetView.group === field;
        this.gui.innerHTML = '<span></span>';
        this.gui.firstChild.textContent = params.displayName;
        if (window.hsView !== "workbench" || window.hsPivotMode) return true;
        const button = document.createElement("button");
        button.type = "button";
        button.tabIndex = -1;
        button.className = `hs-head-filter${on || grouped ? " on" : ""}`;
        button.textContent = "▾";
        button.title = on ? "This column is filtered. Click to change it" : grouped ? "The rows are grouped by this column" : "Filter, or group by this column";
        button.setAttribute("aria-label", `Filter column ${params.displayName}`);
        ["pointerdown", "mousedown", "dblclick"].forEach(type => button.addEventListener(type, event => event.stopPropagation()));
        button.addEventListener("click", event => {   // not the click that selects the column
            event.stopPropagation();
            hsOpenFilter(field);
        });
        this.gui.appendChild(button);
        return true;
    }
}

function hsSetupSheetView() {
    document.querySelector("#benchView").addEventListener("click", event => {
        const button = event.target.closest("[data-view-action]"), what = button && button.dataset.viewAction;
        if (what === "open" || what === "close") hsViewToggleAll(what === "open");
        else if (what === "apply") hsViewApply();
        else if (what === "filter") hsClearFilters();
        else if (what === "group") hsGroupBy(null);
    });
    // a click on the name of a group opens or closes it
    document.querySelector("#hypersheet-grid").addEventListener("click", event => {
        const cell = !event.shiftKey && hsViewLive() && hsSheetView.group && event.target.closest(".ag-cell.hs-group-name");
        if (!cell) return;
        const node = gridApi.getDisplayedRowAtIndex(Number(cell.closest(".ag-row").getAttribute("row-index")));
        if (node && node.data._group) hsViewToggleGroup(node.data._group.key);
    });
}
