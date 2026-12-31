/*
 * HyperSheet pivot view.
 *
 * - Import Excel: preview -> user confirms column roles -> .hyper file
 * - Dimensions panel: drag dimensions to Rows / Columns / Filters
 * - Measures panel: choose which measures are shown
 * - Grid shows the pivot result (read-only for now)
 *
 * Uses the global `gridApi` created in hypersheet.js.
 */

const HS_API = "/api/v1/hyper";

const hsState = {
    file: null,          // current .hyper file name
    model: null,         // { dimensions: [{name, members}], measure_dimension }
    layout: null,        // { rows: [], columns: [], filterDims: [], filters: {dim: [members]} }
    history: [],         // previous layouts (undo)
    importSession: null, // preview response while the import dialog is open
    lastResult: null,    // last pivot response (headers are needed to write cells)
    writable: false,     // true when every pivot cell maps to exactly one stored cell
};

const hsNumber = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });

document.addEventListener("DOMContentLoaded", function () {
    hsSetupImport();
    hsSetupZones();
    document.querySelector("#undoLayoutButton").addEventListener("click", hsUndoLayout);
    if (typeof gridApi !== "undefined" && gridApi) {
        gridApi.addEventListener("cellValueChanged", hsOnCellValueChanged);
        gridApi.addEventListener("cellValueChanged", () => hsUpdateFormulaBar());
        gridApi.addEventListener("cellFocused", () => hsUpdateFormulaBar(true));
        gridApi.addEventListener("rowDataUpdated", () => hsUpdateFormulaBar(true));
        gridApi.addEventListener("cellEditingStopped", hsRefreshSoon);
    }
    hsSetupFormulaBar();
    hsSetupContextMenuClipboard();
    hsSetupAlignment();
    hsSetupSelectAll();
    hsSetupSaving();
    hsSetupExport();
    hsSetupMenus();
    // /?file=Name opens that file (used by Market Data → Copy to sheet)
    hsSetupMarketLinks();
    hsSetupWorkbench();
    hsSetupSheetView();
    hsSetupCalendar();
    hsSetupAddDimension();
    hsRenderDatePanelEmpty(HS_DATE_HINT_NONE);
    hsStartup();
});

// Page start: bring back workbooks kept while visiting Market Data, then make the sheet
// Market Data → Copy to sheet asked for (in this browser), then show the right workbook.
async function hsStartup() {
    if (window.location.search) {
        window.history.replaceState(null, "", window.location.pathname + window.location.hash);   // old /?file= links
    }
    let show = await hsRestoreStash();
    let copied = null;
    let request = null;
    try {
        request = JSON.parse(window.sessionStorage.getItem("hs-market-sheet") || "null");
        window.sessionStorage.removeItem("hs-market-sheet");
    } catch (error) {
        request = null;
    }
    if (request) {
        try {
            copied = await hsMarketToSheet(request);
            show = copied || show;
        } catch (error) {
            hsShowMessage(`Could not copy market data: ${error.message || error}`, true);
        }
    }
    await hsRestoreBench();
    // The URL says which tab was picked (#workbench or not); it is kept in step with the view.
    const wantBench = window.location.hash === "#workbench";
    await hsRefreshFileList(show || undefined);
    if (show && !(wantBench && !copied)) {
        await hsOpenFile(show);
        hsShowSaveStatus();
    } else if (show) {
        hsBench.lastFile = show;
    }
    if (!copied && wantBench) {
        hsShowWorkbench();
    }
    if (copied) {
        hsShowMessage(`Market data copied to "${copied}". It is only in this browser until you save it (Ctrl+S).`, false);
    }
}

async function hsMarketToSheet(request) {
    const wait = work => hsWait("Copying market data…", work);
    await wait(() => window.hsBackend.loadMarketQuotes(request.codes || []));
    const send = overwrite => wait(() => fetch("/api/v1/market/to-sheet", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...request, overwrite }),
    }));
    let response = await send(false);
    if (response.status === 409) {
        if (!confirm(`A workbook named "${request.name}" is already open. Replace it?`)) {
            hsShowMessage("", false);
            return null;
        }
        response = await send(true);
    }
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(body.detail || `HTTP ${response.status}`);
    }
    hsDisk.dirty.add(body.name);
    delete hsDisk.handles[body.name];
    return body.name;
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function hsEscape(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");
}

function hsIsWrite(url, options) {
    const method = (options && options.method) || "GET";
    return method !== "GET" && !url.includes("/pivot") && !url.endsWith("/rows") && !url.includes("/import/preview")
        && !url.endsWith("/story") && !url.includes("/import/xray") && !url.includes("/import/sql") && !url.includes("/import/workbench") && !url.includes("/untangle");
}

async function hsFetchJson(url, options, file = hsState.file) {
    const isWrite = hsIsWrite(url, options);
    if (isWrite) {
        hsSaveStarted(file);
    }
    let response;
    try {
        response = await fetch(url, options);
    } catch (error) {
        if (isWrite) {
            hsSaveFinished(false);
        }
        throw new Error("Cannot reach the HyperSheet server");
    }
    if (isWrite) {
        hsSaveFinished(response.ok);
    }
    let body = null;
    try {
        body = await response.json();
    } catch (error) {
        body = null;
    }
    if (!response.ok) {
        const detail = body && body.detail
            ? (typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail))
            : `HTTP ${response.status}`;
        throw new Error(detail);
    }
    return body;
}

function hsShowMessage(text, isError) {
    const box = document.querySelector("#hsMessage");
    box.textContent = text || "";
    box.classList.toggle("error", Boolean(isError));
    box.hidden = !text;
}

function hsCloneLayout(layout) {
    return JSON.parse(JSON.stringify(layout));
}

// ---------------------------------------------------------------------------
// Files
// ---------------------------------------------------------------------------

async function hsRefreshFileList(selectName) {
    const select = document.querySelector("#hyperFileSelect");
    let files = [];
    try {
        files = await hsFetchJson(`${HS_API}/files`);
    } catch (error) {
        hsShowMessage(`Could not list files: ${error.message}`, true);
    }
    hsState.files = files;
    const openNames = new Set(files.map(f => f.name));
    const recent = (await hsRecentList()).filter(r => !openNames.has(r.name));
    let html = '<option value="">Open existing workbook</option>';
    if (files.length) {
        html += '<optgroup label="Open">' +
            files.map(f => `<option value="${hsEscape(f.name)}">${hsEscape(f.name)}</option>`).join("") + "</optgroup>";
    }
    if (recent.length) {
        html += '<optgroup label="Recent on this computer">' +
            recent.map(r => `<option value="recent:${hsEscape(r.name)}">${hsEscape(r.fileName || r.name + ".hyper")}</option>`).join("") + "</optgroup>";
    }
    html += '<option value="open:">Open another file… (Ctrl+O)</option>';
    select.innerHTML = html;
    if (selectName) {
        select.value = selectName;
    }
    select.onchange = function () {
        const value = select.value;
        select.value = hsState.file || "";
        if (value.startsWith("recent:")) {
            hsOpenRecent(value.slice(7));
        } else if (value === "open:") {
            hsOpenFromDisk();
        } else if (value) {
            select.value = value;
            hsOpenFile(value);
        }
    };
}

async function hsOpenFile(name) {
    if (window.hsView === "workbench") {
        hsLeaveWorkbench();
    }
    gridApi.stopEditing(); // the number being typed belongs to the workbook on screen
    await hsWait("Opening…", () => hsOpenFileNow(name));
}

async function hsOpenFileNow(name) {
    try {
        const model = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(name)}/model`);
        hsState.file = name;
        hsState.model = model;
        hsState.history = [];
        hsState.layout = hsSanitizeLayout(model.layout, model) || hsDefaultLayout(model);
        window.hsPivotMode = true;
        document.querySelector("#pivotZones").hidden = false;
        document.querySelector("#hyperFileSelect").value = name;
        if (typeof setPageTitle === "function") {
            setPageTitle(name);
        }
        hsSave.failed = false;
        hsShowSaveStatus();
        document.querySelector("#exportExcelButton").disabled = false;
        hsRenderPanels();
        await hsRunPivot();
    } catch (error) {
        hsShowMessage(`Could not open file: ${error.message}`, true);
    }
}

// A saved layout may mention dimensions or items that no longer exist: keep the rest
function hsSanitizeLayout(layout, model) {
    if (!layout || typeof layout !== "object") {
        return null;
    }
    const members = {};
    model.dimensions.forEach(d => { members[d.name] = new Set(d.members); });
    (model.date_dimensions || []).forEach(dd => dd.levels.forEach(lv => { members[lv.name] = new Set(lv.members); }));
    const valid = name => Object.prototype.hasOwnProperty.call(members, name);
    const seen = new Set();
    const pick = list => (Array.isArray(list) ? list : []).filter(d => valid(d) && !seen.has(d) && seen.add(d));
    const clean = {
        rows: pick(layout.rows),
        columns: pick(layout.columns),
        filterDims: pick(layout.filterDims),
        filters: {},
    };
    for (const [dim, list] of Object.entries(layout.filters || {})) {
        if (!valid(dim) || !Array.isArray(list)) {
            continue;
        }
        const kept = list.filter(m => members[dim].has(m));
        if (kept.length) {
            clean.filters[dim] = kept;
        }
    }
    if (clean.rows.length === 0 && clean.columns.length === 0) {
        return null; // nothing usable left
    }
    return clean;
}

// First view of a new workbook (Make a Model, Import data, or a file without a saved view),
// chosen by Yuri on 9 Dec: the text dimensions on Rows, fewest members first (Şehir 6 > Müşteri 7),
// months on Columns. A dimension with more than HS_DEFAULT_MAX_ROW_MEMBERS members stays off
// Rows (it is added together; the status line says so). Nothing is hidden in Filters.
const HS_DEFAULT_MAX_ROW_MEMBERS = 50;

function hsDefaultLayout(model) {
    const measureDim = model.measure_dimension;
    const layout = { rows: [], columns: [], filterDims: [], filters: {} };
    const dateDims = model.date_dimensions || [];
    const dateNames = new Set(dateDims.map(d => d.name));
    const month = dateDims.map(d => (d.levels || []).find(lv => lv.level === "Month")).find(Boolean);
    layout.rows = model.dimensions
        .map((d, index) => ({ name: d.name, count: d.members.length, index }))
        .filter(d => d.name !== measureDim && !dateNames.has(d.name) && d.count <= HS_DEFAULT_MAX_ROW_MEMBERS)
        .sort((a, b) => a.count - b.count || a.index - b.index)
        .map(d => d.name);
    const measures = measureDim ? (model.dimensions.find(d => d.name === measureDim) || { members: [] }).members : [];
    if (month) {
        if (layout.rows.length === 0) {
            layout.rows.push(month.name);
        } else {
            layout.columns.push(month.name);
        }
        if (measureDim && measures.length === 1) {
            // one measure: shown in Filters (visible), so it is not "added together"
            layout.filterDims.push(measureDim);
            layout.filters[measureDim] = [measures[0]];
        } else if (measureDim) {
            layout.columns.unshift(measureDim); // several measures are never added together
        }
        return layout;
    }
    if (layout.rows.length === 0) {
        const others = model.dimensions.map(d => d.name).filter(n => n !== measureDim);
        if (others.length) layout.rows.push(others[0]);
    }
    if (measureDim) {
        (layout.rows.length ? layout.columns : layout.rows).push(measureDim);
    }
    return layout;
}

function hsMembers(dimName) {
    const dim = hsState.model.dimensions.find(d => d.name === dimName);
    if (dim) return dim.members;
    const level = hsDateLevel(dimName);
    return level ? level.members : [];
}

// Date hierarchy (Year > Half > Quarter > Month > Week > Date), worked out from a date column
function hsDateLevel(name) {
    for (const dd of (hsState.model && hsState.model.date_dimensions) || []) {
        const level = dd.levels.find(lv => lv.name === name);
        if (level) return { ...level, dimension: dd.name };
    }
    return null;
}

function hsIsDateLevelName(name) {
    const level = hsDateLevel(name);
    return Boolean(level) && level.level !== "Date";
}

function hsUsesDateLevel() {
    const l = hsState.layout;
    return [...l.rows, ...l.columns, ...l.filterDims].some(hsIsDateLevelName);
}

// ---------------------------------------------------------------------------
// Panels: dimensions, measures, zones
// ---------------------------------------------------------------------------

function hsRenderPanels() {
    hsRenderDatePanel();
    hsRenderDimensionList();
    hsRenderMeasureList();
    hsRenderZones();
    document.querySelector("#undoLayoutButton").disabled = hsState.history.length === 0;
}

function hsPlacement(dimName) {
    const l = hsState.layout;
    if (l.rows.includes(dimName)) return "rows";
    if (l.columns.includes(dimName)) return "columns";
    if (l.filterDims.includes(dimName)) return "filters";
    return null;
}

function hsRenderDimensionList() {
    const list = document.querySelector("#dimensionList");
    const dateDims = new Set((hsState.model.date_dimensions || []).map(dd => dd.name));
    const dims = hsState.model.dimensions.filter(d => !dateDims.has(d.name));   // dates: in the Date panel
    list.innerHTML = dims.map(d => {
        const placed = hsPlacement(d.name);
        return `<div class="dim-chip ${placed ? "placed" : ""}" draggable="true" data-dim="${hsEscape(d.name)}"
                     title="${placed ? "In " + placed : "Drag to Rows, Columns or Filters"}">
                    <span class="dim-name">${hsEscape(d.name)}</span>
                    <span class="dim-count">${d.members.length}</span>
                </div>`;
    }).join("") +
        '<button class="btn dim-add" type="button" id="dimAddOpen" title="Add a dimension, for example Bölge: Marmara, Ege, Akdeniz">+ Dimension</button>' +
        '<p class="hint">Drag a dimension onto Rows, Columns or Filters. Dimensions not placed are summed.</p>';
    list.querySelectorAll(".dim-chip").forEach(hsMakeDraggable);
    list.querySelector("#dimAddOpen").addEventListener("click", hsOpenAddDimension);
}

// + Dimension: a new dimension in an open workbook (Bölge, Senaryo …). The numbers already
// there go to the first member, or are copied to every member as a starting point.
function hsOpenAddDimension() {
    const modal = document.querySelector("#dimModal");
    modal.querySelector("#dimName").value = "";
    modal.querySelector("#dimMembers").value = "";
    modal.querySelector("#dimError").textContent = "";
    modal.querySelector('input[name="dimExisting"][value="first"]').checked = true;
    modal.hidden = false;
    modal.querySelector("#dimName").focus();
}

async function hsAddDimension() {
    const modal = document.querySelector("#dimModal");
    const name = modal.querySelector("#dimName").value.trim();
    const members = modal.querySelector("#dimMembers").value.split(/[\n;,]+/).map(m => m.trim()).filter(Boolean);
    const existing = modal.querySelector('input[name="dimExisting"]:checked').value;
    const error = modal.querySelector("#dimError");
    if (!name) { error.textContent = "Give the dimension a name, for example Bölge."; return; }
    if (!members.length) { error.textContent = "Write its items, one per line (Marmara, Ege, Akdeniz…)."; return; }
    try {
        await hsSaveLayoutNow();
        await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/dimensions`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, members, existing }),
        });
        modal.hidden = true;
        hsUndoForget(hsState.file); // the cells have other coordinates now
        await hsOpenFile(hsState.file);
        hsChangeLayout(layout => {
            if (!layout.columns.includes(name) && !layout.rows.includes(name)) layout.columns.unshift(name);
        });
        await hsRunPivot();   // let the table come first, then the message stays on screen
        hsShowSaveStatus();
        hsShowMessage(existing === "copy"
            ? `“${name}” added: ${members.length} items, each starting with a copy of the numbers. Formulas work in every item.`
            : `“${name}” added: ${members.length} items. The numbers you had are under “${members[0]}”; the others are empty to fill.`, false);
    } catch (e) {
        error.textContent = e.message;
    }
}

function hsSetupAddDimension() {
    const modal = document.querySelector("#dimModal");
    modal.querySelector("#dimSave").addEventListener("click", hsAddDimension);
    modal.querySelector("#dimCancel").addEventListener("click", () => { modal.hidden = true; });
    modal.addEventListener("keydown", e => {
        if (e.key === "Escape") modal.hidden = true;
        if (e.key === "Enter" && e.target.id === "dimName") { e.preventDefault(); modal.querySelector("#dimMembers").focus(); }
    });
}

// Built-in calendar (DimDate) 1990–2040: always shown; greyed until a workbook's data is on it
const hsCalendar = { info: null, loading: null };

function hsLoadCalendar() {
    if (!hsCalendar.loading) {
        hsCalendar.loading = hsFetchJson(`${HS_API}/calendar`)
            .then(info => { hsCalendar.info = info; return info; })
            .catch(() => null);
    }
    return hsCalendar.loading;
}

function hsCalendarCaption() {
    const info = hsCalendar.info;
    return info ? `Calendar ${info.start.slice(0, 4)}–${info.end.slice(0, 4)}` : "Calendar";
}

function hsRenderDatePanelEmpty(hint, candidates) {
    const panel = document.querySelector("#datePanel");
    if (!panel) return;
    const counts = {};
    ((hsCalendar.info && hsCalendar.info.levels) || []).forEach(lv => { counts[lv.level] = lv.count; });
    const bench = window.hsView === "workbench";
    if (bench) {
        hint = "Select a cell, open <b>Calendar…</b>, pick months, quarters or days, then <b>Fill right</b> or <b>Fill down</b>. After <b>Make a Model</b> the workbook is on the calendar by itself.";
    }
    panel.innerHTML = `<h3 class="date-title">Date
        ${bench ? '<button class="btn cal-open" type="button" id="calFillOpen" title="Fill cells with months, quarters or days">Calendar…</button>' : ""}</h3>
        <div class="date-source date-caption">${hsCalendarCaption()}</div>
        <div class="date-levels">
            ${["Year", "Half", "Quarter", "Month", "Week", "Date"].map((lv, i) =>
                `<div class="dim-chip date-chip disabled ${i ? "date-sub" : "date-top"}" title="Built-in calendar">
                    <span class="dim-name">${lv}</span>
                    <span class="dim-count">${counts[lv] !== undefined ? counts[lv].toLocaleString("tr-TR") : ""}</span>
                 </div>`).join("")}
        </div>
        ${(candidates || []).map(d => `<button class="btn date-link" type="button" data-link="${hsEscape(d)}"
            title="Turn the month names into dates (day 1 of each month) so this workbook can be grouped by Year, Half and Quarter">
            Link “${hsEscape(d)}” to calendar…</button>`).join("")}
        <p class="hint">${hint}</p>`;
    panel.querySelectorAll("[data-link]").forEach(btn => btn.addEventListener("click", () => hsLinkToCalendar(btn.dataset.link)));
    const fillOpen = panel.querySelector("#calFillOpen");
    if (fillOpen) fillOpen.addEventListener("click", hsOpenCalendarFill);
    if (!hsCalendar.info) {
        hsLoadCalendar().then(info => { if (info && panel.querySelector(".date-chip.disabled")) hsRenderDatePanel(); });
    }
}

async function hsLinkToCalendar(dimension) {
    const thisYear = new Date().getFullYear();
    const answer = prompt(`Which year are the months of “${dimension}” in?\n(Ocak becomes 1 January of that year, Şubat 1 February, …)`, String(thisYear));
    if (answer === null) return;
    const year = Number(String(answer).trim());
    if (!Number.isInteger(year)) {
        hsShowMessage("Write a year, for example 2026.", true);
        return;
    }
    try {
        await hsSaveLayoutNow();
        const body = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/dimensions/${encodeURIComponent(dimension)}/link-calendar`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ year }),
        });
        hsUndoForget(hsState.file); // the cells have other coordinates now
        await hsOpenFile(hsState.file);
        hsShowSaveStatus();
        hsShowMessage(`“${dimension}” is on the calendar: ${body.linked} months of ${year}. Drag Year, Half, Quarter or Month from Date.`, false);
    } catch (error) {
        hsShowMessage(`Could not link to the calendar: ${error.message}`, true);
    }
}

const HS_DATE_HINT_NONE = "Open or import a workbook with a date column (for example a sales list), or one with month names (Ocak … Aralık) to link to the calendar.";

function hsRenderDatePanel() {
    const panel = document.querySelector("#datePanel");
    const dateDims = (hsState.model && hsState.model.date_dimensions) || [];
    if (!dateDims.length) {
        const candidates = (hsState.model && hsState.model.calendar_candidates) || [];
        hsRenderDatePanelEmpty(!hsState.model ? HS_DATE_HINT_NONE
            : candidates.length ? "Months without a year cannot be added up by Quarter or Year. Link them to the calendar: pick the year once."
            : "This workbook has no date column. A file with dates (for example a sales list) can be grouped by Year, Half, Quarter, Month, Week and Date.",
            candidates);
        return;
    }
    panel.innerHTML = dateDims.map(dd => `
        <h3 class="date-title">Date
            <button class="btn cal-open" type="button" data-cal="${hsEscape(dd.name)}" title="Open the calendar: pick years, quarters, months or days">Calendar…</button></h3>
        <div class="date-source date-caption">from ${hsEscape(dd.name)}${dd.grain === "Month" ? " · monthly" : ""}</div>
        <div class="date-levels">
            ${dd.levels.map((lv, i) => {
                const placed = hsPlacement(lv.name);
                return `<div class="dim-chip date-chip ${i ? "date-sub" : "date-top"} ${placed ? "placed" : ""}" draggable="true" data-dim="${hsEscape(lv.name)}"
                             title="${placed ? "In " + placed : "Drag to Rows, Columns or Filters"}">
                            <span class="dim-name">${hsEscape(lv.level)}</span>
                            <span class="dim-count">${lv.members.length}</span>
                        </div>`;
            }).join("")}
        </div>`).join("") +
        `<p class="hint">Drag a level onto Rows, Columns or Filters.${dateDims.some(dd => dd.grain !== "Month") ? " Week is the ISO week (Monday first)." : ""} ${hsCalendarCaption()}.</p>`;
    panel.querySelectorAll(".dim-chip").forEach(hsMakeDraggable);
    panel.querySelectorAll("[data-cal]").forEach(btn => btn.addEventListener("click", () => hsOpenCalendar(btn.dataset.cal)));
    if (!hsCalendar.info) hsLoadCalendar().then(info => { if (info) hsRenderDatePanel(); });
}

// ---------------------------------------------------------------------------
// Calendar window: pick years, halves, quarters, months, weeks or days of a date dimension.
// Periods with data are bold and clickable; the pick goes to Filter, Rows or Columns.
// Labels are the same as the server's (app/storage/datelevels.py).
// ---------------------------------------------------------------------------

const HS_MONTHS_TR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
const HS_LEVEL_ORDER = ["Year", "Half", "Quarter", "Month", "Week", "Date"];
const hsCal = { mode: "pick", dim: null, grain: "Date", year: null, month: null, level: null, picked: new Set(), data: null, anchor: null };

function hsIsoWeek(d) {
    const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
    const day = t.getUTCDay() || 7;
    t.setUTCDate(t.getUTCDate() + 4 - day);
    const year = t.getUTCFullYear();
    const week = Math.ceil(((t - Date.UTC(year, 0, 1)) / 86400000 + 1) / 7);
    return [year, week];
}

function hsDateLabels(iso) {
    const d = new Date(iso + "T00:00:00Z");
    const y = d.getUTCFullYear(), m = d.getUTCMonth() + 1;
    const [wy, w] = hsIsoWeek(d);
    return {
        Year: String(y), Half: `${y} H${m <= 6 ? 1 : 2}`, Quarter: `${y} Q${Math.floor((m - 1) / 3) + 1}`,
        Month: `${HS_MONTHS_TR[m - 1]} ${y}`, Week: `${wy} W${String(w).padStart(2, "0")}`, Date: iso,
    };
}

function hsOpenCalendar(dimension) {
    const dd = ((hsState.model && hsState.model.date_dimensions) || []).find(x => x.name === dimension);
    if (!dd) return;
    const withData = new Set();
    const years = [];
    hsMembers(dimension).forEach(iso => {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return;
        Object.values(hsDateLabels(iso)).forEach(label => withData.add(label));
        years.push(Number(iso.slice(0, 4)));
    });
    hsCal.mode = "pick";
    hsCal.dim = dimension;
    hsCal.grain = dd.grain || "Date";
    hsCal.data = withData;
    hsCal.level = null;
    hsCal.picked = new Set();
    // start from what is already picked for this dimension, if anything
    for (const lv of HS_LEVEL_ORDER) {
        const name = lv === "Date" ? dimension : `${dimension} › ${lv}`;
        const already = hsState.layout.filters[name];
        if (already && already.length) {
            hsCal.level = lv;
            hsCal.picked = new Set(already);
            break;
        }
    }
    hsCal.year = years.length ? Math.max(...years) : new Date().getFullYear();
    hsCal.month = null;
    const info = hsCalendar.info;
    document.querySelector("#calRange").textContent = info ? `${info.start.slice(0, 4)}–${info.end.slice(0, 4)}` : "";
    document.querySelector("#calTitle").textContent = `Date · ${dimension}`;
    hsRenderCalendar();
    document.querySelector("#calModal").hidden = false;
}

function hsCalTile(level, label, text, extraClass) {
    const has = hsCal.mode === "fill" || hsCal.data.has(label);
    const sel = hsCal.level === level && hsCal.picked.has(label);
    return `<button type="button" class="cal-tile ${has ? "has" : ""} ${sel ? "sel" : ""} ${extraClass || ""}"
                data-level="${level}" data-label="${hsEscape(label)}" ${has ? "" : "disabled"}
                title="${hsEscape(label)}${has ? "" : " · no data"}">${hsEscape(text)}</button>`;
}

function hsRenderCalendar() {
    const y = hsCal.year;
    const info = hsCalendar.info;
    const minY = info ? Number(info.start.slice(0, 4)) : 1990, maxY = info ? Number(info.end.slice(0, 4)) : 2040;
    document.querySelector("#calYear").textContent = y;
    document.querySelector("#calPrev").disabled = y <= minY;
    document.querySelector("#calNext").disabled = y >= maxY;
    const short = HS_MONTHS_TR.map(m => m.slice(0, 3));
    const all = level => hsCal.mode === "fill" ? ` <button type="button" class="cal-all" data-all="${level}">all of ${y}</button>` : "";
    let html = `<div class="cal-label">Year</div><div class="cal-row">${hsCalTile("Year", String(y), String(y))}</div>
        <div class="cal-label">Half${all("Half")}</div><div class="cal-row">${[1, 2].map(h => hsCalTile("Half", `${y} H${h}`, `H${h}`)).join("")}</div>
        <div class="cal-label">Quarter${all("Quarter")}</div><div class="cal-row">${[1, 2, 3, 4].map(q => hsCalTile("Quarter", `${y} Q${q}`, `Q${q}`)).join("")}</div>
        <div class="cal-label">Month${all("Month")}</div>
        <div class="cal-row">${[0, 1, 2, 3, 4, 5].map(i => hsCalTile("Month", `${HS_MONTHS_TR[i]} ${y}`, short[i], hsCal.month === i ? "open" : "")).join("")}</div>
        <div class="cal-row">${[6, 7, 8, 9, 10, 11].map(i => hsCalTile("Month", `${HS_MONTHS_TR[i]} ${y}`, short[i], hsCal.month === i ? "open" : "")).join("")}</div>`;
    if (hsCal.grain !== "Month") {
        const m = hsCal.month === null ? hsCalFirstMonthWithData(y) : hsCal.month;
        hsCal.month = m;
        const first = new Date(Date.UTC(y, m, 1));
        const days = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
        const lead = (first.getUTCDay() || 7) - 1;
        let grid = `<span class="cal-wk"></span>${["Pt", "Sa", "Ça", "Pe", "Cu", "Ct", "Pz"].map(d => `<span class="cal-dow">${d}</span>`).join("")}`;
        let cells = Array(lead).fill(null).concat(Array.from({ length: days }, (_, i) => i + 1));
        while (cells.length % 7) cells.push(null);
        for (let r = 0; r < cells.length; r += 7) {
            const firstDay = cells.slice(r, r + 7).find(x => x !== null);
            const iso = `${y}-${String(m + 1).padStart(2, "0")}-${String(firstDay).padStart(2, "0")}`;
            const wk = hsDateLabels(iso).Week;
            grid += hsCalTile("Week", wk, wk.slice(5), "cal-wk-tile");
            grid += cells.slice(r, r + 7).map(day => day === null ? "<span></span>"
                : hsCalTile("Date", `${y}-${String(m + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`, String(day), "cal-day")).join("");
        }
        html += `<div class="cal-label">${HS_MONTHS_TR[m]} ${y} · Week / Date <span class="cal-hint">(click a month to see its days)</span></div>
            <div class="cal-days">${grid}</div>`;
    }
    const body = document.querySelector("#calBody");
    body.innerHTML = html;
    body.querySelectorAll(".cal-tile.has").forEach(tile => tile.addEventListener("click", () => {
        const { level, label } = tile.dataset;
        if (level === "Month") hsCal.month = HS_MONTHS_TR.indexOf(label.split(" ")[0]);
        if (hsCal.level !== level) {
            hsCal.level = level;
            hsCal.picked = new Set();
        }
        if (hsCal.picked.has(label)) hsCal.picked.delete(label); else hsCal.picked.add(label);
        if (!hsCal.picked.size) hsCal.level = null;
        hsRenderCalendar();
    }));
    body.querySelectorAll("[data-all]").forEach(btn => btn.addEventListener("click", () => {
        const level = btn.dataset.all;
        const labels = level === "Half" ? [1, 2].map(h => `${y} H${h}`)
            : level === "Quarter" ? [1, 2, 3, 4].map(q => `${y} Q${q}`)
            : HS_MONTHS_TR.map(m => `${m} ${y}`);
        if (hsCal.level !== level) { hsCal.level = level; hsCal.picked = new Set(); }
        labels.forEach(l => hsCal.picked.add(l));
        hsRenderCalendar();
    }));
    const fill = hsCal.mode === "fill";
    const sel = document.querySelector("#calSelection");
    const picked = hsCalSorted();
    sel.innerHTML = picked.length
        ? `Picked (${hsCal.level}, ${picked.length}): <b>${hsEscape(hsCalText(picked[0]))}${picked.length > 1 ? " … " + hsEscape(hsCalText(picked[picked.length - 1])) : ""}</b>` + (fill ? hsCalFillHint() : "")
        : fill ? "Pick periods (any year), then fill the selected cell." : "Click periods with data (bold). Click again to unselect.";
    document.querySelectorAll("[data-cal-to]").forEach(b => { b.hidden = fill; b.disabled = !picked.length; });
    document.querySelectorAll("[data-cal-fill]").forEach(b => { b.hidden = !fill; b.disabled = !picked.length; });
}

// Order of picked periods (they may span years) and the text written into a cell
function hsCalKey(label) {
    let m;
    if ((m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(label))) return Number(m[1] + m[2] + m[3]);
    if ((m = /^(\d{4}) [HQW](\d+)$/.exec(label))) return Number(m[1]) * 100 + Number(m[2]);
    if ((m = /^(\S+) (\d{4})$/.exec(label))) return Number(m[2]) * 100 + HS_MONTHS_TR.indexOf(m[1]) + 1;
    return Number(label) || 0;
}

function hsCalSorted() {
    return [...hsCal.picked].sort((a, b) => hsCalKey(a) - hsCalKey(b));
}

function hsCalText(label) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(label);
    return m ? `${m[3]}.${m[2]}.${m[1]}` : label;   // days as 02.01.2026 (read back as dates)
}

function hsOpenCalendarFill() {
    hsCal.mode = "fill";
    hsCal.anchor = gridApi.getFocusedCell();
    const area = getPasteFillBounds("");   // more than one cell selected: start at its corner, fill all of it
    hsCal.selected = area && { right: area.lastColumn - area.firstColumn + 1, down: area.lastRow - area.firstRow + 1 };
    if (area) hsCal.anchor = { rowIndex: area.firstRow, column: area.displayedColumns[area.firstColumn] };
    hsCal.dim = null;
    hsCal.grain = "Date";
    hsCal.data = new Set();
    hsCal.level = null;
    hsCal.picked = new Set();
    hsCal.year = new Date().getFullYear();
    hsCal.month = new Date().getMonth();
    const info = hsCalendar.info;
    document.querySelector("#calRange").textContent = info ? `${info.start.slice(0, 4)}–${info.end.slice(0, 4)}` : "";
    const anchor = hsCal.anchor;
    const cell = anchor ? `${anchor.column.getColDef().headerName || ""}${hsRowOf(anchor.rowIndex) + 1}` : "A1";
    document.querySelector("#calTitle").textContent = `Calendar · fill from ${cell}`;
    hsRenderCalendar();
    document.querySelector("#calModal").hidden = false;
}

// What Fill right / Fill down writes. Picks that follow each other go on over the selected cells;
// one pick with one selected cell goes on to the end of its year (a day: of its month; a year: 5 years).
function hsCalFillValues(direction) {
    const picked = hsCalSorted().map(hsCalText);
    const next = picked.length ? hsTextSeries(picked) : null;
    if (!next) return picked;
    const selected = hsCal.selected ? hsCal.selected[direction] : 1;
    let count = Math.max(picked.length, selected);
    if (count === 1) {
        const label = hsCalSorted()[0], year = /\d{4}/.exec(label)[0];
        const same = hsCal.level === "Date" ? text => text.slice(3) === picked[0].slice(3) : text => text.includes(year);
        if (hsCal.level === "Year") count = 5;
        else while (same(next(count))) count += 1;
    }
    return Array.from({ length: count }, (_, i) => picked[i] ?? next(i));
}

function hsCalFillHint() {
    const [right, down] = ["right", "down"].map(d => { const v = hsCalFillValues(d); return `${v.length} cells, to ${hsEscape(v[v.length - 1])}`; });
    return right === down ? ` · fills ${down}` : ` · Fill right: ${right} · Fill down: ${down}`;
}

function hsCalendarFill(direction) {
    const values = hsCalFillValues(direction);
    if (!values.length) return;
    const fields = hsBenchFields();
    const anchor = hsCal.anchor;
    const row0 = anchor ? anchor.rowIndex : 0;
    const col0 = anchor ? Math.max(0, fields.indexOf(anchor.column.getColId())) : 0;
    // a group line on screen is no place to write
    const lines = [];
    for (let line = row0; lines.length < values.length && gridApi.getDisplayedRowAtIndex(line); line++) if (hsRowOf(line) >= 0) lines.push(line);
    const targets = values.map((_, i) => direction === "right" ? [lines[0] ?? -1, col0 + i] : [lines[i] ?? -1, col0]);
    if (targets.some(([r, c]) => c >= fields.length || !gridApi.getDisplayedRowAtIndex(r))) {
        hsShowMessage("Not enough room in the sheet for that many periods from this cell.", true);
        return;
    }
    const filled = targets.filter(([r, c]) => String(gridApi.getDisplayedRowAtIndex(r).data[fields[c]] ?? "").trim() !== "");
    if (filled.length && !confirm(`${filled.length} of these cells already have something in them. Write over them?`)) {
        return;
    }
    hsUndoGroup(() => targets.forEach(([r, c], i) => gridApi.getDisplayedRowAtIndex(r).setDataValue(fields[c], values[i])));
    document.querySelector("#calModal").hidden = true;
    const last = targets[targets.length - 1];
    gridApi.setFocusedCell(last[0], fields[last[1]]);
    hsShowMessage(`Wrote ${values.length} ${hsCal.level === "Date" ? "days" : hsCal.level.toLowerCase() + (values.length > 1 ? "s" : "")}: ${values[0]}${values.length > 1 ? " … " + values[values.length - 1] : ""}. Type the rest of the table, then Make a Model.`, false);
}

function hsCalFirstMonthWithData(y) {
    if (hsCal.mode === "fill") return hsCal.month ?? 0;
    for (let i = 0; i < 12; i++) {
        if (hsCal.data.has(`${HS_MONTHS_TR[i]} ${y}`)) return i;
    }
    return 0;
}

function hsCalendarApply(target) {
    if (!hsCal.picked.size) return;
    const level = hsCal.level;
    const name = level === "Date" ? hsCal.dim : `${hsCal.dim} › ${level}`;
    const picked = [...hsCal.picked];
    const sameDim = n => n === hsCal.dim || n.startsWith(`${hsCal.dim} › `);
    hsChangeLayout(layout => {
        // one pick per date dimension: drop earlier calendar picks of the other levels
        Object.keys(layout.filters).filter(sameDim).forEach(n => { delete layout.filters[n]; });
        layout.filterDims = layout.filterDims.filter(n => !sameDim(n) || n === name);
        layout.rows = layout.rows.filter(n => n !== name);
        layout.columns = layout.columns.filter(n => n !== name);
        layout.filterDims = layout.filterDims.filter(n => n !== name);
        const key = target === "filters" ? "filterDims" : target;
        layout[key].push(name);
        layout.filters[name] = picked;
    });
    document.querySelector("#calModal").hidden = true;
}

function hsSetupCalendar() {
    const modal = document.querySelector("#calModal");
    document.querySelector("#calClose").addEventListener("click", () => { modal.hidden = true; });
    modal.addEventListener("click", e => { if (e.target === modal) modal.hidden = true; });
    document.addEventListener("keydown", e => { if (e.key === "Escape" && !modal.hidden) modal.hidden = true; });
    document.querySelector("#calPrev").addEventListener("click", () => { hsCal.year -= 1; hsCal.month = null; hsRenderCalendar(); });
    document.querySelector("#calNext").addEventListener("click", () => { hsCal.year += 1; hsCal.month = null; hsRenderCalendar(); });
    document.querySelectorAll("[data-cal-to]").forEach(b => b.addEventListener("click", () => hsCalendarApply(b.dataset.calTo)));
    document.querySelectorAll("[data-cal-fill]").forEach(b => b.addEventListener("click", () => hsCalendarFill(b.dataset.calFill)));
}

function hsFormulaText(dim, member) {
    const f = hsState.model && hsState.model.formulas && hsState.model.formulas[dim];
    return f && Object.prototype.hasOwnProperty.call(f, member) ? f[member] : null;
}

function hsCoordsFormula(coords) {
    // First formula among the cell's coordinates: {dim, member, text} or null
    for (const [dim, member] of Object.entries(coords)) {
        const text = hsFormulaText(dim, member);
        if (text !== null) {
            return { dim, member, text };
        }
    }
    return null;
}

function hsRenderMeasureList() {
    const list = document.querySelector("#measureList");
    const measureDim = hsState.model.measure_dimension;
    if (!measureDim) {
        list.innerHTML = '<p class="hint">This file has no measure dimension.</p>';
        return;
    }
    const selected = hsState.layout.filters[measureDim] || null; // null = all
    list.innerHTML = hsMembers(measureDim).map(m => {
        const formula = hsFormulaText(measureDim, m);
        return `
        <div class="measure-row ${formula !== null ? "is-formula" : ""}">
            <label class="measure-item">
                <input type="checkbox" value="${hsEscape(m)}" ${!selected || selected.includes(m) ? "checked" : ""}>
                ${formula !== null ? '<span class="fx-badge" aria-label="formula">ƒ</span>' : ""}
                <span>${hsEscape(m)}</span>
                ${(hsState.model.totals || {})[m] ? `<span class="total-badge">${HS_TOTALS[hsState.model.totals[m]]}</span>` : ""}
            </label>
            ${formula !== null ? `
            <div class="formula-line">
                <span class="formula-text" title="${hsEscape(formula)}">= ${hsEscape(formula)}</span>
                <button class="icon-button" type="button" data-edit="${hsEscape(m)}" aria-label="Edit formula ${hsEscape(m)}">✎</button>
                <button class="icon-button danger" type="button" data-delete="${hsEscape(m)}" aria-label="Delete formula ${hsEscape(m)}">×</button>
            </div>` : ""}
        </div>`;
    }).join("") +
        `<div id="formulaEditor" class="formula-editor" hidden>
            <label>Name <input id="formulaName" type="text" maxlength="100" placeholder="Kâr"></label>
            <label>Formula <input id="formulaExpr" type="text" maxlength="500" placeholder="Gelir - Gider"></label>
            <p class="hint">Use names: ${hsMembers(measureDim).filter(m => hsFormulaText(measureDim, m) === null).map(hsEscape).join(", ")}${Object.keys((hsState.model.formulas || {})[measureDim] || {}).length ? ", " + Object.keys(hsState.model.formulas[measureDim]).map(hsEscape).join(", ") : ""} · + − × / ( )<br>Market data by code, e.g. <code>Gelir / USDTRY</code> or <code>GOLDGRAMTRY</code> (codes on the <a href="/market-network">Market Data</a> page; latest value)</p>
            <p id="formulaError" class="import-error"></p>
            <div class="modal-actions">
                <button id="formulaCancel" class="btn" type="button">Cancel</button>
                <button id="formulaSave" class="btn primary" type="button">Save</button>
            </div>
        </div>
        <button id="addFormulaButton" class="btn add-formula" type="button">+ Formula</button>` +
        hsCompareHtml(measureDim) + hsUsdHtml(measureDim) +
        (hsPlacement(measureDim)
            ? ""
            : '<p class="hint warn">"' + hsEscape(measureDim) +
              '" is not on Rows or Columns, so the checked measures are added together.</p>');

    list.querySelectorAll("input[type=checkbox]").forEach(box => {
        box.addEventListener("change", function () {
            const checked = [...list.querySelectorAll("input[type=checkbox]:checked")].map(b => b.value);
            if (checked.length === 0) {
                box.checked = true; // keep at least one
                return;
            }
            hsChangeLayout(layout => {
                if (checked.length === hsMembers(measureDim).length) {
                    delete layout.filters[measureDim];
                } else {
                    layout.filters[measureDim] = checked;
                }
            });
        });
    });

    hsSetupCompare(list, measureDim);
    hsSetupUsd(list, measureDim);

    const editor = list.querySelector("#formulaEditor");
    const nameInput = list.querySelector("#formulaName");
    const exprInput = list.querySelector("#formulaExpr");
    let editing = null;
    const open = (name, expr) => {
        editing = name;
        nameInput.value = name || "";
        exprInput.value = expr || "";
        list.querySelector("#formulaError").textContent = "";
        editor.hidden = false;
        list.querySelector("#addFormulaButton").hidden = true;
        (name ? exprInput : nameInput).focus();
    };
    const close = () => {
        editor.hidden = true;
        list.querySelector("#addFormulaButton").hidden = false;
    };
    const save = async () => {
        const name = nameInput.value.trim();
        const expr = exprInput.value.trim();
        const errorBox = list.querySelector("#formulaError");
        if (!name || !expr) {
            errorBox.textContent = "Enter a name and a formula.";
            return;
        }
        try {
            await hsSaveFormula(measureDim, name, expr, editing);
        } catch (error) {
            errorBox.textContent = error.message;
        }
    };
    list.querySelector("#addFormulaButton").addEventListener("click", () => open(null, ""));
    list.querySelector("#formulaCancel").addEventListener("click", close);
    list.querySelector("#formulaSave").addEventListener("click", save);
    [nameInput, exprInput].forEach(input => input.addEventListener("keydown", event => {
        if (event.key === "Enter") {
            event.preventDefault();
            save();
        } else if (event.key === "Escape") {
            close();
        }
    }));
    list.querySelectorAll("[data-edit]").forEach(btn => btn.addEventListener("click", () => {
        open(btn.dataset.edit, hsFormulaText(measureDim, btn.dataset.edit));
    }));
    list.querySelectorAll("[data-delete]").forEach(btn => btn.addEventListener("click", () => {
        hsDeleteFormula(measureDim, btn.dataset.delete);
    }));
}

// + Compare: last year, last month, year to date for one measure (Yuri, 31 Dec). Each choice is a
// formula measure (PY, YOY, PM, MOM, YTD in app/storage/formula.py); the period comes from the
// workbook's own year and month columns, not from the Calendar.
const HS_COMPARE = [
    { fn: "PY", button: "Last year", name: "last year", needs: ["year"], help: "The same months of the year before" },
    { fn: "YOY", button: "YoY %", name: "YoY %", needs: ["year"], format: "pct1", help: "Change from the same months of the year before" },
    { fn: "PM", button: "Last month", name: "last month", needs: ["month"], help: "The month before; for Ocak, Aralık of the year before" },
    { fn: "MOM", button: "MoM %", name: "MoM %", needs: ["month"], format: "pct1", help: "Change from the month before" },
    { fn: "YTD", button: "Year to date", name: "YTD", needs: ["month"], help: "From the first month of the year up to this month" },
];
const HS_COMPARE_CALL = /\b(PY|YOY|PM|MOM|YTD)\(/;
let hsCompareMeasure = null; // the measure chosen last in + Compare

// Measures that can be compared: not a comparison, nor a formula made from one
function hsComparable(measureDim) {
    const isCompared = (m, seen = []) => {
        const text = hsFormulaText(measureDim, m);
        if (text === null || seen.includes(m)) return false;
        return HS_COMPARE_CALL.test(text)
            || hsMembers(measureDim).some(o => o !== m && hsFormulaText(measureDim, o) !== null
                && text.includes(o) && isCompared(o, [...seen, m]));
    };
    return hsMembers(measureDim).filter(m => !isCompared(m));
}

function hsCompareHtml(measureDim) {
    const time = hsState.model.comparison || {};
    const names = hsComparable(measureDim);
    const hint = time.year && time.month ? `Reads ${time.year} and ${time.month}.`
        : time.year ? `Reads ${time.year}. Last month and Year to date need a month column (Ocak, Şubat …).`
        : time.month ? `Reads ${time.month}. Last year needs a year column (2025, 2026 …).`
        : "This workbook has no year column (2025, 2026 …) or month column (Ocak, Şubat …) to compare by.";
    return `<div id="compareEditor" class="formula-editor" hidden>
            <label>Measure <select id="compareMeasure">${names.map(m =>
                `<option ${m === hsCompareMeasure ? "selected" : ""}>${hsEscape(m)}</option>`).join("")}</select></label>
            <div class="compare-buttons">${HS_COMPARE.map(c =>
                `<button class="btn" type="button" data-compare="${c.fn}" title="${c.help}">${c.button}</button>`).join("")}</div>
            <p class="hint">${hsEscape(hint)}</p>
            <p id="compareError" class="import-error"></p>
            <div class="modal-actions"><button id="compareClose" class="btn" type="button">Close</button></div>
        </div>
        <button id="addCompareButton" class="btn add-formula" type="button">+ Compare</button>`;
}

function hsSetupCompare(list, measureDim) {
    const editor = list.querySelector("#compareEditor");
    const opener = list.querySelector("#addCompareButton");
    const select = list.querySelector("#compareMeasure");
    const time = hsState.model.comparison || {};
    const buttons = [...list.querySelectorAll("[data-compare]")];
    const kindOf = button => HS_COMPARE.find(c => c.fn === button.dataset.compare);
    const show = () => buttons.forEach(button => {
        const name = `${select.value} ${kindOf(button).name}`.toLowerCase();
        const there = hsMembers(measureDim).some(m => m.toLowerCase() === name);
        button.disabled = there || !select.value || !kindOf(button).needs.every(n => time[n]);
        button.textContent = (there ? "✓ " : "") + kindOf(button).button;
    });
    const toggle = open => { editor.hidden = !open; opener.hidden = open; };
    show();
    select.addEventListener("change", show);
    opener.addEventListener("click", () => toggle(true));
    list.querySelector("#compareClose").addEventListener("click", () => toggle(false));
    buttons.forEach(button => button.addEventListener("click", async () => {
        const measure = select.value, kind = kindOf(button);
        hsCompareMeasure = measure;
        buttons.forEach(b => { b.disabled = true; }); // one press, one measure
        try {
            await hsSaveFormula(measureDim, `${measure} ${kind.name}`, `${kind.fn}([${measure}])`, null, kind.format);
        } catch (error) {
            show();
            list.querySelector("#compareError").textContent = error.message;
        }
    }));
}

// Why a comparison on the table is empty: it needs one year (and, for the month before, one month)
function hsCompareNote() {
    const time = hsState.model.comparison || {}, measureDim = hsState.model.measure_dimension, l = hsState.layout;
    if (!measureDim) return "";
    const picked = l.filters[measureDim];
    const shown = hsMembers(measureDim).filter(m => !picked || picked.includes(m))
        .map(m => HS_COMPARE_CALL.exec(hsFormulaText(measureDim, m) || "")).filter(Boolean).map(found => found[1]);
    if (!shown.length) return "";
    const dates = (hsState.model.date_dimensions || []).map(d => d.name)
        .find(d => [...l.rows, ...l.columns, ...Object.keys(l.filters)].some(n => n === d || n.startsWith(`${d} › `)));
    if (dates) return ` · comparisons are empty while ${dates} is on the table: they read ${[time.year, time.month].filter(Boolean).join(" and ")}`;
    const missing = [];
    const need = dim => {
        const one = (l.filters[dim] || hsMembers(dim)).length === 1;
        if (dim && !l.rows.includes(dim) && !l.columns.includes(dim) && !one) missing.push(dim);
    };
    if (time.year) need(time.year);
    if (time.month && shown.some(fn => fn === "PM" || fn === "MOM")) need(time.month);
    return missing.length
        ? ` · to see ${missing[0] === time.year ? "the comparisons" : "last month / MoM %"}, put ${missing.join(" and ")} on Rows or Columns, or pick one in Filters` : "";
}

// + USD: a measure in dollars (Yuri, 31 Dec, item 16). Each month is converted at its own average TCMB
// buying rate, so a year or a total is the sum of converted months. Two formula measures: the dollars,
// and the rate used (for several months together: TL / USD).
function hsUsdMeasures(measureDim) {
    const codes = (hsFormats().numbers || {})[measureDim] || {};
    return ((hsState.model.usd || {}).measures || []).filter(m => !/^(pct|usd|eur)/.test(codes[m] || ""));
}

function hsUsdNames(measureDim, measure) {
    const calls = [`USD(${measure})`, `USD([${measure}])`];
    const there = hsMembers(measureDim).find(m => calls.includes(hsFormulaText(measureDim, m)));
    const short = `${measure.replace(/\s*[([]?\b(TL|TRY)\b[)\]]?\s*$/i, "").trim() || measure} USD`;
    const taken = hsMembers(measureDim).some(m => m.toLowerCase() === short.toLowerCase());
    const usd = there || (taken ? `${measure} USD` : short);
    const rate = `${usd} rate`;
    return { usd, rate, there: Boolean(there) && hsMembers(measureDim).some(m => m.toLowerCase() === rate.toLowerCase()), hasUsd: Boolean(there) };
}

function hsUsdHtml(measureDim) {
    const names = hsUsdMeasures(measureDim), time = hsState.model.comparison || {};
    const picked = hsState.layout.filters[measureDim];
    const isLira = m => /\b(TL|TRY)\b/i.test(m);
    const first = names.find(m => isLira(m) && (!picked || picked.includes(m))) || names.find(isLira)
        || names.find(m => picked && picked.includes(m)) || names[0];
    const through = ((hsState.model.usd || {}).through || "").split("-").reverse().join(".");
    const hint = !time.year || !time.month
        ? "This needs a year column (2025, 2026 …) and a month column (Ocak, Şubat …) in the workbook."
        : `Each month at its own average TCMB buying rate; a year is the sum of its months. Reads ${time.year} and ${time.month}.`
            + (through ? ` Rates up to ${through}; an unfinished month uses its average so far.` : " The rates could not be loaded.");
    return `<div id="usdEditor" class="formula-editor" hidden>
            <label>Measure <select id="usdMeasure">${names.map(m =>
                `<option ${m === first ? "selected" : ""}>${hsEscape(m)}</option>`).join("")}</select></label>
            <p class="hint">${hsEscape(hint)}</p>
            <p id="usdError" class="import-error"></p>
            <div class="modal-actions"><button id="usdClose" class="btn" type="button">Close</button>
                <button id="usdAdd" class="btn primary" type="button">Add</button></div>
        </div>
        <button id="addUsdButton" class="btn add-formula" type="button">+ USD</button>`;
}

function hsSetupUsd(list, measureDim) {
    const editor = list.querySelector("#usdEditor"), opener = list.querySelector("#addUsdButton");
    const select = list.querySelector("#usdMeasure"), add = list.querySelector("#usdAdd");
    const show = () => {
        const there = Boolean(select.value) && hsUsdNames(measureDim, select.value).there;
        add.disabled = there || !select.value;
        add.textContent = there ? "✓ Added" : "Add";
    };
    const toggle = open => { editor.hidden = !open; opener.hidden = open; };
    show();
    select.addEventListener("change", show);
    opener.addEventListener("click", () => toggle(true));
    list.querySelector("#usdClose").addEventListener("click", () => toggle(false));
    add.addEventListener("click", async () => {
        const measure = select.value, { usd, rate, hasUsd } = hsUsdNames(measureDim, measure);
        add.disabled = true; // one press, one column
        try {
            if (!hasUsd) await hsSaveFormula(measureDim, usd, `USD([${measure}])`, null, "usd");
            await hsSaveFormula(measureDim, rate, `[${measure}] / [${usd}]`, null, "rate4");
        } catch (error) {
            if (!list.contains(add)) return hsShowMessage(`Not added: ${error.message}`, true); // drawn again meanwhile
            show();
            list.querySelector("#usdError").textContent = error.message;
        }
        return undefined;
    });
}

function hsShortList(names) {
    return names.length > 4 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more months` : names.join(", ");
}

function hsNoRateNote(result) {
    return result.no_rate ? ` · no TCMB dollar rate for ${hsShortList(result.no_rate)}: dollar cells and totals with these months say "no rate"` : "";
}

// Newer rates came from the server after the table was drawn
window.addEventListener("hs-usd-rates", () => {
    if (!window.hsPivotMode || !hsState.file || !hsState.model) return;
    if (!Object.values(hsState.model.formulas || {}).some(f => Object.values(f).some(text => /\bUSD\(/.test(text)))) return;
    hsRefresh.needed = true;
    hsRefreshSoon();
});

async function hsReloadModel(formulaChanged = false) {
    // Reload dimensions/formulas but keep the user's layout
    const model = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/model`);
    hsState.model = model;
    hsState.layout = hsSanitizeLayout(hsState.layout, model) || hsDefaultLayout(model);
    hsScheduleLayoutSave();
    hsRenderPanels();
    if (formulaChanged) {
        // Drawing the table again would throw away a number that is being typed. The refresh
        // changes only the numbers, or waits until the edit ends when a column comes or goes.
        hsRefresh.needed = true;
        hsRefresh.whileTyping = true;
        hsRefreshSoon();
        return;
    }
    await hsRunPivot();
}

async function hsSaveFormula(dim, name, expression, previousName, numberFormat = null) {
    if (previousName && previousName.toLowerCase() !== name.toLowerCase()) {
        throw new Error("Renaming a formula is not supported yet; delete it and create a new one.");
    }
    const isNew = hsFormulaText(dim, name) === null;
    await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/formulas`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dimension: dim, name, expression, number_format: numberFormat }),
    });
    // A new formula should be visible even if the measure list is filtered. Not when the measures are
    // only in Filters: there the formula would be added to the picked measure, the table would
    // become read-only, and the number typed next would be lost.
    const l = hsState.layout;
    const shown = l.rows.includes(dim) || l.columns.includes(dim);
    const filtered = l.filters[dim];
    if (shown && filtered && !filtered.some(m => m.toLowerCase() === name.toLowerCase())) {
        filtered.push(name);
    }
    await hsReloadModel(true);
    const next = !isNew ? "" : shown ? hsColumnsWaitText() : filtered ? " · pick it in Filters to see it" : "";
    hsShowMessage(`Formula saved: ${name} = ${hsFormulaText(dim, name) ?? expression}${next}${hsCompareNote()}`, false);
}

function hsColumnsWaitText() {
    return hsIsTyping() ? " · the table follows when you finish typing" : "";
}

async function hsDeleteFormula(dim, name) {
    try {
        await hsFetchJson(
            `${HS_API}/files/${encodeURIComponent(hsState.file)}/formulas?dimension=${encodeURIComponent(dim)}&member=${encodeURIComponent(name)}`,
            { method: "DELETE" },
        );
        await hsReloadModel(true);
        hsShowMessage(`Formula deleted: ${name}${hsColumnsWaitText()}`, false);
    } catch (error) {
        hsShowMessage(`Not deleted: ${error.message}`, true);
    }
}

function hsRenderZones() {
    const l = hsState.layout;
    for (const zone of ["rows", "columns", "filters"]) {
        const el = document.querySelector(`.drop-zone[data-zone="${zone}"]`);
        const dims = zone === "rows" ? l.rows : zone === "columns" ? l.columns : l.filterDims;
        if (dims.length === 0) {
            el.innerHTML = `<span class="zone-empty">drop here</span>`;
            continue;
        }
        el.innerHTML = dims.map(d => {
            let filterControl = "";
            if (zone === "filters") {
                const current = (l.filters[d] && l.filters[d].length === 1) ? l.filters[d][0] : "";
                const many = l.filters[d] && l.filters[d].length > 1;
                filterControl = `<select class="zone-filter" data-dim="${hsEscape(d)}">
                    <option value="">${many ? "(several)" : "All"}</option>
                    ${hsMembers(d).map(m => `<option value="${hsEscape(m)}" ${m === current ? "selected" : ""}>${hsEscape(m)}</option>`).join("")}
                </select>`;
            }
            const picked = zone !== "filters" && l.filters[d] && l.filters[d].length
                ? ` <span class="picked" title="${hsEscape(l.filters[d].join(", "))}">· ${l.filters[d].length} picked</span>` : "";
            return `<div class="zone-chip" draggable="true" data-dim="${hsEscape(d)}">
                        <span>${hsEscape(d)}${picked}</span>${filterControl}
                        <button class="chip-remove" data-dim="${hsEscape(d)}" title="Remove">×</button>
                    </div>`;
        }).join("");
        el.querySelectorAll(".zone-chip").forEach(hsMakeDraggable);
        el.querySelectorAll(".chip-remove").forEach(btn => {
            btn.addEventListener("click", () => hsMoveDimension(btn.dataset.dim, null));
        });
        el.querySelectorAll(".zone-filter").forEach(sel => {
            sel.addEventListener("mousedown", e => e.stopPropagation());
            sel.addEventListener("change", () => {
                hsChangeLayout(layout => {
                    if (sel.value) {
                        layout.filters[sel.dataset.dim] = [sel.value];
                    } else {
                        delete layout.filters[sel.dataset.dim];
                    }
                });
            });
        });
    }
}

// ---------------------------------------------------------------------------
// Drag and drop
// ---------------------------------------------------------------------------

function hsMakeDraggable(el) {
    el.addEventListener("dragstart", function (event) {
        event.dataTransfer.setData("text/plain", el.dataset.dim);
        event.dataTransfer.effectAllowed = "move";
        el.classList.add("dragging");
    });
    el.addEventListener("dragend", () => el.classList.remove("dragging"));
}

function hsSetupZones() {
    document.querySelectorAll("[data-zone]").forEach(zone => {
        zone.addEventListener("dragover", function (event) {
            event.preventDefault();
            zone.classList.add("drag-over");
        });
        zone.addEventListener("dragleave", () => zone.classList.remove("drag-over"));
        zone.addEventListener("drop", function (event) {
            event.preventDefault();
            zone.classList.remove("drag-over");
            const dim = event.dataTransfer.getData("text/plain");
            if (!dim || !hsState.model) {
                return;
            }
            const target = zone.dataset.zone === "available" ? null : zone.dataset.zone;
            // drop position: before the chip under the cursor
            let beforeDim = null;
            const chip = event.target.closest && event.target.closest(".zone-chip");
            if (chip && chip.dataset.dim !== dim) {
                beforeDim = chip.dataset.dim;
            }
            hsMoveDimension(dim, target, beforeDim);
        });
    });
}

function hsMoveDimension(dim, target, beforeDim) {
    hsChangeLayout(layout => {
        layout.rows = layout.rows.filter(d => d !== dim);
        layout.columns = layout.columns.filter(d => d !== dim);
        layout.filterDims = layout.filterDims.filter(d => d !== dim);
        // An item picked in Filters stays only while the dimension is in Filters. On Rows / Columns
        // nothing showed it, so Şehir = Bursa picked earlier and Müşteri = Kaya Tekstil kept
        // narrowing the table invisibly, down to 0 rows. Periods picked in the calendar stay
        // with their date level (shown as "· N picked"). Removed -> all members again.
        if (!target || (target !== "filters" && !hsDateLevel(dim))) {
            delete layout.filters[dim];
        }
        if (target) {
            const key = target === "filters" ? "filterDims" : target;
            const list = layout[key];
            const at = beforeDim ? list.indexOf(beforeDim) : -1;
            if (at >= 0) {
                list.splice(at, 0, dim);
            } else {
                list.push(dim);
            }
        }
    });
}

function hsChangeLayout(mutator) {
    const before = hsCloneLayout(hsState.layout);
    const next = hsCloneLayout(hsState.layout);
    mutator(next);
    if (JSON.stringify(before) === JSON.stringify(next)) {
        return;
    }
    gridApi.stopEditing(); // save the number being typed before the table changes
    hsState.history.push(before);
    if (hsState.history.length > 50) {
        hsState.history.shift();
    }
    hsState.layout = next;
    hsRenderPanels();
    hsRunPivot();
    hsScheduleLayoutSave();
}

function hsUndoLayout() {
    if (hsState.history.length === 0) {
        return;
    }
    gridApi.stopEditing();
    hsState.layout = hsState.history.pop();
    hsRenderPanels();
    hsRunPivot();
    hsScheduleLayoutSave();
}

// ---------------------------------------------------------------------------
// Pivot query + grid
// ---------------------------------------------------------------------------

let hsPivotRequestId = 0;

async function hsRunPivot() {
    if (!hsState.file) {
        return;
    }
    const requestId = ++hsPivotRequestId;
    const started = performance.now();
    hsRefresh.loading += 1;
    try {
        const result = await hsFetchPivot(requestId);
        if (!result) {
            return; // a newer request is on its way
        }
        hsRenderPivotGrid(result);
        const ms = Math.round(performance.now() - started);
        const summed = hsSummedDimensions();
        const summedText = summed.length
            ? ` · added together: ${summed.join(", ")} — read-only. To edit, put them on Rows/Columns or pick one item in Filters. Double-click a number to see its rows.`
            : hsUsesDateLevel()
            ? " · grouped by a date level — read-only for now. To edit, take the date level off Rows / Columns. Double-click a number to see its rows."
            : " · click a cell to edit";
        hsShowMessage(`${result.values.length} rows · ${ms} ms${hsNoRateNote(result)}${hsCompareNote()}${summedText}`, false);
    } catch (error) {
        if (requestId === hsPivotRequestId) {
            hsShowMessage(error.message, true);
        }
    } finally {
        hsRefresh.loading -= 1;
        hsRefreshSoon();
    }
}

// The pivot for the current layout; null when the answer is no longer wanted
async function hsFetchPivot(requestId) {
    const l = hsState.layout;
    const file = hsState.file;
    const layoutKey = JSON.stringify([l.rows, l.columns, l.filters]);
    const layout = hsCloneLayout(l);
    const result = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(file)}/pivot`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rows: l.rows, columns: l.columns, filters: l.filters }),
    });
    // A number typed in this table belongs to this workbook and these filters, whatever is picked meanwhile
    Object.assign(result, { layoutKey, layout, file });
    return requestId === hsPivotRequestId ? result : null;
}

// After a write the formulas and subtotals are asked again, without disturbing the user:
// - one refresh for many writes, only when every write has been answered (an earlier
//   answer would bring the old value back);
// - never while a cell or the formula bar is being edited: it waits until the edit ends. Only after
//   a formula change the numbers are renewed around the open edit (never a redraw);
// - a row or column that lost its last number stays, empty, so a new number can be typed there.
const hsRefresh = { needed: false, whileTyping: false, writes: 0, loading: 0, timer: null };
let hsBarEdited = false; // the formula bar holds text that is not applied yet, focused or not

function hsIsTyping() {
    return gridApi.getEditingCells().length > 0
        || hsBarEdited || document.activeElement === document.querySelector("#formulaInput");
}

function hsRefreshMustWait() {
    return hsRefresh.writes > 0 || hsRefresh.loading > 0 || (!hsRefresh.whileTyping && hsIsTyping());
}

function hsRefreshSoon() {
    clearTimeout(hsRefresh.timer);
    hsRefresh.timer = setTimeout(hsRefreshNow, 0);
}

async function hsRefreshNow() {
    if (!hsRefresh.needed || !hsState.file || hsRefreshMustWait()) {
        return; // the end of the write / edit / request calls hsRefreshSoon again
    }
    hsRefresh.needed = false;
    const file = hsState.file;
    const requestId = ++hsPivotRequestId;
    try {
        const result = await hsFetchPivot(requestId);
        if (!result) {
            return;
        }
        if (hsRefreshMustWait()) {
            hsRefresh.needed = true;
            return;
        }
        hsRefresh.whileTyping = false;
        if (!hsUpdatePivotGrid(hsKeepEmptied(result, hsState.rawResult))) {
            hsRefresh.needed = true; // the table must be drawn again: after the edit
        } else if (result.no_rate && !document.querySelector("#hsMessage").classList.contains("error")) {
            hsShowMessage(hsNoRateNote(result).replace(" · n", "N"), false);
        }
    } catch (error) {
        if (requestId === hsPivotRequestId && hsState.file !== file) {
            hsRefresh.needed = true; // Save gave the workbook another name meanwhile: ask again
            hsRefreshSoon();
            return;
        }
        // "Not saved: ..." is more important than this
        if (requestId === hsPivotRequestId && !document.querySelector("#hsMessage").classList.contains("error")) {
            hsShowMessage(`Formulas and totals may be out of date: ${error.message}`, true);
        }
    }
}

// The server leaves out rows / columns without any number. Those on screen keep their place, empty,
// until the layout, the filters or the workbook change (hsRunPivot draws only what the server sends).
function hsKeepEmptied(result, before) {
    if (!before || before.layoutKey !== result.layoutKey) {
        return result;
    }
    const merge = (old, now) => { // both are in the same order; at: place in `now`, -1 = emptied
        const place = new Map(now.map((h, i) => [JSON.stringify(h), i]));
        const out = [];
        let next = 0;
        const addUpTo = end => { while (next < end) out.push({ header: now[next], at: next++ }); };
        old.forEach(header => {
            const at = place.get(JSON.stringify(header));
            if (at === undefined) out.push({ header, at: -1 });
            else addUpTo(at + 1);
        });
        addUpTo(now.length);
        return out;
    };
    const exists = dims => { // a deleted formula does not keep its place
        const members = dims.map(d => (hsState.model.dimensions.find(m => m.name === d) || {}).members);
        return header => header.every((label, i) => !members[i] || members[i].includes(label));
    };
    const l = hsState.layout;
    const rows = merge(before.row_headers.filter(exists(l.rows)), result.row_headers);
    const columns = merge(before.column_headers.filter(exists(l.columns)), result.column_headers);
    const line = values => columns.map(c => (values && c.at >= 0 ? values[c.at] : null));
    return {
        ...result,
        row_headers: rows.map(r => r.header),
        column_headers: columns.map(c => c.header),
        values: rows.map(r => line(result.values[r.at])),
        row_subtotals: result.row_subtotals && result.row_subtotals.map(level => ({
            ...level, values: level.values.map(line),
        })),
        grand_total: result.grand_total && { ...result.grand_total, values: result.grand_total.values.map(line) },
    };
}

function hsWriteFinished() {
    hsRefresh.writes -= 1;
    hsRefresh.needed = true;
    hsRefreshSoon();
}

function hsSummedDimensions() {
    const l = hsState.layout;
    // a date column grouped by a level (Year, Month …) is not "added together"
    const grouped = new Set([...l.rows, ...l.columns].map(hsDateLevel).filter(Boolean).map(lv => lv.dimension));
    return hsState.model.dimensions
        .map(d => d.name)
        .filter(n => !l.rows.includes(n) && !l.columns.includes(n) && !grouped.has(n))
        .filter(n => !(l.filters[n] && l.filters[n].length === 1));
}

function hsParamsFormula(params) {
    if (!params.data || !hsState.lastResult) {
        return null;
    }
    return hsCoordsFormula(hsCellCoords(params.data._r, params.colDef.field));
}

function hsValueColumn(colDef) {
    return {
        type: "rightAligned",
        valueFormatter: hsFormatValue,
        valueParser: p => p.newValue, // the server parses (Turkish format, empty = no data)
        editable: params => hsState.writable && !(params.data && params.data._sub) && !hsParamsFormula(params),
        cellClass: params => [
            "ag-right-aligned-cell", // numbers sit right, like Excel (the column type's class is replaced here)
            typeof getCellSelectionClass === "function" ? getCellSelectionClass(params) : "",
            params.data && params.data._sub ? `hs-group-total${params.data._sub < 0 ? " hs-grand-total" : ""}`
                : hsParamsFormula(params) ? "hs-formula" : (hsState.writable ? "hs-editable" : "hs-aggregate"),
        ].join(" "),
        minWidth: 64, // never narrower than an Excel column
        onCellDoubleClicked: hsShowCellRows, // cell-rows.js; a cell that can be typed in opens for typing instead
        ...colDef,
    };
}

function hsFormatValue(params) {
    const v = params.value;
    if (v === null || v === undefined || v === "") {
        return ""; // no data (not zero)
    }
    if (typeof v === "string") {
        return v; // as typed, until the server answers with the number ("1.500" is not 1,5)
    }
    if (params.node && params.node.rowIndex != null && params.colDef && window.hsFormatCode) {
        const code = hsNumberFormatOf(params.node.rowIndex, params.colDef.field);
        const shown = code ? window.hsFormatCode(v, code) : null;
        if (shown !== null) return shown;
    }
    return hsNumber.format(v);
}

function hsBuildColumnTree(columnHeaders) {
    // columnHeaders: [["Gelir","Ocak"], ...] -> nested ag-grid column groups
    const roots = [];
    columnHeaders.forEach((path, index) => {
        let level = roots;
        path.forEach((label, depth) => {
            const isLeaf = depth === path.length - 1;
            if (isLeaf) {
                const colDims = hsState.layout.columns;
                const isFormula = path.some((lab, i) => hsFormulaText(colDims[i], lab) !== null);
                const colDef = { headerName: isFormula ? `ƒ ${label}` : label, field: `c${index}`, width: 64 };
                if (isFormula) {
                    colDef.headerClass = "ag-right-aligned-header hs-formula-header";
                }
                level.push(hsValueColumn(colDef));
                return;
            }
            let group = level.length ? level[level.length - 1] : null;
            if (!group || !group.children || group.headerName !== label) {
                group = { headerName: label, children: [] };
                level.push(group);
            }
            level = group.children;
        });
    });
    return roots;
}

// ▸ / ▾ groups (Yuri, 7 Dec; arrows 9 Dec): with 2+ dimensions on Rows, each group gets a row with its
// subtotal (from the server, so margins are right) and opens / closes with a click.
// Groups start closed. The open groups are remembered while the Rows stay the same.
const hsGroups = { key: "", open: new Set() };
const HS_SEP = "\u0000";

function hsGroupedResult(raw) {
    const n = hsState.layout.rows.length;
    if (n < 2 || !raw.row_subtotals) {
        return hsWithGrandTotal({ ...raw, row_headers: [...raw.row_headers], values: [...raw.values],
            sub: raw.row_headers.map(() => 0), open: raw.row_headers.map(() => false) }, raw);
    }
    const layoutKey = hsState.file + HS_SEP + hsState.layout.rows.join(HS_SEP);
    if (hsGroups.key !== layoutKey) {
        hsGroups.key = layoutKey;
        hsGroups.open = new Set();
    }
    const subs = raw.row_subtotals.map(level => {
        const m = new Map();
        level.row_headers.forEach((h, i) => m.set(h.join(HS_SEP), level.values[i]));
        return m;
    });
    const out = { ...raw, row_headers: [], values: [], sub: [], open: [] };
    const isOpen = prefix => hsGroups.open.has(prefix.join(HS_SEP));
    let prev = null;
    raw.row_headers.forEach((headers, r) => {
        for (let k = 1; k < n; k++) {
            const prefix = headers.slice(0, k);
            const changed = !prev || prev.slice(0, k).some((v, i) => v !== headers[i]);
            if (!changed) continue;
            // the group row shows only if all its parents are open
            if (k > 1 && !isOpen(headers.slice(0, k - 1))) continue;
            if (k > 1 && ![...Array(k - 1).keys()].every(j => isOpen(headers.slice(0, j + 1)))) continue;
            out.row_headers.push([...prefix, ...Array(n - k).fill("")]);
            out.values.push(subs[k - 1].get(prefix.join(HS_SEP)) || raw.values[r].map(() => null));
            out.sub.push(k);
            out.open.push(isOpen(prefix));
        }
        prev = headers;
        const visible = [...Array(n - 1).keys()].every(j => isOpen(headers.slice(0, j + 1)));
        if (visible) {
            out.row_headers.push(headers);
            out.values.push(raw.values[r]);
            out.sub.push(0);
            out.open.push(false);
        }
    });
    return hsWithGrandTotal(out, raw);
}

// The last row of the table (Yuri, 30 Dec), worked out by the server: each measure by its own
// total, a formula on the totals. sub -1: a total like a group's, but nothing to open.
function hsWithGrandTotal(out, raw) {
    const total = raw.grand_total;
    (total ? total.row_headers : []).forEach((headers, i) => {
        out.row_headers.push(headers);
        out.values.push(total.values[i]);
        out.sub.push(-1);
        out.open.push(false);
    });
    return out;
}

function hsToggleGroup(r) {
    const res = hsState.lastResult;
    if (!res || !res.sub || !(res.sub[r] > 0)) return;
    const key = res.row_headers[r].slice(0, res.sub[r]).join(HS_SEP);
    if (hsGroups.open.has(key)) {
        // closing a group closes the groups inside it too
        [...hsGroups.open].forEach(k => { if (k === key || k.startsWith(key + HS_SEP)) hsGroups.open.delete(k); });
    } else {
        hsGroups.open.add(key);
    }
    hsRenderPivotGrid(hsState.rawResult);
}

function hsExpandAllGroups(open) {
    const raw = hsState.rawResult;
    if (!raw || !raw.row_subtotals) return;
    hsGroups.open = new Set();
    if (open) {
        raw.row_headers.forEach(h => {
            for (let k = 1; k < h.length; k++) hsGroups.open.add(h.slice(0, k).join(HS_SEP));
        });
    }
    hsRenderPivotGrid(raw);
}
window.hsExpandAllGroups = hsExpandAllGroups;
window.hsHasGroups = () => !!(window.hsPivotMode && hsState.rawResult && hsState.rawResult.row_subtotals);

function hsRenderPivotGrid(rawResult) {
    gridApi.stopEditing(); // the redraw would throw away a half-typed value
    const l = hsState.layout;
    const rowDims = l.rows;
    hsState.rawResult = rawResult;
    const result = hsGroupedResult(rawResult);

    const rowNumberColumn = typeof createRowNumberColumn === "function" ? [createRowNumberColumn()] : [];
    const columnDefs = rowNumberColumn.concat(rowDims.map((dim, i) => ({
        headerName: dim,
        field: `r${i}`,
        // Labels are plain text. Without this AG Grid guesses a type from the first data it
        // sees in column r0 (Tarih's "2026-01-05" -> dateString) and keeps it after the Rows
        // change, so "İstanbul" was formatted as an invalid date and shown empty.
        cellDataType: false,
        // Group rows: ▸ closed / ▾ open before the label. The arrow is drawn, not part of the
        // value, so copying a cell gives the plain label.
        // One press on the arrow opens / closes at once (on mousedown: AG Grid's cellClicked
        // comes later and a double-click toggled twice, so it took several clicks). A double-click
        // on the label opens / closes too (Excel); a single click on the label only selects it.
        cellRenderer: params => {
            const sub = params.data && result.sub ? result.sub[params.data._r] : 0;
            if (!(sub && sub === i + 1)) return params.value ?? "";
            const r = params.data._r;
            const box = document.createElement("span");
            const arrow = document.createElement("span");
            arrow.className = "hs-twisty";
            arrow.textContent = result.open[r] ? "▾" : "▸";
            arrow.title = result.open[r] ? "Close" : "Open";
            arrow.addEventListener("mousedown", event => {
                if (event.button !== 0) return;
                event.preventDefault();
                event.stopPropagation();   // no cell / range selection from the arrow
                if (event.detail > 1) return; // the 2nd press of a double-click
                hsGroups.arrowAt = performance.now();
                hsToggleGroup(r);
            });
            ["click", "dblclick", "mouseup"].forEach(type =>
                arrow.addEventListener(type, event => event.stopPropagation()));
            box.append(arrow, document.createTextNode(params.value ?? ""));
            return box;
        },
        pinned: "left",
        editable: false,
        width: 64,
        minWidth: 64,
        headerClass: "hs-header-left",
        cellClass: params => {
            const label = params.data && result.row_headers[params.data._r] ? result.row_headers[params.data._r][i] : null;
            const sub = params.data && result.sub ? result.sub[params.data._r] : 0;
            return [
                typeof getCellSelectionClass === "function" ? getCellSelectionClass(params) : "",
                "pivot-row-header",
                hsFormulaText(dim, label) !== null ? "hs-formula-label" : "",
                sub && sub === i + 1 ? "hs-group-label" : "",
                sub < 0 ? "hs-grand-total" : "",
            ].join(" ");
        },
        onCellDoubleClicked: params => {
            // a double-click on the arrow: the arrow already toggled once (the grid was redrawn
            // under the mouse, so this event reaches the cell)
            if (performance.now() - (hsGroups.arrowAt || 0) < 800) return;
            const sub = params.data && result.sub ? result.sub[params.data._r] : 0;
            if (sub && sub === i + 1) hsToggleGroup(params.data._r);
        },
    })));

    if (l.columns.length === 0) {
        columnDefs.push(hsValueColumn({
            headerName: "Total",
            field: "c0",
            width: 64,
        }));
    } else {
        columnDefs.push(...hsBuildColumnTree(result.column_headers));
    }

    hsState.lastResult = result;
    hsState.writable = hsSummedDimensions().length === 0 && !hsUsesDateLevel();
    result.writable = hsState.writable;

    const grouped = rowDims.length > 1 && !!rawResult.row_subtotals;
    const rowData = result.row_headers.map((headers, r) => {
        const row = { _r: r, _result: result };
        const sub = result.sub[r];
        if (sub) row._sub = sub;
        headers.forEach((label, i) => {
            if (sub < 0) {
                row[`r${i}`] = label;
                return;
            }
            if (grouped) {
                // group row: "Java" in its own column (the renderer adds ▸ / ▾); data row: only its last label
                if (sub) row[`r${i}`] = i === sub - 1 ? label : "";
                else row[`r${i}`] = i === headers.length - 1 ? label : "";
                return;
            }
            // show a row label only when it changes (pivot style)
            const prev = r > 0 ? result.row_headers[r - 1] : null;
            const sameAsAbove = prev && prev.slice(0, i + 1).every((v, k) => v === headers[k]);
            row[`r${i}`] = sameAsAbove ? "" : label;
        });
        result.values[r].forEach((v, c) => {
            row[`c${c}`] = v;
        });
        return row;
    });

    gridApi.setGridOption("columnDefs", columnDefs);
    gridApi.setGridOption("rowData", rowData);
    // Like Excel widening a column for long numbers: start at 64 px, grow to fit content
    setTimeout(() => gridApi.autoSizeAllColumns(), 0);
    window.hsSideTable(rawResult); // side-panel.js
}

// New numbers for the table on screen. Same rows and columns: only the numbers change, so
// scroll, focus and selection stay as they are. Otherwise (a new row came in, ...) the
// table is drawn again and focus / selection follow their own row, never the row that took its place.
// Returns false, and changes nothing, when it must be drawn again while the user is typing.
function hsUpdatePivotGrid(rawResult) {
    const before = hsState.lastResult;
    const result = hsGroupedResult(rawResult);
    const shape = r => JSON.stringify([r.row_headers, r.column_headers, r.sub, r.layoutKey]);
    if (shape(before) === shape(result)) {
        result.writable = hsState.writable;
        hsState.rawResult = rawResult;
        hsState.lastResult = result;
        gridApi.forEachNode(node => {
            node.data._result = result;
            result.values[node.data._r].forEach((v, c) => { node.data[`c${c}`] = v; });
        });
        gridApi.refreshCells();
        hsWidenClippedColumns();
        hsUpdateFormulaBar();
        window.hsSideTable(rawResult);
        return true;
    }
    if (hsIsTyping()) {
        return false;
    }

    const rowKey = (r, i) => JSON.stringify([r.row_headers[i], r.sub ? r.sub[i] : 0]);
    const newRows = new Map(result.row_headers.map((_, i) => [rowKey(result, i), i]));
    const newColumns = new Map(result.column_headers.map((h, i) => [JSON.stringify(h), `c${i}`]));
    const moved = (rowIndex, colId) => {
        const row = newRows.get(rowKey(before, rowIndex));
        const header = /^c\d+$/.test(colId) ? before.column_headers[Number(colId.slice(1))] : null;
        const column = header ? newColumns.get(JSON.stringify(header)) : colId;
        return row === undefined || !column ? null : { rowIndex: row, columnId: column };
    };
    const focused = gridApi.getFocusedCell();
    const focus = focused && moved(focused.rowIndex, focused.column.getColId());
    const start = selectionStartCell && moved(selectionStartCell.rowIndex, selectionStartCell.columnId);
    const end = selectionEndCell && moved(selectionEndCell.rowIndex, selectionEndCell.columnId);
    selectionStartCell = start && end ? start : null;
    selectionEndCell = start && end ? end : null;
    const active = document.activeElement;
    const inGrid = active && active.closest("#hypersheet-grid");
    // Let go of the old cell before drawing: otherwise AG Grid gives the browser's focus back to
    // the cell at the same place, and the next key would change another row
    gridApi.clearFocusedCell();
    if (inGrid) active.blur();

    gridApi.setGridOption("suppressScrollOnNewData", true);
    hsRenderPivotGrid(rawResult);
    gridApi.setGridOption("suppressScrollOnNewData", false);
    if (focus) {
        gridApi.setFocusedCell(focus.rowIndex, focus.columnId);
        if (active && active !== document.body && !inGrid) active.focus(); // a dialog, a search box ...
    }
    hsUpdateFormulaBar();
    return true;
}

// A new number may be longer than its column. Only those columns grow: widths set by hand stay.
function hsWidenClippedColumns() {
    const clipped = new Set();
    const text = document.createRange(); // scrollWidth misses right-aligned text: it spills to the left
    document.querySelectorAll('#hypersheet-grid .ag-cell[col-id^="c"]').forEach(cell => {
        text.selectNodeContents(cell);
        if (text.getBoundingClientRect().width > cell.clientWidth) clipped.add(cell.getAttribute("col-id"));
    });
    if (clipped.size) gridApi.autoSizeColumns([...clipped]);
}

// ---------------------------------------------------------------------------
// Data entry (write-back)
// ---------------------------------------------------------------------------

// Closing / opening a group draws from the last result, so a written value goes there too
function hsKeepInResult(node, field, value) {
    node.data._result.values[node.data._r][Number(field.slice(1))] = value;
}

function hsSetCellSilently(node, field, value) {
    // Update the grid without firing cellValueChanged (which would write again)
    node.data[field] = value;
    hsKeepInResult(node, field, value);
    gridApi.refreshCells({ rowNodes: [node], columns: [field], force: true });
}

function hsCellCoords(rowIndex, field, result = hsState.lastResult) {
    // Full coordinates of a pivot cell: row headers + column headers + single-item filters
    const l = result.layout;
    const coords = {};
    const rowHeaders = result.row_headers[rowIndex] || [];
    l.rows.forEach((dim, i) => { coords[dim] = rowHeaders[i]; });
    const col = Number(field.slice(1));
    const colHeaders = result.column_headers[col] || [];
    l.columns.forEach((dim, i) => { coords[dim] = colHeaders[i]; });
    for (const [dim, members] of Object.entries(l.filters)) {
        if (!(dim in coords) && members.length === 1) {
            coords[dim] = members[0];
        }
    }
    return coords;
}

const hsLastWrite = new Map(); // cell -> number of its latest write
let hsWriteCount = 0;

async function hsWriteCell(node, field, rawValue, oldValue) {
    // AG Grid reports an edit a moment later; if the table was redrawn meanwhile, row 5 may be
    // another row now. The row's own result says which cell was really edited.
    const { file } = node.data._result;
    const coords = hsCellCoords(node.data._r, field, node.data._result);
    const cell = JSON.stringify([file, coords]);
    const writeId = ++hsWriteCount;
    hsLastWrite.set(cell, writeId);
    const isLatest = () => hsLastWrite.get(cell) === writeId;
    const undoCell = { row: node.data._r, field, coords, before: oldValue ?? null, after: rawValue ?? null };
    const undoStep = hsUndoAdd(file, [undoCell]);
    hsKeepInResult(node, field, rawValue);
    hsRefresh.writes += 1;
    try {
        const body = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(file)}/cells`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cells: [{ coords, value: rawValue === undefined ? null : rawValue }] }),
        }, file);
        if (body.values[0] === undoCell.before) {
            hsUndoRemove(node.data._result.file, undoStep); // the same number again: nothing to take back
        }
        if (isLatest()) { // a late answer must not cover a newer value
            hsSetCellSilently(node, field, body.values[0]);
        }
        const where = Object.values(coords).join(" / ");
        hsShowMessage(body.values[0] === null ? `Cleared: ${where}` : `Saved: ${where}`, false);
    } catch (error) {
        hsUndoRemove(node.data._result.file, undoStep);
        if (isLatest()) {
            hsSetCellSilently(node, field, oldValue);
        }
        hsShowMessage(`Not saved: ${error.message}`, true);
    } finally {
        if (isLatest()) {
            hsLastWrite.delete(cell);
        }
        hsWriteFinished();
    }
}

function hsOnCellValueChanged(event) {
    // Asked from the row's own table: the Workbench or another workbook may be on screen by now
    const table = event.node.data._result;
    if (!table || !table.writable || event.source === "api") {
        return;
    }
    const field = event.colDef.field;
    if (!field || !field.startsWith("c")) {
        return;
    }
    hsWriteCell(event.node, field, event.newValue, event.oldValue);
}

// Called from hypersheet.js when a block is pasted (Ctrl+V) in pivot mode.
// Text is tab/newline separated, as Excel copies it.
window.hsPasteText = async function (text) {
    if (!hsState.writable) {
        hsShowMessage("This view is read-only: some dimensions are added together.", true);
        return;
    }
    text = text.replace(/\r\n?/g, "\n").replace(/\n$/, "");
    const fill = getPasteFillBounds(text);
    const focused = gridApi.getFocusedCell();
    const valueColumns = gridApi.getAllDisplayedColumns()
        .filter(c => (c.getColDef().field || "").startsWith("c"));
    let startCol = focused ? valueColumns.findIndex(c => c.getColId() === focused.column.getColId()) : -1;
    // Focus on a row label (e.g. a whole row was selected): the copied text
    // starts with the labels too, so skip them and paste the numbers onto numbers.
    let skipLabels = 0;
    if (startCol < 0 && focused && valueColumns.length) {
        const labelColumns = gridApi.getAllDisplayedColumns()
            .filter(c => (c.getColDef().field || "").startsWith("r"))
            .map(c => c.getColId());
        const at = labelColumns.indexOf(focused.column.getColId());
        skipLabels = at >= 0 ? labelColumns.length - at : 0;
        startCol = 0;
    }
    if (startCol < 0) {
        hsShowMessage("Select a number cell first, then paste.", true);
        return;
    }

    const rowCount = gridApi.getDisplayedRowCount();
    const cells = [];
    const undoCells = [];
    let skipped = 0;
    let formulaSkipped = 0;
    let totalSkipped = 0;
    const put = (rowIndex, column, value) => {
        const node = gridApi.getDisplayedRowAtIndex(rowIndex);
        const field = column.getColDef().field;
        const coords = hsCellCoords(node.data._r, field);
        if (hsCoordsFormula(coords)) {
            formulaSkipped += 1; // calculated cells are never overwritten
            return;
        }
        cells.push({ coords, value });
        undoCells.push({ row: node.data._r, field, coords, before: node.data[field] ?? null, after: value });
    };
    if (fill) {
        const value = copiedNumber(text, 0, 0) ?? text.trim();
        const columns = fill.displayedColumns.slice(fill.firstColumn, fill.lastColumn + 1).filter(c => valueColumns.includes(c));
        for (let rowIndex = fill.firstRow; rowIndex <= Math.min(fill.lastRow, rowCount - 1); rowIndex++) {
            if (gridApi.getDisplayedRowAtIndex(rowIndex).data._sub) {
                totalSkipped += columns.length; // a group's total is calculated from the rows inside it
            } else {
                columns.forEach(column => put(rowIndex, column, value));
            }
        }
    } else {
        text.split("\n").forEach((line, r) => {
            line.split("\t").forEach((raw, rawCol) => {
                const c = rawCol - skipLabels;
                if (c < 0) {
                    return; // a copied row label: labels are not pasted over
                }
                const rowIndex = focused.rowIndex + r;
                const column = valueColumns[startCol + c];
                if (rowIndex >= rowCount || !column) {
                    skipped += 1;
                    return;
                }
                put(rowIndex, column, copiedNumber(text, r, rawCol) ?? raw.trim());
            });
        });
    }
    if (cells.length === 0) {
        if (totalSkipped) {
            hsShowMessage("Those cells are totals; they are calculated. Paste into the rows they add up.", true);
        } else if (formulaSkipped) {
            hsShowMessage("Those cells are formulas; they are calculated and cannot be pasted into.", true);
        }
        return;
    }
    gridApi.setFocusedCell(focused.rowIndex, focused.column.getColId());
    let extra = skipped ? ` · ${skipped} values were outside the table and skipped` : "";
    if (formulaSkipped) {
        extra += ` · ${formulaSkipped} formula cells were left unchanged`;
    }
    if (totalSkipped) {
        extra += ` · ${totalSkipped} total cells were left unchanged`;
    }
    await hsWriteBlock(cells, undoCells, "pasted", extra);
};

// Many cells in one write and one Ctrl+Z step (paste, fill). verb: "pasted" / "filled".
async function hsWriteBlock(cells, undoCells, verb, extra) {
    hsRefresh.writes += 1;
    const file = hsState.file;
    const undoStep = hsUndoAdd(file, undoCells);
    try {
        const body = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(file)}/cells`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cells }),
        });
        hsShowWritten(file, undoCells, body.values);
        hsShowMessage(`${verb[0].toUpperCase()}${verb.slice(1)} ${cells.length} cell${cells.length > 1 ? "s" : ""}${extra}`, false);
    } catch (error) {
        hsUndoRemove(file, undoStep);
        hsShowMessage(`Nothing ${verb}: ${error.message}`, true);
    } finally {
        hsWriteFinished();
    }
}

// Called from hypersheet.js when Delete / Backspace is pressed in pivot mode
window.hsClearFocused = function () {
    const focused = gridApi.getFocusedCell();
    if (!focused || !(focused.column.getColDef().field || "").startsWith("c")) {
        return;
    }
    const node = gridApi.getDisplayedRowAtIndex(focused.rowIndex);
    const field = focused.column.getColDef().field;
    if (hsCoordsFormula(hsCellCoords(node.data._r, field))) {
        hsShowMessage("This is a formula cell: change the formula in the formula bar or in Measures.", true);
        return;
    }
    if (!hsState.writable) {
        hsShowMessage("This view is read-only: some dimensions are added together.", true);
        return;
    }
    if (node.data._sub) {
        hsShowMessage("This is a total: it is calculated from the rows.", true);
        return;
    }
    const oldValue = node.data[field];
    if (oldValue === null || oldValue === undefined) {
        return;
    }
    hsSetCellSilently(node, field, null);
    hsWriteCell(node, field, null, oldValue);
};

// ---------------------------------------------------------------------------
// Formula bar (shows / edits the focused cell, like Excel)
// ---------------------------------------------------------------------------

const hsPlainNumber = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 10, useGrouping: false });

function hsColumnLetter(index) {
    let name = "";
    let n = index + 1;
    while (n > 0) {
        const rem = (n - 1) % 26;
        name = String.fromCharCode(65 + rem) + name;
        n = Math.floor((n - 1) / 26);
    }
    return name;
}

function hsFocusedInfo() {
    const focused = gridApi && gridApi.getFocusedCell();
    if (!focused || !focused.column) {
        return null;
    }
    const colDef = focused.column.getColDef();
    const columns = gridApi.getAllDisplayedColumns().filter(c => c.getColId() !== "rowNumber");
    const index = columns.findIndex(c => c.getColId() === focused.column.getColId());
    const node = gridApi.getDisplayedRowAtIndex(focused.rowIndex);
    if (!node || index < 0) {
        return null;
    }
    const field = colDef.field || focused.column.getColId();
    const isPivotValue = Boolean(window.hsPivotMode && field.startsWith("c"));
    const formula = isPivotValue && node.data ? hsCoordsFormula(hsCellCoords(node.data._r, field)) : null;
    const editable = window.hsPivotMode
        ? (isPivotValue && (formula !== null || (hsState.writable && !node.data._sub)))
        : colDef.editable !== false && hsSheetEditable(node);
    return {
        formula,
        node,
        field,
        colId: focused.column.getColId(),
        rowIndex: focused.rowIndex,
        address: hsRowOf(focused.rowIndex) < 0 ? "" : `${hsColumnLetter(index)}${hsRowOf(focused.rowIndex) + 1}`,
        value: node.data ? node.data[field] : "",
        isPivotValue,
        editable,
    };
}

// Text that is not applied yet is only replaced with discard = true (another cell was chosen,
// applied, Esc, table redrawn), never by a write that ends meanwhile
function hsUpdateFormulaBar(discard = false) {
    const address = document.querySelector("#cellAddress");
    const input = document.querySelector("#formulaInput");
    if (!address || !input || document.activeElement === input || (hsBarEdited && !discard)) {
        return;
    }
    if (hsBarEdited) {
        hsBarEdited = false;
        hsRefreshSoon();
    }
    const info = hsFocusedInfo();
    if (!info) {
        address.value = "";
        input.value = "";
        return;
    }
    address.value = info.address;
    address.title = info.isPivotValue ? Object.values(hsCellCoords(info.node.data._r, info.field)).join(" / ") : "";
    const v = info.value;
    if (info.formula) {
        input.value = `=${info.formula.text}`;
    } else {
        input.value = v === null || v === undefined ? "" : (typeof v === "number" ? hsPlainNumber.format(v) : String(v));
    }
    input.readOnly = !info.editable;
    input.title = info.editable ? "" : (window.hsPivotMode ? "Read-only cell" : "");
}

function hsApplyFormulaBar() {
    const input = document.querySelector("#formulaInput");
    const info = hsFocusedInfo();
    if (!info || !info.editable) {
        return;
    }
    const oldValue = info.value;
    if (info.formula) {
        // Editing a formula cell changes the formula itself: every cell follows
        const f = info.formula;
        hsSaveFormula(f.dim, f.member, input.value, f.member)
            .catch(error => hsShowMessage(`Formula not saved: ${error.message}`, true))
            .finally(() => {
                // the user may be somewhere else by now: do not pull the next keys back here
                const now = gridApi.getFocusedCell();
                const here = !now || (now.rowIndex === info.rowIndex && now.column.getColId() === info.colId);
                const active = document.activeElement;
                if (here && (active === document.body || active.closest("#hypersheet-grid"))) {
                    gridApi.setFocusedCell(info.rowIndex, info.colId);
                }
                hsUpdateFormulaBar();
            });
        gridApi.setFocusedCell(info.rowIndex, info.colId);
        return;
    }
    if (info.isPivotValue) {
        hsSetCellSilently(info.node, info.field, input.value);
        hsWriteCell(info.node, info.field, input.value, oldValue).then(() => hsUpdateFormulaBar());
    } else {
        info.node.setDataValue(info.colId, input.value);
    }
    gridApi.setFocusedCell(info.rowIndex, info.colId);
}

function hsSetupFormulaBar() {
    const input = document.querySelector("#formulaInput");
    const apply = document.querySelector("#applyFormulaButton");
    if (!input || !apply) {
        return;
    }
    input.addEventListener("keydown", event => {
        if (event.key === "Enter") {
            event.preventDefault();
            hsApplyFormulaBar();
            input.blur();
            hsUpdateFormulaBar(true);
        } else if (event.key === "Escape") {
            event.preventDefault();
            input.blur();
            hsUpdateFormulaBar(true);
            const info = hsFocusedInfo();
            if (info) {
                gridApi.setFocusedCell(info.rowIndex, info.colId);
            }
        }
    });
    input.addEventListener("input", () => { hsBarEdited = true; });
    input.addEventListener("blur", hsRefreshSoon);
    // the bar stays in edit mode while the button is held down (or let go outside it)
    apply.addEventListener("mousedown", event => event.preventDefault());
    apply.addEventListener("click", () => {
        hsApplyFormulaBar();
        input.blur();
        hsUpdateFormulaBar(true);
    });
}

// ---------------------------------------------------------------------------
// Right-click Copy / Paste
//
// Browsers grey out "Paste" when you right-click something that is not a text
// field. Trick (also used by code editors): on right-click, put an invisible
// textarea under the mouse and focus it, so the browser's own menu offers
// Copy and Paste. Then we read what was pasted and write it into the cells.
// ---------------------------------------------------------------------------

function hsSetupContextMenuClipboard() {
    const gridElement = document.querySelector("#hypersheet-grid");
    if (!gridElement) {
        return;
    }
    const catcher = document.createElement("textarea");
    catcher.id = "hsClipboardCatcher";
    catcher.setAttribute("aria-hidden", "true");
    catcher.tabIndex = -1;
    document.body.appendChild(catcher);

    let restoreCell = null;

    function hide() {
        catcher.style.display = "none";
        catcher.value = "";
    }
    hide();

    gridElement.addEventListener("contextmenu", event => {
        if (!event.target.closest) {
            return;
        }
        const bounds = typeof getSelectionBounds === "function" ? getSelectionBounds() : null;
        const columns = hsDataColumns();
        const lastCol = columns.length - 1;
        const rowCount = gridApi.getDisplayedRowCount();
        const wholeRows = bounds && bounds.firstColumn === 0 && bounds.lastColumn === lastCol;
        const wholeCols = bounds && bounds.firstRow === 0 && bounds.lastRow === rowCount - 1;

        const header = event.target.closest(".ag-header-cell[col-id]");
        const cellEl = event.target.closest(".ag-cell");
        const rowEl = cellEl && cellEl.closest(".ag-row");

        if (header) {
            const colId = header.getAttribute("col-id");
            if (colId === "rowNumber") {
                // the corner: whole table
                if (!(wholeRows && wholeCols)) {
                    hsSelectAll();
                }
            } else {
                // a column header: that column, unless it is already in a whole-column selection
                const colIndex = columns.findIndex(c => c.getColId() === colId);
                const inside = wholeCols && colIndex >= bounds.firstColumn && colIndex <= bounds.lastColumn;
                if (!inside) {
                    hsSelectColumns(colId, colId);
                }
            }
        } else if (cellEl && rowEl) {
            const rowIndex = Number(rowEl.getAttribute("row-index"));
            const colId = cellEl.getAttribute("col-id");
            if (Number.isNaN(rowIndex) || !colId) {
                return;
            }
            if (colId === "rowNumber") {
                // a row number: that row, unless it is already in a whole-row selection
                const inside = wholeRows && rowIndex >= bounds.firstRow && rowIndex <= bounds.lastRow;
                if (!inside) {
                    hsSelectRows(rowIndex, rowIndex);
                }
            } else {
                // a cell: like Excel, right-clicking outside the selection selects that cell
                const colIndex = columns.findIndex(c => c.getColId() === colId);
                const inside = bounds && rowIndex >= bounds.firstRow && rowIndex <= bounds.lastRow &&
                    colIndex >= bounds.firstColumn && colIndex <= bounds.lastColumn;
                if (!inside) {
                    hsSetSelection(rowIndex, colId, rowIndex, colId);
                }
            }
        } else {
            return;
        }

        // Paste starts at the top-left of the selection, like Excel
        const sel = getSelectionBounds();
        if (!sel) {
            return;
        }
        const anchorCol = sel.displayedColumns[sel.firstColumn].getColId();
        gridApi.setFocusedCell(sel.firstRow, anchorCol);
        restoreCell = { rowIndex: sel.firstRow, colId: anchorCol };

        // Our own menu (cell-menu.js); Shift + right-click keeps the browser's menu below
        if (!event.shiftKey && window.hsShowCellMenu) {
            event.preventDefault();
            let where = "cell";
            if (header) where = header.getAttribute("col-id") === "rowNumber" ? "cell" : "column";
            else if (cellEl && cellEl.getAttribute("col-id") === "rowNumber") where = "row";
            window.hsShowCellMenu(event.clientX, event.clientY, where);
            return;
        }

        // Invisible textarea under the mouse, holding the selection for "Copy"
        const text = typeof buildSelectedCellsClipboardText === "function"
            ? (buildSelectedCellsClipboardText() || "")
            : "";
        Object.assign(catcher.style, {
            display: "block",
            left: `${event.clientX - 10}px`,
            top: `${event.clientY - 10}px`,
        });
        catcher.value = text || " ";
        catcher.focus();
        catcher.select();
        // Do not preventDefault: the browser shows its own menu for the textarea
    }, true);

    catcher.addEventListener("paste", event => {
        event.preventDefault();
        const text = event.clipboardData ? event.clipboardData.getData("text/plain") : "";
        const html = event.clipboardData ? event.clipboardData.getData("text/html") : "";
        hide();
        if (restoreCell) {
            gridApi.setFocusedCell(restoreCell.rowIndex, restoreCell.colId);
        }
        if (!text) {
            return;
        }
        hsPasteClipboard(text, html);
    });

    catcher.addEventListener("copy", () => {
        // the browser copies the textarea's selected text (the selected cells)
        setTimeout(() => {
            hide();
            if (restoreCell) {
                gridApi.setFocusedCell(restoreCell.rowIndex, restoreCell.colId);
            }
        }, 0);
    });

    catcher.addEventListener("blur", () => setTimeout(hide, 0));
    catcher.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            hide();
            if (restoreCell) {
                gridApi.setFocusedCell(restoreCell.rowIndex, restoreCell.colId);
            }
        }
    });
}

// ---------------------------------------------------------------------------
// Alignment (Left / Center / Right)
//
// Pivot view: alignment follows the ITEM, not the cell (Improv idea): set it on
// a Kâr Marjı cell and Kâr Marjı stays centered however the pivot is turned.
//   value cell  -> its measure (or, without one, its column item)
//   row label   -> its dimension (all Şube labels)
// Blank sheet: per cell, in memory (the blank sheet is not saved yet).
// ---------------------------------------------------------------------------

const hsBlankAlign = {};

function hsFormats() {
    const f = (hsState.model && hsState.model.formats) || {};
    f.members = f.members || {};
    f.dims = f.dims || {};
    f.numbers = f.numbers || {};
    return f;
}

// ---------------------------------------------------------------------------
// Number format (123 ▾): Workbook -> the measure / member of the cell (follows the item);
// Workbench -> the cell. Codes: app/services/numformats.py; drawing: hsFormatCode (sheet-formula.js).
// ---------------------------------------------------------------------------

const hsBlankNumber = {};
window.hsBlankNumberOf = (rowIndex, field) => hsBlankNumber[`${rowIndex}:${field}`] || null;

function hsNumberFormatOf(rowIndex, field) {
    if (!window.hsPivotMode) return hsBlankNumber[`${rowIndex}:${field}`] || null;
    const target = hsAlignTarget(rowIndex, field);
    if (!target || target.kind !== "member") return null;
    return (hsFormats().numbers[target.dim] || {})[target.member] || null;
}

const HS_NUMFMT_NAMES = {
    general: "General", int: "Number", dec2: "Number, 2 decimals", acc: "Accounting", pct0: "Percent",
    pct1: "Percent, 1 decimal", pct2: "Percent, 2 decimals", try: "Turkish lira", usd: "US dollar",
    eur: "Euro", k: "Thousands", m: "Millions",
};

async function hsApplyNumberFormat(code) {
    const cells = hsSelectedCells().filter(c => c.field !== "rowNumber");
    if (cells.length === 0) {
        hsShowMessage("Select cells first, then choose a format.", true);
        return;
    }
    if (!window.hsPivotMode) {
        cells.forEach(c => {
            const key = `${c.rowIndex}:${c.field}`;
            if (code === "general") delete hsBlankNumber[key]; else hsBlankNumber[key] = code;
        });
        window.hsSheetRecalc();
        hsShowMessage(`${HS_NUMFMT_NAMES[code]}: ${cells.length} cell${cells.length > 1 ? "s" : ""}`, false);
        return;
    }
    const f = JSON.parse(JSON.stringify(hsFormats()));
    const names = new Set();
    cells.forEach(c => {
        const t = hsAlignTarget(c.rowIndex, c.field);
        if (!t || t.kind !== "member") return;
        f.numbers[t.dim] = f.numbers[t.dim] || {};
        if (code === "general") delete f.numbers[t.dim][t.member]; else f.numbers[t.dim][t.member] = code;
        names.add(t.member);
    });
    if (names.size === 0) {
        hsShowMessage("Select number cells (not the labels), then choose a format.", true);
        return;
    }
    try {
        const saved = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/formats`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(f),
        });
        hsState.model.formats = saved;
        gridApi.refreshCells({ force: true });
        hsShowMessage(`${HS_NUMFMT_NAMES[code]}: ${[...names].join(", ")} (follows the item wherever it appears)`, false);
    } catch (error) {
        hsShowMessage(`Format not saved: ${error.message}`, true);
    }
}

function hsAlignTarget(rowIndex, field) {
    // Where the alignment of a pivot cell is stored: {kind: "dim"|"member", dim, member}
    if (field.startsWith("r")) {
        const dim = hsState.layout.rows[Number(field.slice(1))];
        return dim ? { kind: "dim", dim } : null;
    }
    if (!field.startsWith("c") || !hsState.lastResult) {
        return null;
    }
    const node = gridApi.getDisplayedRowAtIndex(rowIndex);
    if (!node || !node.data) {
        return null;
    }
    const coords = hsCellCoords(node.data._r, field);
    const measureDim = hsState.model.measure_dimension;
    if (measureDim && coords[measureDim]) {
        return { kind: "member", dim: measureDim, member: coords[measureDim] };
    }
    const colDims = hsState.layout.columns;
    if (colDims.length) {
        const dim = colDims[colDims.length - 1];
        return { kind: "member", dim, member: coords[dim] };
    }
    return null;
}

function hsAlignmentOf(rowIndex, field) {
    if (!window.hsPivotMode) {
        return hsBlankAlign[`${rowIndex}:${field}`] || null;
    }
    const target = hsAlignTarget(rowIndex, field);
    if (!target) {
        return null;
    }
    const f = hsFormats();
    return target.kind === "dim"
        ? f.dims[target.dim] || null
        : (f.members[target.dim] || {})[target.member] || null;
}

// Used by getCellSelectionClass (hypersheet.js) for every cell
window.hsAlignClass = function (params) {
    if (!params.colDef || params.node == null || params.node.rowIndex == null) {
        return "";
    }
    const field = params.colDef.field || params.column.getColId();
    const align = hsAlignmentOf(hsRowOfNode(params.node), field);
    return align ? `hs-align-${align}` : "";
};

// rowIndex: the row of the sheet; line: where it is on screen (they differ while a filter or a group is on)
function hsSelectedCells() {
    const cells = [];
    const bounds = typeof getSelectionBounds === "function" ? getSelectionBounds() : null;
    if (bounds) {
        for (let r = bounds.firstRow; r <= bounds.lastRow; r++) {
            for (let c = bounds.firstColumn; c <= bounds.lastColumn; c++) {
                const col = bounds.displayedColumns[c];
                hsRowsUnder(r).forEach(rowIndex => cells.push({ rowIndex, line: r, field: col.getColDef().field || col.getColId() }));
            }
        }
        if (cells.length) {
            return cells;
        }
    }
    const focused = gridApi.getFocusedCell();
    if (focused && focused.column) {
        hsRowsUnder(focused.rowIndex).forEach(rowIndex => cells.push({ rowIndex, line: focused.rowIndex, field: focused.column.getColDef().field || focused.column.getColId() }));
    }
    return cells;
}

function hsUpdateAlignButtons() {
    const focused = gridApi && gridApi.getFocusedCell();
    const align = focused && focused.column
        ? hsAlignmentOf(hsRowOf(focused.rowIndex), focused.column.getColDef().field || focused.column.getColId())
        : null;
    document.querySelectorAll(".align-button").forEach(btn => {
        btn.setAttribute("aria-pressed", String(btn.dataset.align === align));
    });
}

// The measures in the rows of a closed group: they are selected with it, as hidden rows in Excel
function hsHiddenMeasures(rowIndex) {
    const shown = hsState.lastResult, raw = hsState.rawResult;
    const at = hsState.layout.rows.indexOf(hsState.model.measure_dimension);
    const node = gridApi.getDisplayedRowAtIndex(rowIndex);
    const sub = node && node.data && node.data._sub;
    if (!(sub > 0) || at < sub || !raw || shown.open[node.data._r]) return [];
    const group = shown.row_headers[node.data._r].slice(0, sub);
    return [...new Set(raw.row_headers.filter(h => group.every((v, i) => v === h[i])).map(h => h[at]))];
}

async function hsApplyAlignment(align) {
    const cells = hsSelectedCells();
    if (cells.length === 0) {
        hsShowMessage("Select cells first, then choose an alignment.", true);
        return;
    }
    if (!window.hsPivotMode) {
        cells.forEach(c => { hsBlankAlign[`${c.rowIndex}:${c.field}`] = align; });
        gridApi.refreshCells({ force: true });
        hsUpdateAlignButtons();
        return;
    }
    const f = JSON.parse(JSON.stringify(hsFormats()));
    const names = new Set();
    cells.forEach(c => {
        hsHiddenMeasures(c.rowIndex).forEach(member => {
            const dim = hsState.model.measure_dimension;
            f.members[dim] = f.members[dim] || {};
            f.members[dim][member] = align;
            names.add(member);
        });
        const t = hsAlignTarget(c.rowIndex, c.field);
        if (!t) {
            return;
        }
        if (t.kind === "dim") {
            f.dims[t.dim] = align;
            names.add(`${t.dim} labels`);
        } else {
            f.members[t.dim] = f.members[t.dim] || {};
            f.members[t.dim][t.member] = align;
            names.add(t.member);
        }
    });
    if (names.size === 0) {
        return;
    }
    try {
        const saved = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/formats`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(f),
        });
        hsState.model.formats = saved;
        gridApi.refreshCells({ force: true });
        hsUpdateAlignButtons();
        const label = { left: "left", center: "center", right: "right" }[align];
        hsShowMessage(`Aligned ${label}: ${[...names].join(", ")} (follows the item wherever it appears)`, false);
    } catch (error) {
        hsShowMessage(`Alignment not saved: ${error.message}`, true);
    }
}

function hsSetupAlignment() {
    document.querySelectorAll(".align-button").forEach(btn => {
        // keep the grid selection: don't steal focus on mousedown
        btn.addEventListener("mousedown", event => event.preventDefault());
        btn.addEventListener("click", () => hsApplyAlignment(btn.dataset.align));
    });
    if (typeof gridApi !== "undefined" && gridApi) {
        gridApi.addEventListener("cellFocused", hsUpdateAlignButtons);
    }
}

// ---------------------------------------------------------------------------
// Select all: the corner above the row numbers (like Excel) and Ctrl+A
// ---------------------------------------------------------------------------

function hsSelectAll() {
    const columns = gridApi.getAllDisplayedColumns().filter(c => c.getColId() !== "rowNumber");
    const rowCount = gridApi.getDisplayedRowCount();
    if (!columns.length || !rowCount) {
        return;
    }
    selectionStartCell = { rowIndex: 0, columnId: columns[0].getColId() };
    selectionEndCell = { rowIndex: rowCount - 1, columnId: columns[columns.length - 1].getColId() };
    gridApi.setFocusedCell(0, columns[0].getColId());
    if (typeof refreshCellSelection === "function") {
        refreshCellSelection();
    }
}

function hsDataColumns() {
    return gridApi.getAllDisplayedColumns().filter(c => c.getColId() !== "rowNumber");
}

function hsSetSelection(startRow, startCol, endRow, endCol) {
    selectionStartCell = { rowIndex: startRow, columnId: startCol };
    selectionEndCell = { rowIndex: endRow, columnId: endCol };
    // focus the top-left cell: paste starts there, the formula bar shows it
    const columns = hsDataColumns().map(c => c.getColId());
    const firstCol = columns[Math.min(columns.indexOf(startCol), columns.indexOf(endCol))];
    gridApi.setFocusedCell(Math.min(startRow, endRow), firstCol);
    if (typeof refreshCellSelection === "function") {
        refreshCellSelection();
    }
}

function hsSelectRows(fromRow, toRow) {
    const columns = hsDataColumns();
    if (!columns.length) {
        return;
    }
    hsSetSelection(fromRow, columns[0].getColId(), toRow, columns[columns.length - 1].getColId());
}

function hsSelectColumns(fromColId, toColId) {
    const rowCount = gridApi.getDisplayedRowCount();
    const ids = hsDataColumns().map(c => c.getColId());
    if (!rowCount || !ids.includes(fromColId) || !ids.includes(toColId)) {
        return;
    }
    hsSetSelection(0, fromColId, rowCount - 1, toColId);
}

function hsSetupSelectAll() {
    const gridElement = document.querySelector("#hypersheet-grid");
    if (!gridElement) {
        return;
    }
    let rowAnchor = null;
    let colAnchor = null;
    gridElement.addEventListener("click", event => {
        if (!event.target.closest) {
            return;
        }
        if (event.target.closest(".ag-header-cell-resize")) {
            return; // resizing a column, not selecting it
        }
        const corner = event.target.closest('.ag-header-cell[col-id="rowNumber"]');
        if (corner) {
            hsSelectAll();
            return;
        }
        // Column header: select the whole column (Shift: several columns)
        const header = event.target.closest(".ag-header-cell[col-id]");
        if (header) {
            const colId = header.getAttribute("col-id");
            const from = event.shiftKey && colAnchor ? colAnchor : colId;
            colAnchor = event.shiftKey && colAnchor ? colAnchor : colId;
            hsSelectColumns(from, colId);
            return;
        }
        // Row number: select the whole row (Shift: several rows)
        const numberCell = event.target.closest('.ag-cell[col-id="rowNumber"]');
        const rowEl = numberCell && numberCell.closest(".ag-row");
        if (rowEl) {
            const rowIndex = Number(rowEl.getAttribute("row-index"));
            const from = event.shiftKey && rowAnchor !== null ? rowAnchor : rowIndex;
            rowAnchor = event.shiftKey && rowAnchor !== null ? rowAnchor : rowIndex;
            hsSelectRows(from, rowIndex);
        }
    });
    // On the whole page, as Ctrl+C (hypersheet.js): after a click on the toolbar the grid has no focus
    document.addEventListener("keydown", event => {
        const ctrl = event.ctrlKey || event.metaKey;
        if (!ctrl || event.altKey || event.key.toLowerCase() !== "a") {
            return;
        }
        if (typeof isTextEditorTarget === "function" && isTextEditorTarget(event.target)) {
            return; // inside a cell editor: select the text, not the sheet
        }
        if (document.querySelector(".modal-backdrop:not([hidden]), dialog[open]")) {
            return;
        }
        event.preventDefault();
        hsSelectAll();
    }, true);
}

// ---------------------------------------------------------------------------
// Saving
//
// Everything is saved to the .hyper file as you work: cell values, formulas,
// alignment and (since now) the pivot layout. The status at the top right
// says so; the Save button / Ctrl+S just makes sure nothing is pending.
// ---------------------------------------------------------------------------

const hsSave = { pending: 0, failed: false, layoutTimer: null };

function hsShowSaveStatus() {
    const el = document.querySelector("#saveStatus");
    if (!el) {
        return;
    }
    el.classList.remove("saved", "saving", "error", "unsaved");
    if (!hsState.file) {
        el.textContent = "";
    } else if (hsSave.pending > 0 || hsSave.layoutTimer) {
        el.textContent = "Working…";
        el.classList.add("saving");
    } else if (hsSave.failed) {
        el.textContent = "Change not applied";
        el.classList.add("error");
    } else if (hsDisk.dirty.has(hsState.file)) {
        el.textContent = "● Unsaved changes";
        el.classList.add("unsaved");
    } else {
        el.textContent = "Saved on your computer ✓";
        el.classList.add("saved");
    }
}

function hsSaveStarted(file) {
    hsSave.pending += 1;
    if (file) {
        hsDisk.dirty.add(file);
    }
    hsShowSaveStatus();
}

function hsSaveFinished(ok) {
    hsSave.pending = Math.max(0, hsSave.pending - 1);
    hsSave.failed = !ok;
    hsShowSaveStatus();
}

async function hsSaveLayoutNow() {
    if (hsSave.layoutTimer) {
        clearTimeout(hsSave.layoutTimer);
        hsSave.layoutTimer = null;
    }
    if (!hsState.file || !hsState.layout) {
        return;
    }
    try {
        await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/layout`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(hsState.layout),
        });
    } catch (error) {
        hsShowMessage(`Layout not saved: ${error.message}`, true);
    }
}

function hsScheduleLayoutSave() {
    if (!hsState.file) {
        return;
    }
    if (hsSave.layoutTimer) {
        clearTimeout(hsSave.layoutTimer);
    }
    hsSave.layoutTimer = setTimeout(hsSaveLayoutNow, 400);
    hsShowSaveStatus();
}

// ---------------------------------------------------------------------------
// File → Open / Save / Save as: workbooks live on the user's own computer.
// HyperSheet runs in this browser (browser-backend.js); nothing is sent to a server.
// Overwriting the picked file needs Chrome / Edge (File System Access); elsewhere Save downloads.
// ---------------------------------------------------------------------------

const hsDisk = { handles: {}, dirty: new Set() };
const HS_FILE_TYPES = [{ description: "HyperSheet workbook", accept: { "application/octet-stream": [".hyper"] } }];

function hsSafeName(fileName) {
    const stem = fileName.replace(/\.hyper$/i, "").replace(/[^\p{L}\p{N}_\- .()]/gu, "_").trim();
    return (stem.startsWith(".") ? "_" + stem : stem).slice(0, 100) || "Workbook";
}

async function hsPickFileToOpen() {
    if (window.showOpenFilePicker) {
        const [handle] = await window.showOpenFilePicker({ types: HS_FILE_TYPES });
        return { handle, file: await handle.getFile() };
    }
    return new Promise((resolve, reject) => {
        const input = document.createElement("input");
        input.type = "file";
        input.accept = ".hyper";
        input.onchange = () => (input.files[0] ? resolve({ handle: null, file: input.files[0] }) : reject(new DOMException("", "AbortError")));
        input.click();
    });
}

async function hsOpenFromDisk() {
    let picked;
    try {
        picked = await hsPickFileToOpen();
    } catch (error) {
        if (error.name !== "AbortError") hsShowMessage(`Could not open: ${error.message}`, true);
        return;
    }
    await hsLoadPicked(picked);
}

// Recent list entry -> ask Chrome for permission again (it forgets after the tab closes), read, open.
async function hsOpenRecent(name) {
    const entry = (await hsRecentList()).find(r => r.name === name);
    if (!entry) return;
    try {
        const handle = entry.handle;
        if ((await handle.queryPermission({ mode: "readwrite" })) !== "granted"
            && (await handle.requestPermission({ mode: "readwrite" })) !== "granted") {
            hsShowMessage(`Permission to open ${handle.name} was not given.`, true);
            return;
        }
        await hsLoadPicked({ handle, file: await handle.getFile() });
    } catch (error) {
        if (error.name === "NotFoundError") {
            await hsRecentRemove(name);
            await hsRefreshFileList(hsState.file || undefined);
            hsShowMessage(`${entry.fileName || name} is no longer there (moved or deleted). Removed it from the recent list.`, true);
        } else {
            hsShowMessage(`Could not open ${entry.fileName || name}: ${error.message || error}`, true);
        }
    }
}

async function hsLoadPicked(picked) {
    const name = hsSafeName(picked.file.name);
    if (hsDisk.dirty.has(name) && !confirm(`"${name}" is already open with unsaved changes. Replace it with the file from disk?`)) {
        return;
    }
    hsShowMessage("", false);
    try {
        await hsWait("Opening…", async () => {
            const bytes = new Uint8Array(await picked.file.arrayBuffer());
            await window.hsBackend.putWorkbook(name, bytes);
            if (picked.handle) hsDisk.handles[name] = picked.handle; else delete hsDisk.handles[name];
            hsDisk.dirty.delete(name);
            if (picked.handle) await hsRecentAdd(name, picked.handle);
            await hsRefreshFileList(name);
            hsUndoForget(name); // may have replaced a workbook of the same name
            await hsOpenFile(name);
        });
        hsShowMessage(picked.handle
            ? `Opened ${picked.file.name} from your computer.`
            : `Opened ${picked.file.name}. This browser cannot write files back: Save will download a copy.`, false);
    } catch (error) {
        const text = String(error.message || error);
        hsShowMessage(text.includes("version")
            ? `${picked.file.name} was saved by a newer HyperSheet engine and cannot be opened here yet.`
            : `Could not open ${picked.file.name}: ${text}`, true);
    }
}

async function hsWriteHandle(handle, bytes) {
    if (handle.queryPermission && (await handle.queryPermission({ mode: "readwrite" })) !== "granted") {
        if ((await handle.requestPermission({ mode: "readwrite" })) !== "granted") {
            throw new Error("Permission to write the file was not given");
        }
    }
    const writable = await handle.createWritable();
    await writable.write(bytes);
    await writable.close();
}

function hsDownload(bytes, fileName) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([bytes], { type: "application/octet-stream" }));
    link.download = fileName;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

async function hsSaveToDisk(asNew) {
    if (!hsState.file && window.hsView === "workbench") {
        hsShowMessage("This is the Workbench: click Make a Model first, then save the workbook.", true);
        return;
    }
    if (!hsState.file) {
        hsShowMessage("Open or import a workbook first.", true);
        return;
    }
    await hsSaveLayoutNow();
    for (let i = 0; i < 50 && hsSave.pending > 0; i++) {
        await new Promise(resolve => setTimeout(resolve, 100));
    }
    let name = hsState.file;
    try {
        let handle = asNew ? null : hsDisk.handles[name];
        if (!handle && window.showSaveFilePicker) {
            handle = await window.showSaveFilePicker({ suggestedName: `${name}.hyper`, types: HS_FILE_TYPES });
        }
        if (handle && handle.name) {
            const wanted = hsSafeName(handle.name);
            if (wanted !== name && !(hsState.files || []).some(f => f.name === wanted)) {
                name = await window.hsBackend.renameWorkbook(name, wanted);
                hsDisk.dirty.delete(hsState.file);
                delete hsDisk.handles[hsState.file];
                // same workbook, new name: the open groups stay open
                hsGroups.key = hsGroups.key.replace(hsState.file + HS_SEP, () => name + HS_SEP);
                hsUndoRename(hsState.file, name);
                hsState.file = name;
                [hsState.lastResult, hsState.rawResult].forEach(r => { if (r) r.file = name; });
                await hsRefreshFileList(name);
                if (typeof setPageTitle === "function") setPageTitle(name);
            }
        }
        const bytes = await hsWait("Saving…", async () => {
            const content = await window.hsBackend.getWorkbook(name);
            if (handle) await hsWriteHandle(handle, content);
            return content;
        });
        if (handle) {
            hsDisk.handles[name] = handle;
            await hsRecentAdd(name, handle);
            hsShowMessage(`Saved ${handle.name || name + ".hyper"} on your computer.`, false);
        } else {
            hsDownload(bytes, `${name}.hyper`);
            hsShowMessage(`Downloaded ${name}.hyper (this browser cannot overwrite files: use Chrome or Edge to save in place).`, false);
        }
        hsDisk.dirty.delete(name);
    } catch (error) {
        if (error.name === "AbortError") return;
        hsShowMessage(`Could not save: ${error.message || error}`, true);
    }
    hsShowSaveStatus();
}

async function hsSaveAll() {
    return hsSaveToDisk(false);
}

function hsSetupSaving() {
    const button = document.querySelector("#saveButton");
    if (button) {
        button.addEventListener("click", () => hsSaveToDisk(false));
    }
    document.addEventListener("keydown", event => {
        const ctrl = event.ctrlKey || event.metaKey;
        if (ctrl && event.key.toLowerCase() === "s") {
            event.preventDefault(); // not the browser's "save page" dialog
            hsSaveToDisk(event.shiftKey);
        }
        if (ctrl && !event.shiftKey && event.key.toLowerCase() === "o") {
            event.preventDefault();
            hsOpenFromDisk();
        }
    });
    window.addEventListener("beforeunload", event => {
        if (!hsBench.leaving && (hsDisk.dirty.size > 0 || hsSave.pending > 0 || hsBenchHasData())) {
            event.preventDefault();
            event.returnValue = "";
        }
    });
}

// ---------------------------------------------------------------------------
// Browser storage on this computer (IndexedDB), never the server:
// - "recent": file handles of workbooks opened/saved here (names + where they are, no data)
// - "stash": open workbooks kept for a moment while you visit Market Data and come back;
//   deleted as soon as they are restored.
// - "bench": the Workbench sheets, kept the same way (one record per browser tab).
// ---------------------------------------------------------------------------

const HS_RECENT_MAX = 10;

function hsIdb() {
    return new Promise((resolve, reject) => {
        const request = indexedDB.open("hypersheet", 2);
        request.onupgradeneeded = () => {
            const db = request.result;
            if (!db.objectStoreNames.contains("recent")) db.createObjectStore("recent", { keyPath: "name" });
            if (!db.objectStoreNames.contains("stash")) db.createObjectStore("stash", { keyPath: "name" });
            if (!db.objectStoreNames.contains("bench")) db.createObjectStore("bench", { keyPath: "id" });
        };
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
}

async function hsIdbRun(storeName, mode, work) {
    const db = await hsIdb();
    return new Promise((resolve, reject) => {
        const tx = db.transaction(storeName, mode);
        const request = work(tx.objectStore(storeName));
        let result;
        if (request) request.onsuccess = () => { result = request.result; };
        tx.oncomplete = () => { db.close(); resolve(result); };
        tx.onerror = tx.onabort = () => { db.close(); reject(tx.error); };
    });
}

async function hsRecentList() {
    if (!window.indexedDB || !window.showOpenFilePicker) return [];
    try {
        const all = (await hsIdbRun("recent", "readonly", store => store.getAll())) || [];
        return all.sort((a, b) => b.opened - a.opened).slice(0, HS_RECENT_MAX);
    } catch (error) {
        console.warn("Recent list unavailable", error);
        return [];
    }
}

async function hsRecentAdd(name, handle) {
    if (!window.indexedDB || !handle) return;
    try {
        await hsIdbRun("recent", "readwrite", store => store.put({ name, fileName: handle.name, handle, opened: Date.now() }));
        const all = (await hsIdbRun("recent", "readonly", store => store.getAll())) || [];
        const old = all.sort((a, b) => b.opened - a.opened).slice(HS_RECENT_MAX);
        if (old.length) await hsIdbRun("recent", "readwrite", store => { old.forEach(r => store.delete(r.name)); });
    } catch (error) {
        console.warn("Could not update the recent list", error);
    }
}

async function hsRecentRemove(name) {
    try {
        await hsIdbRun("recent", "readwrite", store => store.delete(name));
    } catch (error) {
        console.warn(error);
    }
}

// Leaving for Market Data: keep the open workbooks (with unsaved changes) in this browser.
async function hsStashAndGo(url) {
    try {
        await hsSaveLayoutNow();
        for (let i = 0; i < 50 && hsSave.pending > 0; i++) {
            await new Promise(resolve => setTimeout(resolve, 100));
        }
        const items = [];
        for (const f of hsState.files || []) {
            items.push({
                name: f.name,
                bytes: await window.hsBackend.getWorkbook(f.name),
                dirty: hsDisk.dirty.has(f.name),
                handle: hsDisk.handles[f.name] || null,
                current: f.name === hsState.file,
            });
        }
        await hsIdbRun("stash", "readwrite", store => {
            store.clear();
            items.forEach(item => store.put(item));
        });
        await hsStashBench();
        hsDisk.dirty.clear(); // kept in the stash, so no "unsaved changes" warning
    } catch (error) {
        console.error(error);
        if (!confirm(`Could not keep your open workbooks while you leave (${error.message || error}). Leave anyway? Unsaved changes will be lost.`)) {
            return;
        }
        hsDisk.dirty.clear();
    }
    hsBench.leaving = true;
    if (url) window.location.href = url; else window.location.reload();
}

// Coming back: put the kept workbooks back and forget the stash. Returns the workbook to show.
async function hsRestoreStash() {
    if (!window.indexedDB || !window.hsBackend) return null;
    let items = [];
    try {
        items = (await hsIdbRun("stash", "readonly", store => store.getAll())) || [];
    } catch (error) {
        return null;
    }
    if (!items.length) return null;
    let current = null;
    try {
        for (const item of items) {
            await window.hsBackend.putWorkbook(item.name, item.bytes);
            if (item.handle) hsDisk.handles[item.name] = item.handle;
            if (item.dirty) hsDisk.dirty.add(item.name);
            if (item.current) current = item.name;
        }
    } catch (error) {
        hsShowMessage(`Could not bring back your open workbooks: ${error.message || error}`, true);
    }
    try {
        await hsIdbRun("stash", "readwrite", store => store.clear());
    } catch (error) {
        console.warn(error);
    }
    return current || items[0].name;
}

function hsSetupMarketLinks() {
    // The HyperSheet logo reloads the page (Yuri, 9 Dec). Open workbooks, unsaved changes
    // and the Workbench are kept the same way as on a visit to Market Data.
    const logo = document.querySelector(".logo-reload");
    if (logo) {
        const reload = () => hsStashAndGo(null);
        logo.addEventListener("click", reload);
        logo.addEventListener("keydown", event => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                reload();
            }
        });
    }
    document.addEventListener("click", event => {
        const link = event.target.closest && event.target.closest('a[href="/market-network"]');
        if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
        event.preventDefault();
        hsStashAndGo(link.getAttribute("href"));
    });
}

// ---------------------------------------------------------------------------
// Workbench: the user prepares data with no file of their own (type or paste a table).
// "Make a Model" sends the sheet through the same import / X-ray as an Excel file.
// A file the user already has never comes here: Import data -> Workbook directly.
// ---------------------------------------------------------------------------

// Sheets: { name, rows, numbers, align, marks, styles, cond, columns, report }. The one you see is
// sheets[active]; its rows are in hsBench.rows and its formats in hsBlankNumber / hsBlankAlign / …
const hsBench = { rows: null, lastFile: null, leaving: false, sheets: [{ name: "Sheet 1" }], active: 0 };
const HS_BENCH_HINT = "Workbench: type or paste a table into the sheet. <b>Make a Model</b> turns it into a workbook.<br><br>"
    + "Have a file already? Use <b>Import data</b>: it goes straight to the Workbook.";
window.hsView = "workbook";

function hsBenchFields() {
    return createEmptyColumns().map(c => c.field);
}

function hsRowsHaveData(rows) {
    return Boolean(rows) && rows.some(r => r && Object.values(r).some(v => String(v ?? "").trim() !== ""));
}

function hsCaptureBench() {
    if (window.hsView !== "workbench" || window.hsPivotMode || !gridApi) return;
    gridApi.stopEditing(); // what is being typed is part of the sheet too
    const rows = [];
    hsEachSheetRow(row => rows.push({ ...row }));     // the hidden ones too
    hsBench.rows = rows;
}

function hsActiveSheetHasData() {
    hsCaptureBench();
    return hsRowsHaveData(hsBench.rows);
}

function hsBenchHasData() {
    return hsActiveSheetHasData() || hsBench.sheets.some((s, i) => i !== hsBench.active && hsRowsHaveData(s.rows));
}

function hsBenchFormatMaps() {
    return { numbers: hsBlankNumber, align: hsBlankAlign, marks: hsBlankMarks, styles: window.hsBlankStyle || {}, cond: window.hsBlankCond || {} };
}

// Put what you see into its sheet
function hsStoreSheet() {
    hsCaptureBench();
    const sheet = hsBench.sheets[hsBench.active];
    sheet.rows = hsBench.rows;
    Object.entries(hsBenchFormatMaps()).forEach(([key, map]) => { sheet[key] = { ...map }; });
    sheet.view = hsViewSpec();     // its filter and group
    return sheet;
}

// Make sheets[index] the one you see (hsShowBlankGrid draws it)
function hsLoadSheet(index) {
    hsBench.active = index;
    const sheet = hsBench.sheets[index];
    hsBench.rows = sheet.rows || null;
    Object.entries(hsBenchFormatMaps()).forEach(([key, map]) => {
        Object.keys(map).forEach(k => delete map[k]);
        Object.assign(map, sheet[key] || {});
    });
    hsSheetView = { ...hsEmptyView(), ...(sheet.view || {}) };
    EMPTY_COLUMN_COUNT = Math.max(DEFAULT_COLUMN_COUNT, sheet.columns || 0);
}

function hsDrawSheet() {
    selectionStartCell = null;
    selectionEndCell = null;
    if (window.hsView === "workbench") {
        hsShowBlankGrid(hsBench.rows, HS_BENCH_HINT);
        hsRenderSheetTabs();
        gridApi.ensureIndexVisible(0);
        focusFirstEditableCell();
    } else {
        hsShowWorkbench();
    }
}

function hsSwitchSheet(index) {
    if (index === hsBench.active) return;
    hsStoreSheet();
    hsLoadSheet(index);
    hsDrawSheet();
}

function hsSheetName(wanted) {
    const taken = new Set(hsBench.sheets.map(s => s.name.toLocaleLowerCase("tr-TR")));
    let name = wanted || "";
    for (let n = wanted ? 2 : 1; !name || taken.has(name.toLocaleLowerCase("tr-TR")); n++) {
        name = wanted ? `${wanted} (${n})` : `Sheet ${n}`;
    }
    return name;
}

// A new sheet beside the others; nothing that is already there is replaced.
function hsAddSheet(sheet) {
    hsStoreSheet();
    hsBench.sheets.push({ ...sheet, name: hsSheetName(sheet.name) });
    hsLoadSheet(hsBench.sheets.length - 1);
    hsDrawSheet();
}

function hsRemoveSheet(index) {
    hsStoreSheet();
    hsBench.sheets.splice(index, 1);
    if (!hsBench.sheets.length) hsBench.sheets.push({ name: "Sheet 1" });
    hsLoadSheet(Math.min(index < hsBench.active ? hsBench.active - 1 : hsBench.active, hsBench.sheets.length - 1));
    hsDrawSheet();
}

async function hsCloseSheet(index) {
    hsStoreSheet();
    const sheet = hsBench.sheets[index];
    if (hsRowsHaveData(sheet.rows) && !(await hsDialog({
        title: `Close "${sheet.name}"?`, text: "What is on this sheet will be lost.", okText: "Close sheet", danger: true,
    }))) return;
    hsRemoveSheet(hsBench.sheets.indexOf(sheet));
}

async function hsRenameSheet(index) {
    const sheet = hsBench.sheets[index];
    const name = await hsDialog({ title: "Rename sheet", input: { value: sheet.name }, okText: "Rename" });
    if (!name || name === sheet.name) return;
    sheet.name = "";
    sheet.name = hsSheetName(name);
    hsRenderSheetTabs();
}

function hsRenderSheetTabs() {
    const box = document.querySelector("#benchTabs");
    box.hidden = window.hsView !== "workbench";
    box.innerHTML = hsBench.sheets.map((s, i) => `
        <span class="bench-tab ${i === hsBench.active ? "active" : ""}">
            <button type="button" class="bench-tab-name" data-sheet="${i}" aria-pressed="${i === hsBench.active}" title="Double-click to rename">${hsEscape(s.name)}</button>
            <button type="button" class="bench-tab-close" data-close="${i}" aria-label="Close ${hsEscape(s.name)}" title="Close sheet">×</button>
        </span>`).join("") + '<button type="button" class="bench-tab-add" title="New sheet" aria-label="New sheet">+</button>';
    if (window.hsShowUntangleReport) {
        window.hsShowUntangleReport(window.hsView === "workbench" ? hsBench.sheets[hsBench.active].report : null);
    }
}

function hsSetupSheetTabs() {
    const box = document.querySelector("#benchTabs");
    box.addEventListener("click", event => {
        const button = event.target.closest("button");
        if (!button) return;
        if (button.dataset.close !== undefined) hsCloseSheet(Number(button.dataset.close));
        else if (button.dataset.sheet !== undefined) hsSwitchSheet(Number(button.dataset.sheet));
        else hsAddSheet({});
    });
    box.addEventListener("dblclick", event => {
        const button = event.target.closest("[data-sheet]");
        if (button) hsRenameSheet(Number(button.dataset.sheet));
    });
}

function hsSetView(view) {
    window.hsView = view;
    document.querySelectorAll(".main-menu a[data-view]").forEach(a => a.classList.toggle("active", a.dataset.view === view));
    document.querySelector("#benchBar").hidden = view !== "workbench";
    hsCloseFilter();
    hsRenderSheetTabs();
    const hash = view === "workbench" ? "#workbench" : "";
    if (window.location.hash !== hash) {
        window.history.replaceState(null, "", window.location.pathname + hash);
    }
}

// Blank Excel-like sheet (Workbench, or Workbook with nothing open)
function hsShowBlankGrid(rows, hint) {
    gridApi.stopEditing(); // a number still being typed is saved in the table it was typed in
    window.hsPivotMode = false;
    hsPivotRequestId += 1; // a table still on its way must not cover this sheet
    hsState.file = null;
    hsState.model = null;
    hsState.lastResult = null;
    hsState.writable = false;
    window.hsSideTable(null);
    document.querySelector("#pivotZones").hidden = true;
    document.querySelector("#hyperFileSelect").value = "";
    document.querySelector("#exportExcelButton").disabled = true;
    document.querySelector("#measureList").innerHTML = "";
    hsRenderDatePanelEmpty(HS_DATE_HINT_NONE);
    document.querySelector("#dimensionList").innerHTML = `<p class="hint">${hint}</p>`;
    gridApi.setGridOption("columnDefs", createGridColumns(createEmptyColumns()));
    hsViewShow(rows || createEmptyRows(EMPTY_ROW_COUNT));
    if (rows) { // the new columns start at 64 px again; wait until the cells are drawn
        setTimeout(() => {
            if (window.hsPivotMode || hsBench.rows !== rows) return; // another table came meanwhile
            const used = new Set();
            rows.forEach(row => Object.keys(row).forEach(f => { if (String(row[f] ?? "") !== "") used.add(f); }));
            hsFitColumns([...used].filter(f => gridApi.getColumn(f)), 0, rows.length - 1);
        }, 0);
    }
    if (window.hsView !== "workbench") hsUndoForget(""); // this sheet always starts empty
    hsShowSaveStatus();
}

function hsShowWorkbench() {
    if (window.hsView === "workbench") return;
    if (hsState.file) hsBench.lastFile = hsState.file;
    gridApi.stopEditing(); // before the view changes: Ctrl+Z keeps each table's steps apart
    hsSetView("workbench");
    hsShowBlankGrid(hsBench.rows, HS_BENCH_HINT);
    hsRenderDatePanelEmpty(HS_DATE_HINT_NONE);
    if (typeof setPageTitle === "function") setPageTitle("Workbench");
    hsShowMessage("", false);
    if (typeof focusFirstEditableCell === "function") focusFirstEditableCell();
}

// Leaving the Workbench keeps what was typed there for later.
function hsLeaveWorkbench() {
    hsCaptureBench();
    hsSetView("workbook");
}

async function hsShowWorkbook() {
    if (window.hsView !== "workbench") return;
    hsLeaveWorkbench();
    const files = hsState.files || [];
    const target = files.some(f => f.name === hsBench.lastFile) ? hsBench.lastFile : (files[0] || {}).name;
    if (target) {
        await hsOpenFile(target);
    } else {
        hsShowBlankGrid(null, "Import a data file or open an existing workbook above.");
        if (typeof setPageTitle === "function") setPageTitle("");
    }
}

function hsNewWorkbench() {
    if (hsActiveSheetHasData()) hsAddSheet({}); else hsShowWorkbench();
}

// "1,000" and nothing in the table says whether that is a thousand or one: the decimal mark, or null (Cancel)
async function hsAskMark({ text, mark, column }) {
    const name = mark === "," ? "comma" : "point", other = mark === "," ? "." : ",";
    const whole = text.replace(mark, "");
    const answer = await hsDialog({
        title: `What does the ${name} mean in "${text}"?`,
        text: `${column ? `Column "${column}". ` : ""}The table does not show it clearly. `
            + `Thousands: "${text}" is read as ${whole}. Decimals: the digits after the ${name} are a fraction.`,
        okText: "Thousands", altText: "Decimals",
    });
    return answer === "alt" ? mark : answer ? other : null;
}

async function hsBenchToModel() {
    hsCaptureBench();
    const fields = hsBenchFields();
    const rows = (hsBench.rows || []).map((r, i) => fields.map(f => {
        const text = String((r || {})[f] ?? "");
        const settled = hsBlankMarks[`${i}:${f}`];     // settled when it was pasted: not asked again
        const thousands = settled && settled.text === text && !text.includes(settled.mark);
        return thousands && window.hsBlankNumberOf(i, f) !== "text" ? hsUnmistakable(text, settled.mark) : text;
    }));
    let last = rows.length;
    while (last > 0 && !rows[last - 1].some(v => v.trim())) last--;
    let width = 0;
    rows.slice(0, last).forEach(r => {
        for (let i = r.length - 1; i >= 0; i--) {
            if (r[i].trim()) { width = Math.max(width, i + 1); break; }
        }
    });
    if (!last || !width) {
        hsShowMessage("The Workbench is empty: type or paste a table first.", true);
        return;
    }
    const hidden = hsViewLive() ? hsSheetView.hidden.size : 0, all = hsSheetView.last - hsSheetView.head;
    if (hidden && !(await hsDialog({
        title: "The model gets all rows",
        text: `The filter shows ${(all - hidden).toLocaleString("tr-TR")} of ${all.toLocaleString("tr-TR")} rows. The model is made from all of them, the hidden rows too.`,
        okText: "Make a Model",
    }))) return;
    const button = document.querySelector("#benchToModel");
    button.disabled = true;
    hsShowMessage("", false);
    try {
        const send = decimal => hsWait("Making a model…", () => hsFetchJson(`${HS_API}/import/workbench`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                decimal,
                name: /^Sheet \d+$/.test(hsBench.sheets[hsBench.active].name) ? "Workbench" : hsBench.sheets[hsBench.active].name,
                rows: rows.slice(0, last).map(r => r.slice(0, width)),
                formats: hsBenchFormats(fields, last, width),
                ...(window.hsBenchStyles ? window.hsBenchStyles(fields, last, width) : {}),
            }),
        }));
        let preview = await send(null);
        if (preview.ask_mark) {
            const decimal = await hsAskMark(preview.ask_mark);
            if (!decimal) {
                hsShowMessage("", false);
                return;
            }
            preview = await send(decimal);
        }
        hsState.importSession = preview;
        hsRenderImportDialog(preview, null);
        hsShowMessage("", false);
    } catch (error) {
        hsShowMessage(`Could not make a model: ${error.message}`, true);
    } finally {
        button.disabled = false;
    }
}

// ---------------------------------------------------------------------------
// Workbench templates: a ready table with example numbers and formulas (Excel style),
// periods from the calendar, so Make a Model puts it on the calendar by itself.
// Example numbers are only examples: the message says so.
// ---------------------------------------------------------------------------

function hsColLetter(i) {   // 0 -> A
    let s = "", n = i + 1;
    while (n > 0) { const m = (n - 1) % 26; s = String.fromCharCode(65 + m) + s; n = Math.floor((n - 1) / 26); }
    return s;
}

function hsTemplate(kind) {
    const y = new Date().getFullYear();
    const months = HS_MONTHS_TR.map(m => `${m} ${y}`);
    const t = { rows: [], formats: {}, styles: {} };
    // rows: [label, value(colIndex 1..n, letter) or formula builder]
    const build = (periods, spec) => {
        t.rows.push(["Kalem", ...periods]);
        // header: bold with a line under it; result rows (formulas): bold label
        for (let i = 1; i <= periods.length + 1; i++) t.styles[`0:col_${i}`] = { b: true, bd: "b" };
        spec.forEach(([label, cell, fmt], r) => {
            const row = [label];
            periods.forEach((_, i) => {
                const L = hsColLetter(i + 1);
                const prev = i > 0 ? hsColLetter(i) : null;
                row.push(typeof cell === "function" ? cell(L, i, prev) : (cell === null ? "" : String(cell)));
                if (fmt) t.formats[`${r + 1}:col_${i + 2}`] = fmt;
            });
            if (String(row[row.length - 1] || "").startsWith("=")) t.styles[`${r + 1}:col_1`] = { b: true };
            t.rows.push(row);
        });
    };
    const grow = (base, pct) => (L, i) => String(Math.round(base * Math.pow(1 + pct, i)));
    if (kind === "budget") {
        // rows (1-based): 2 Gelir, 3 SMM, 4 Brüt kâr, 5 Personel, 6 Kira, 7 Pazarlama, 8 Diğer, 9 Faaliyet kârı, 10 Brüt marj, 11 Faaliyet marjı
        build(months, [
            ["Gelir", grow(1000000, 0.02), "int"],
            ["Satılan malın maliyeti", grow(600000, 0.02), "int"],
            ["Brüt kâr", L => `=${L}2-${L}3`, "int"],
            ["Personel", () => "180000", "int"],
            ["Kira", () => "40000", "int"],
            ["Pazarlama", () => "30000", "int"],
            ["Diğer giderler", () => "20000", "int"],
            ["Faaliyet kârı", L => `=${L}4-${L}5-${L}6-${L}7-${L}8`, "int"],
            ["Brüt kâr marjı", L => `=IF(${L}2=0,0,${L}4/${L}2)`, "pct1"],
            ["Faaliyet kâr marjı", L => `=IF(${L}2=0,0,${L}9/${L}2)`, "pct1"],
        ]);
    } else if (kind === "sales") {
        build(months, [
            ["Adet", grow(500, 0.03), "int"],
            ["Birim fiyat", () => "1250", "int"],
            ["Brüt ciro", L => `=${L}2*${L}3`, "int"],
            ["İskonto oranı", () => "0,05", "pct1"],
            ["İskonto", L => `=${L}4*${L}5`, "int"],
            ["Net ciro", L => `=${L}4-${L}6`, "int"],
        ]);
    } else if (kind === "staff") {
        build(months, [
            ["Kişi sayısı", () => "12", "int"],
            ["Ortalama brüt maaş", () => "60000", "int"],
            ["Brüt maaş toplamı", L => `=${L}2*${L}3`, "int"],
            ["İşveren payı oranı", () => "0,2", "pct1"],
            ["İşveren payı", L => `=${L}4*${L}5`, "int"],
            ["Yan haklar", () => "45000", "int"],
            ["Toplam personel maliyeti", L => `=${L}4+${L}6+${L}7`, "int"],
        ]);
    } else if (kind === "cashflow") {
        const now = new Date();
        const weeks = [];
        for (let i = 0; i < 13; i++) {
            const d = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate() + 7 * i));
            weeks.push(hsDateLabels(d.toISOString().slice(0, 10)).Week);
        }
        // 2 Açılış, 3 Tahsilatlar, 4 Diğer girişler, 5 Toplam giriş, 6 Tedarikçi, 7 Maaşlar, 8 Kira,
        // 9 Vergi, 10 Diğer çıkışlar, 11 Toplam çıkış, 12 Net nakit akışı, 13 Kapanış
        build(weeks, [
            ["Açılış nakdi", (L, i, prev) => (i === 0 ? "500000" : `=${prev}13`), "int"],
            ["Tahsilatlar", () => "250000", "int"],
            ["Diğer girişler", () => "10000", "int"],
            ["Toplam giriş", L => `=${L}3+${L}4`, "int"],
            ["Tedarikçi ödemeleri", () => "150000", "int"],
            ["Maaşlar", (L, i) => (i % 4 === 3 ? "180000" : "0"), "int"],
            ["Kira", (L, i) => (i % 4 === 0 ? "40000" : "0"), "int"],
            ["Vergi", () => "15000", "int"],
            ["Diğer çıkışlar", () => "20000", "int"],
            ["Toplam çıkış", L => `=${L}6+${L}7+${L}8+${L}9+${L}10`, "int"],
            ["Net nakit akışı", L => `=${L}5-${L}11`, "int"],
            ["Kapanış nakdi", L => `=${L}2+${L}12`, "int"],
        ]);
    }
    return t;
}

const HS_TEMPLATE_NAMES = { budget: "Budget, 12 months", cashflow: "Cash flow, 13 weeks", sales: "Sales plan, 12 months", staff: "Staff cost, 12 months" };

function hsLoadTemplate(kind) {
    const t = hsTemplate(kind);
    if (!t.rows.length) return;
    const fields = hsBenchFields();
    const rows = createEmptyRows(EMPTY_ROW_COUNT);
    t.rows.forEach((r, i) => r.forEach((v, j) => { rows[i][fields[j]] = v; }));
    const sheet = { name: HS_TEMPLATE_NAMES[kind], rows, numbers: t.formats, styles: t.styles };
    const replace = hsActiveSheetHasData() ? -1 : hsBench.active;    // an empty sheet makes room for the template
    hsAddSheet(sheet);
    if (replace >= 0) hsRemoveSheet(replace);
    const widths = [{ key: "col_1", newWidth: 190 }];
    for (let j = 2; j <= t.rows[0].length; j++) widths.push({ key: `col_${j}`, newWidth: 96 });
    gridApi.setColumnWidths(widths);
    hsShowMessage(`${HS_TEMPLATE_NAMES[kind]}: the numbers are only examples — write your own over them. `
        + "Rows like Brüt kâr are formulas (click a cell to see it above). When it is ready: Make a Model.", false);
}

// Number formats of the Workbench cells, for the Excel file Make a Model writes: {"row,col": code}
function hsBenchFormats(fields, rowCount, width) {
    const out = {};
    Object.entries(hsBlankNumber).forEach(([key, code]) => {
        const [r, field] = key.split(":");
        const c = fields.indexOf(field);
        if (Number(r) < rowCount && c >= 0 && c < width) out[`${r},${c}`] = code;
    });
    return out;
}

// Visiting Market Data: keep the Workbench sheets in this browser (IndexedDB: a big sheet does
// not fit in sessionStorage). An error here stops the visit (hsStashAndGo), nothing is dropped.
async function hsStashBench() {
    hsStoreSheet();
    const id = String(Date.now()) + Math.random();
    const sheets = hsBench.sheets.map(sheet => {
        const cells = [];
        (sheet.rows || []).forEach((r, i) => Object.entries(r || {}).forEach(([field, v]) => {
            if (field.startsWith("col_") && v !== undefined && v !== null && String(v) !== "") cells.push([i, field, v]);
        }));
        return { ...sheet, rows: null, rowCount: (sheet.rows || []).length, cells };
    });
    await hsIdbRun("bench", "readwrite", store => {
        store.delete(IDBKeyRange.upperBound(String(Date.now() - 7 * 86400000)));   // left behind by a closed tab
        store.put({ id, view: window.hsView, lastFile: hsBench.lastFile, active: hsBench.active, sheets });
    });
    window.sessionStorage.setItem("hs-bench-id", id);
}

async function hsRestoreBench() {
    const id = window.sessionStorage.getItem("hs-bench-id");
    if (!id) return;
    try {
        const saved = await hsIdbRun("bench", "readonly", store => store.get(id));
        if (saved) {
            hsBench.sheets = saved.sheets.map(({ cells, rowCount, ...sheet }) => {
                if (!cells.length) return { ...sheet, rows: null };
                const rows = Array.from({ length: Math.max(EMPTY_ROW_COUNT, rowCount) }, () => ({}));
                cells.forEach(([i, field, v]) => { rows[i][field] = v; });
                return { ...sheet, rows };
            });
            if (saved.lastFile) hsBench.lastFile = saved.lastFile;
            hsLoadSheet(saved.active);
        }
        window.sessionStorage.removeItem("hs-bench-id");
        await hsIdbRun("bench", "readwrite", store => { store.delete(id); });
    } catch (error) {
        hsShowMessage(`Could not bring back your Workbench: ${error.message || error}`, true);
    }
}

function hsSetupWorkbench() {
    document.querySelector("#benchToModel").addEventListener("click", hsBenchToModel);
    hsSetupSheetTabs();
    document.querySelectorAll(".main-menu a[data-view]").forEach(link => {
        link.addEventListener("click", event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
            event.preventDefault();
            link.blur();   // no leftover focus / highlight on the tab just clicked
            if (link.dataset.view === "workbench") hsShowWorkbench(); else hsShowWorkbook();
        });
    });
}

// ---------------------------------------------------------------------------
// Export: the table you see -> .xlsx
// ---------------------------------------------------------------------------

const HS_EXPORT_LABELS = { xlsx: "Excel", csv: "CSV", txt: "text" };

async function hsExportExcel() {
    return hsExport("xlsx");
}

async function hsExport(format) {
    if (!hsState.file) {
        hsShowMessage("Open or import a file first.", true);
        return;
    }
    const button = document.querySelector("#exportExcelButton");
    const l = hsState.layout;
    button.disabled = true;
    hsShowMessage("", false);
    try {
        const response = await hsWait(`Preparing the ${HS_EXPORT_LABELS[format] || format} file…`,
            () => fetch(`${HS_API}/files/${encodeURIComponent(hsState.file)}/export?format=${format}`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ rows: l.rows, columns: l.columns, filters: l.filters }),
            }));
        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.detail || `HTTP ${response.status}`);
        }
        const blob = await response.blob();
        const stamp = new Date().toISOString().slice(0, 10);
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = `${hsState.file} ${stamp}.${format}`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(link.href), 10000);
        hsShowMessage(`Downloaded: ${link.download}`, false);
    } catch (error) {
        hsShowMessage(`Export failed: ${error.message}`, true);
    } finally {
        button.disabled = false;
    }
}

function hsSetupExport() {
    const button = document.querySelector("#exportExcelButton");
    if (button) {
        button.addEventListener("click", hsExportExcel);
    }
}

// ---------------------------------------------------------------------------
// Small dialog: hsDialog({title, text, input, okText, danger}) -> value / true / null
// ---------------------------------------------------------------------------

function hsDialog({ title, text, input = null, okText = "OK", altText = "", danger = false, validate = null }) {
    const box = document.querySelector("#hsDialog");
    const field = document.querySelector("#hsDialogInput");
    const ok = document.querySelector("#hsDialogOk");
    const cancel = document.querySelector("#hsDialogCancel");
    const error = document.querySelector("#hsDialogError");
    document.querySelector("#hsDialogTitle").textContent = title;
    document.querySelector("#hsDialogText").textContent = text || "";
    error.textContent = "";
    field.hidden = !input;
    field.value = input && input.value ? input.value : "";
    field.placeholder = input && input.placeholder ? input.placeholder : "";
    ok.textContent = okText;
    ok.classList.toggle("danger", danger);
    ok.classList.toggle("primary", !danger);
    let alt = null;     // a second answer beside OK: resolves "alt"
    if (altText) {
        alt = document.createElement("button");
        alt.type = "button";
        alt.className = ok.className;
        alt.textContent = altText;
        ok.before(alt);
    }
    box.hidden = false;
    (input ? field : cancel).focus();

    return new Promise(resolve => {
        const close = value => {
            box.hidden = true;
            if (alt) alt.remove();
            ok.removeEventListener("click", onOk);
            cancel.removeEventListener("click", onCancel);
            box.removeEventListener("keydown", onKey);
            resolve(value);
        };
        const onOk = () => {
            if (input) {
                const v = field.value.trim();
                const problem = !v ? "Please enter a name." : (validate ? validate(v) : null);
                if (problem) {
                    error.textContent = problem;
                    return;
                }
                close(v);
            } else {
                close(true);
            }
        };
        const onCancel = () => close(null);
        const onKey = event => {
            if (event.key === "Escape") {
                event.preventDefault();
                onCancel();
            } else if (event.key === "Enter" && (input || document.activeElement === ok)) {
                event.preventDefault();
                onOk();
            }
        };
        if (alt) alt.addEventListener("click", () => close("alt"));
        ok.addEventListener("click", onOk);
        cancel.addEventListener("click", onCancel);
        box.addEventListener("keydown", onKey);
    });
}

// ---------------------------------------------------------------------------
// Insert / delete rows and columns
//
// Pivot view: a row or column is an ITEM of a dimension. Inserting a row adds a
// new item (e.g. a new branch) before the selected one; it appears everywhere
// (every month, every scenario). Deleting removes the item and all its data
// everywhere, so it asks first.
// Blank sheet: like Excel, cells shift.
// ---------------------------------------------------------------------------

function hsFocusOrFirst() {
    const focused = gridApi.getFocusedCell();
    if (focused && focused.column && focused.column.getColId() !== "rowNumber") {
        return focused;
    }
    const first = hsDataColumns()[0];
    return focused && first ? { rowIndex: focused.rowIndex, column: first } : null;
}

function hsSelectionCount(kind) {
    const b = typeof getSelectionBounds === "function" ? getSelectionBounds() : null;
    if (!b) {
        return 1;
    }
    return kind === "row" ? b.lastRow - b.firstRow + 1 : b.lastColumn - b.firstColumn + 1;
}

// The item a row / column of the pivot stands for: innermost dimension on that axis
function hsAxisItem(kind) {
    const focused = hsFocusOrFirst();
    if (!focused || !hsState.lastResult) {
        return null;
    }
    const l = hsState.layout;
    if (kind === "row") {
        if (!l.rows.length) {
            return { error: "There is no dimension on Rows. Drag one onto Rows first." };
        }
        const node = gridApi.getDisplayedRowAtIndex(focused.rowIndex);
        const headers = node && node.data ? hsState.lastResult.row_headers[node.data._r] : null;
        const dim = l.rows[l.rows.length - 1];
        if (headers && node.data._sub < 0) {
            return { error: "This is the Grand Total. Select a row above it first." };
        }
        return headers ? { dim, member: headers[headers.length - 1] } : null;
    }
    if (!l.columns.length) {
        return { error: "There is no dimension on Columns. Drag one onto Columns first." };
    }
    let field = focused.column.getColDef().field || "";
    if (!field.startsWith("c")) {
        field = "c0"; // a row label is focused: use the first column
    }
    const headers = hsState.lastResult.column_headers[Number(field.slice(1))];
    const dim = l.columns[l.columns.length - 1];
    return headers ? { dim, member: headers[headers.length - 1] } : null;
}

async function hsInsert(kind) {
    if (!gridApi.getFocusedCell()) {
        hsShowMessage(`Select a cell first: the new ${kind} goes before it.`, true);
        return;
    }
    if (!window.hsPivotMode) {
        hsBlankInsert(kind, hsSelectionCount(kind));
        return;
    }
    const item = hsAxisItem(kind);
    if (!item || item.error) {
        hsShowMessage(item ? item.error : "Select a cell first.", true);
        return;
    }
    const existing = new Set(hsMembers(item.dim).map(m => m.toLowerCase()));
    const name = await hsDialog({
        title: `Insert ${kind}: new ${item.dim}`,
        text: `A new ${item.dim} item is added before “${item.member}”.\nIt appears everywhere this ${item.dim} is used, and starts empty.`,
        input: { placeholder: `Name of the new ${item.dim}` },
        okText: "Insert",
        validate: v => (existing.has(v.toLowerCase()) ? `“${v}” already exists in ${item.dim}.` : null),
    });
    if (!name) {
        return;
    }
    try {
        await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/members`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dimension: item.dim, name, before: item.member }),
        });
        const filtered = hsState.layout.filters[item.dim];
        if (filtered && !filtered.includes(name)) {
            filtered.push(name); // keep the new item visible in a filtered view
        }
        await hsReloadModel();
        hsShowMessage(`Inserted ${item.dim}: ${name}`, false);
    } catch (error) {
        hsShowMessage(`Not inserted: ${error.message}`, true);
    }
}

async function hsDelete(kind) {
    if (!gridApi.getFocusedCell()) {
        hsShowMessage(`Select a cell in the ${kind} to delete.`, true);
        return;
    }
    if (!window.hsPivotMode) {
        hsBlankDelete(kind, hsSelectionCount(kind));
        return;
    }
    const item = hsAxisItem(kind);
    if (!item || item.error) {
        hsShowMessage(item ? item.error : "Select a cell first.", true);
        return;
    }
    const base = `${HS_API}/files/${encodeURIComponent(hsState.file)}/members`;
    const query = `dimension=${encodeURIComponent(item.dim)}&member=${encodeURIComponent(item.member)}`;
    let usage;
    try {
        usage = await hsFetchJson(`${base}/usage?${query}`);
    } catch (error) {
        hsShowMessage(error.message, true);
        return;
    }
    if (usage.last_member) {
        hsShowMessage(`“${item.member}” is the last ${item.dim}; it cannot be deleted.`, true);
        return;
    }
    if (usage.used_by.length) {
        hsShowMessage(`“${item.member}” is used by: ${usage.used_by.join(", ")}. Change or delete those formulas first.`, true);
        return;
    }
    const cells = usage.cells.toLocaleString("tr-TR");
    const ok = await hsDialog({
        title: usage.is_formula ? `Delete formula “${item.member}”?` : `Delete ${item.dim} “${item.member}”?`,
        text: usage.is_formula
            ? "The formula is removed everywhere."
            : usage.cells
                ? `“${item.member}” is removed everywhere it appears, with its ${cells} cells of data.\nThis cannot be undone.`
                : `“${item.member}” is removed everywhere it appears. It has no data yet.`,
        okText: "Delete",
        danger: true,
    });
    if (!ok) {
        return;
    }
    try {
        const result = await hsFetchJson(`${base}?${query}`, { method: "DELETE" });
        hsUndoForget(hsState.file); // older steps may name a deleted item
        await hsReloadModel();
        hsShowMessage(`Deleted ${item.dim} “${item.member}”${result.deleted_cells ? ` and ${result.deleted_cells.toLocaleString("tr-TR")} cells` : ""}`, false);
    } catch (error) {
        hsShowMessage(`Not deleted: ${error.message}`, true);
    }
}

// --- blank sheet: shift cells like Excel (the blank sheet is not saved yet)

function hsBlankInsert(kind, count) {
    hsUndoForget(hsUndoTable()); // the cells move: older steps would go to the wrong place
    const focused = hsFocusOrFirst();
    if (kind === "row") {
        const b = getSelectionBounds();
        const at = b ? b.firstRow : focused.rowIndex;
        if (hsViewLive()) {
            const refused = hsViewInsertRows(at, count);
            hsShowMessage(refused || `Inserted ${count} row${count > 1 ? "s" : ""}`, Boolean(refused));
            return;
        }
        const rows = typeof createEmptyRows === "function" ? createEmptyRows(count) : Array.from({ length: count }, () => ({}));
        gridApi.applyTransaction({ add: rows, addIndex: at });
        if (window.hsShiftBlankFormats) window.hsShiftBlankFormats("row", at, count, false);
        gridApi.refreshCells({ force: true }); // row numbers
        hsShowMessage(`Inserted ${count} row${count > 1 ? "s" : ""}`, false);
        return;
    }
    const cols = hsDataColumns().map(c => c.getColId());
    const b = getSelectionBounds();
    const start = b ? b.firstColumn : cols.indexOf(focused.column.getColId());
    hsEachSheetRow(row => {
        for (let i = cols.length - 1; i >= start + count; i--) {
            row[cols[i]] = row[cols[i - count]];
        }
        for (let i = start; i < start + count && i < cols.length; i++) {
            row[cols[i]] = "";
        }
    });
    if (window.hsShiftBlankFormats) window.hsShiftBlankFormats("column", start, count, false, cols);
    hsViewMoveColumns(field => cols[cols.indexOf(field) + (cols.indexOf(field) < start ? 0 : count)] || null);
    gridApi.refreshCells({ force: true });
    hsShowMessage(`Inserted ${count} column${count > 1 ? "s" : ""}`, false);
}

function hsBlankDelete(kind, count) {
    hsUndoForget(hsUndoTable());
    const focused = hsFocusOrFirst();
    if (kind === "row") {
        const b = getSelectionBounds();
        const from = b ? b.firstRow : focused.rowIndex;
        if (hsViewLive()) {
            const note = hsHiddenNote(from, from + count - 1).replace("changed", "deleted");
            const gone = hsViewDeleteRows(from, from + count - 1);
            hsShowMessage(gone ? `Deleted ${gone} row${gone > 1 ? "s" : ""}${note}` : "Nothing deleted: a group line is not a row of the sheet. Open the group and select its rows.", !gone);
            return;
        }
        const doomed = [];
        for (let r = from; r < from + count; r++) {
            const node = gridApi.getDisplayedRowAtIndex(r);
            if (node) {
                doomed.push(node.data);
            }
        }
        gridApi.applyTransaction({ remove: doomed });
        if (window.hsShiftBlankFormats) window.hsShiftBlankFormats("row", from, doomed.length, true);
        gridApi.refreshCells({ force: true });
        hsShowMessage(`Deleted ${doomed.length} row${doomed.length > 1 ? "s" : ""}`, false);
        return;
    }
    const cols = hsDataColumns().map(c => c.getColId());
    const b = getSelectionBounds();
    const start = b ? b.firstColumn : cols.indexOf(focused.column.getColId());
    hsEachSheetRow(row => {
        for (let i = start; i < cols.length; i++) {
            row[cols[i]] = i + count < cols.length ? row[cols[i + count]] : "";
        }
    });
    if (window.hsShiftBlankFormats) window.hsShiftBlankFormats("column", start, count, true, cols);
    hsViewMoveColumns(field => {
        const i = cols.indexOf(field);
        return i < start ? field : i < start + count ? null : cols[i - count];
    });
    gridApi.refreshCells({ force: true });
    hsShowMessage(`Deleted ${count} column${count > 1 ? "s" : ""}`, false);
}

// --- menus and shortcuts

function hsCloseMenus() {
    document.querySelectorAll(".menu-dropdown").forEach(m => { m.hidden = true; });
    document.querySelectorAll(".menu-button").forEach(b => b.setAttribute("aria-expanded", "false"));
}

function hsRunAction(action) {
    hsCloseMenus();
    const [verb, kind] = action.split("-");
    if (verb === "file" && kind === "new") {
        hsNewWorkbench();
    } else if (verb === "file" && kind === "open") {
        hsOpenFromDisk();
    } else if (verb === "file" && (kind === "save" || kind === "saveas")) {
        hsSaveToDisk(kind === "saveas");
    } else if (verb === "file") {
        // File menu: same as the buttons (Import Data File, Save, Export Excel)
        const target = { import: "#importExcelButton", sql: "#importSqlButton", save: "#saveButton", export: "#exportExcelButton" }[kind];
        const button = target && document.querySelector(target);
        if (button && !button.disabled) {
            button.click();
        }
    } else if (verb === "export") {
        if (!document.querySelector("#exportExcelButton").disabled) {
            hsExport(kind);
        }
    } else if (verb === "source") {
        // Import data: Excel / CSV, SQL Server, Market Data
        if (kind === "market") {
            hsStashAndGo("/market-network");
            return;
        }
        if (kind === "untangle") {
            window.hsUntangle.pick();
            return;
        }
        const target = { file: "#importExcelButton", sql: "#importSqlButton" }[kind];
        const button = target && document.querySelector(target);
        if (button) {
            button.click();
        }
    } else if (verb === "template") {
        hsLoadTemplate(kind);
    } else if (verb === "numfmt") {
        hsApplyNumberFormat(kind);
    } else if (verb === "insert") {
        hsInsert(kind);
    } else if (verb === "delete") {
        hsDelete(kind);
    } else if (window.hsStyleAction) {
        window.hsStyleAction(verb, kind);   // style-, color-, fill-, border-, cond- (cell-style.js)
    }
}

function hsSetupMenus() {
    document.querySelectorAll(".menu-item").forEach(item => {
        const button = item.querySelector(".menu-button");
        const dropdown = item.querySelector(".menu-dropdown");
        button.addEventListener("mousedown", event => event.preventDefault()); // keep the grid selection
        button.addEventListener("click", () => {
            const open = dropdown.hidden;
            hsCloseMenus();
            if (open && window.hsUpdateStyleButtons) window.hsUpdateStyleButtons();   // ✓ on the current number format
            dropdown.hidden = !open;
            button.setAttribute("aria-expanded", String(open));
            // items that mirror a button are disabled when that button is (e.g. Export without a workbook)
            dropdown.querySelectorAll("[data-mirror]").forEach(entry => {
                const source = document.getElementById(entry.dataset.mirror);
                entry.disabled = !source || source.disabled;
            });
            if (open) {
                const first = dropdown.querySelector("button");
                if (first) {
                    first.focus({ preventScroll: true });
                }
            }
        });
        dropdown.querySelectorAll("[data-action]").forEach(entry => {
            entry.addEventListener("mousedown", event => event.preventDefault());
            entry.addEventListener("click", () => hsRunAction(entry.dataset.action));
        });
    });
    document.addEventListener("click", event => {
        if (!event.target.closest || !event.target.closest(".menu-item")) {
            hsCloseMenus();
        }
    });
    document.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            hsCloseMenus();
        }
    });

    // Excel shortcuts: Ctrl + (insert) and Ctrl - (delete). Whole columns selected -> columns, else rows.
    const gridElement = document.querySelector("#hypersheet-grid");
    gridElement.addEventListener("keydown", event => {
        const ctrl = event.ctrlKey || event.metaKey;
        if (!ctrl || (typeof isTextEditorTarget === "function" && isTextEditorTarget(event.target))) {
            return;
        }
        const plus = event.key === "+" || (event.key === "=" && event.shiftKey) || event.code === "NumpadAdd";
        const minus = event.key === "-" || event.code === "NumpadSubtract";
        if (!plus && !minus) {
            return;
        }
        event.preventDefault(); // not the browser's zoom
        const b = getSelectionBounds();
        const wholeColumns = b && b.firstRow === 0 && b.lastRow === gridApi.getDisplayedRowCount() - 1 &&
            !(b.firstColumn === 0 && b.lastColumn === hsDataColumns().length - 1);
        const kind = wholeColumns ? "column" : "row";
        (plus ? hsInsert : hsDelete)(kind);
    }, true);
}

// ---------------------------------------------------------------------------
// Import dialog
// ---------------------------------------------------------------------------

function hsSetupImport() {
    const button = document.querySelector("#importExcelButton");
    const input = document.querySelector("#excelFileInput");
    button.addEventListener("click", () => {
        input.value = "";
        input.click();
    });
    input.addEventListener("change", async () => {
        const file = input.files && input.files[0];
        if (file) {
            await hsPreview({ file });
        }
    });
    document.querySelector("#importCancel").addEventListener("click", hsCloseImport);
    document.querySelector("#importXray").addEventListener("click", () => {
        const session = hsState.importSession;
        if (session.source !== "csv") {
            hsOpenXray();
            return;
        }
        hsCloseImport();        // a CSV has no formulas to read: clean it, question by question
        window.hsUntangle.open(session.upload_id);
    });
    document.querySelector("#xrayClose").addEventListener("click", () => {
        document.querySelector("#xrayModal").hidden = true;
    });
    document.querySelector("#importConfirm").addEventListener("click", hsCommitImport);
    hsSetupSqlImport();
    document.querySelector("#importSheet").addEventListener("change", event => {
        hsPreview({ uploadId: hsState.importSession.upload_id, sheet: event.target.value });
    });
    document.querySelector("#importTarget").addEventListener("change", hsImportTargetChanged);
    document.querySelector("#importMode").addEventListener("change", hsShowUpdateNote);
    document.querySelector("#importHeaderRow").addEventListener("change", event => {
        const session = hsState.importSession;
        hsPreview({ uploadId: session.upload_id, sheet: session.sheet, headerRow: event.target.value });
    });
}

async function hsPreview({ file, uploadId, sheet, headerRow }) {
    const form = new FormData();
    if (file) form.append("file", file);
    if (uploadId) form.append("upload_id", uploadId);
    if (sheet) form.append("sheet", sheet);
    if (headerRow) form.append("header_row", headerRow);
    hsShowMessage("", false);
    try {
        const preview = await hsWait("Reading the file…",
            () => hsFetchJson(`${HS_API}/import/preview`, { method: "POST", body: form }));
        const keepName = hsState.importSession ? document.querySelector("#importName").value : null;
        hsState.importSession = preview;
        hsRenderImportDialog(preview, keepName);
        hsShowMessage("", false);
    } catch (error) {
        if (hsState.importSession) {        // the window is open: say it there, keep what it showed
            hsRenderImportPlace(hsState.importSession);
            document.querySelector("#importError").textContent = error.message;
        } else {
            hsShowMessage(`Import failed: ${error.message}`, true);
        }
    }
}

// Which sheet, and which of its rows holds the column names (guessed; the user can pick another)
function hsRenderImportPlace(preview) {
    document.querySelector("#importSheet").innerHTML = preview.sheets
        .map(s => `<option ${s === preview.sheet ? "selected" : ""}>${hsEscape(s)}</option>`).join("");
    const rows = preview.top_rows || [];
    document.querySelector("#importHeaderBox").hidden = !rows.length;
    document.querySelector("#importHeaderRow").innerHTML = rows
        .map(r => `<option value="${r.row}" ${r.row === preview.header_row ? "selected" : ""}>Row ${r.row}: ${hsEscape(r.text)}</option>`).join("");
}

const HS_COLUMN_TYPES = { text: "Text", number: "Number", currency: "Currency", percent: "Percent", date: "Date" };
const HS_TOTALS = { sum: "Sum", average: "Average", none: "No total" };
const HS_ROLE_TYPES = { dimension: ["text", "number", "date"], measure: ["number", "currency", "percent"] };

// Dimension / Measure, type and total of one column fit each other; the samples show what comes in
function hsSetupColumnType(row, column) {
    const type = row.querySelector(".col-type-box");
    const total = row.querySelector(".col-total-box");
    const samples = row.querySelector(".col-samples");
    const role = () => row.querySelector('input[type="radio"]:checked').value;
    let totalPicked = false;
    const show = () => {
        const list = column.samples_by_type[type.value] || column.samples;
        samples.textContent = list.join(", ");
        samples.title = samples.textContent;
        total.hidden = role() !== "measure";
        if (!totalPicked) total.value = type.value === "percent" ? "average" : "sum";
    };
    total.addEventListener("change", () => { totalPicked = true; });
    type.addEventListener("change", () => {
        if (!HS_ROLE_TYPES[role()].includes(type.value)) {
            const other = role() === "measure" ? "dimension" : "measure";
            row.querySelector(`input[type="radio"][value="${other}"]`).checked = true;
        }
        show();
    });
    row.querySelectorAll('input[type="radio"]').forEach(radio => radio.addEventListener("change", () => {
        if (!HS_ROLE_TYPES[role()].includes(type.value)) type.value = column.types[role()];
        show();
    }));
    show();
}

function hsRenderImportDialog(preview, keepName) {
    const modal = document.querySelector("#importModal");
    const fileLabel = document.querySelector("#importFileLabel");
    fileLabel.textContent = preview.original_filename;
    if (preview.note) {
        const note = document.createElement("span");
        note.className = "import-note";
        note.textContent = preview.note;
        fileLabel.append(document.createElement("br"), note);
    }
    hsRenderImportPlace(preview);
    document.querySelector("#importName").value = keepName || preview.suggested_name;

    // One row per column: tick to import it, mark it as Dimension or Measure, and correct
    // the guessed type / total when it is wrong
    document.querySelector("#importColumns").innerHTML = preview.columns.map((c, i) => {
        const use = c.role !== "ignore";
        const kind = c.role === "measure" ? "measure" : "dimension";
        const radio = (value, label) => `
            <label class="role-option">
                <input type="radio" name="role-${i}" value="${value}" ${kind === value ? "checked" : ""} ${use ? "" : "disabled"}>
                <span>${label}</span>
            </label>`;
        const options = (names, picked) => Object.entries(names)
            .map(([value, label]) => `<option value="${value}" ${value === picked ? "selected" : ""}>${label}</option>`).join("");
        return `
        <tr class="${use ? "" : "col-skipped"}" data-col="${i}">
            <td class="col-use"><input type="checkbox" class="col-use-box" ${use ? "checked" : ""} aria-label="Import ${hsEscape(c.name)}"></td>
            <td class="col-name" title="${hsEscape(c.name)}">${hsEscape(c.name)}</td>
            <td class="col-samples"></td>
            <td class="col-role"><div class="role-toggle">${radio("dimension", "Dimension")}${radio("measure", "Measure")}</div></td>
            <td class="col-type"><select class="col-type-box" aria-label="Type of ${hsEscape(c.name)}" ${use ? "" : "disabled"}>${options(HS_COLUMN_TYPES, c.type)}</select></td>
            <td class="col-total"><select class="col-total-box" aria-label="Total of ${hsEscape(c.name)}" ${use ? "" : "disabled"}>${options(HS_TOTALS, c.total)}</select></td>
        </tr>`;
    }).join("");
    document.querySelectorAll("#importColumns .col-use-box").forEach(box => {
        box.addEventListener("change", () => {
            const row = box.closest("tr");
            row.classList.toggle("col-skipped", !box.checked);
            row.querySelectorAll('input[type="radio"], select').forEach(r => { r.disabled = !box.checked; });
        });
    });
    document.querySelectorAll("#importColumns tr").forEach(row => hsSetupColumnType(row, preview.columns[row.dataset.col]));

    const warnings = document.querySelector("#importWarnings");
    warnings.innerHTML = preview.warnings.map(w => `<li>${hsEscape(w)}</li>`).join("");
    warnings.hidden = preview.warnings.length === 0;
    document.querySelector("#importError").textContent = "";
    // Untangle Data: Excel -> what the file calculates; CSV -> clean it. Not for SQL rows.
    const xray = document.querySelector("#importXray");
    xray.hidden = preview.source === "sql";
    xray.title = preview.source === "csv"
        ? "Untangle Data: tabloyu temizler, emin olmadığını sorar, temiz sayfayı Workbench'te açar"
        : "Untangle Data: bu dosya ne hesaplıyor? Sayfa yapısı, okunur formüller, kalıbı bozan hücreler";
    modal.hidden = false;
    hsRenderImportTarget(keepName !== null);
}

// ---------------------------------------------------------------------------
// Update an open workbook with new data (next month's rows): its formulas, formats and layout stay.
// "Save to" picks the workbook; the server says how the columns fit it (/update/plan).
// ---------------------------------------------------------------------------

function hsRenderImportTarget(keep) {
    const select = document.querySelector("#importTarget");
    const before = keep ? select.value : "";
    const files = hsState.files || [];
    select.innerHTML = '<option value="">A new workbook</option>'
        + files.map(f => `<option value="${hsEscape(f.name)}">Update "${hsEscape(f.name)}"</option>`).join("");
    select.value = files.some(f => f.name === before) ? before : "";
    document.querySelector("#importTargetBox").hidden = !files.length;
    if (!keep) document.querySelector("#importMode").value = "add";
    return hsImportTargetChanged();
}

async function hsImportTargetChanged() {
    const session = hsState.importSession;
    const target = document.querySelector("#importTarget").value;
    const updating = Boolean(target);
    const confirmButton = document.querySelector("#importConfirm");
    document.querySelector("#importNameBox").hidden = updating;
    document.querySelector("#importModeBox").hidden = !updating;
    document.querySelector("#importHint").hidden = updating;
    document.querySelector("#importUpdateNote").hidden = true;
    document.querySelector("#importPlace").hidden = true;
    document.querySelector("#importError").textContent = "";
    document.querySelector("#importXray").hidden = updating || session.source === "sql";
    confirmButton.textContent = updating ? "Update" : "Import";
    confirmButton.disabled = updating;
    session.plan = null;
    if (!updating) {
        if (document.querySelector("#importColumns .col-use-box:disabled")) hsRenderImportDialog(session, document.querySelector("#importName").value); // the guesses again
        return;
    }
    try {
        const plan = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(target)}/update/plan`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ columns: session.columns.map(c => c.name) }),
        });
        if (hsState.importSession !== session || document.querySelector("#importTarget").value !== target) return;
        session.plan = plan;
        hsShowImportPlan(session);
        confirmButton.disabled = false;
    } catch (error) {
        if (hsState.importSession !== session || document.querySelector("#importTarget").value !== target) return;
        document.querySelector("#importError").textContent = error.message;
    }
}

// The workbook decides which columns come in and as what; only a type it does not know stays open
function hsShowImportPlan(session) {
    session.columns.forEach((c, i) => {
        const fit = session.plan.columns[c.name];
        const row = document.querySelector(`#importColumns tr[data-col="${i}"]`);
        const use = fit.role !== "ignore";
        const box = row.querySelector(".col-use-box");
        const type = row.querySelector(".col-type-box");
        const total = row.querySelector(".col-total-box");
        box.checked = use;
        box.disabled = true;
        row.classList.toggle("col-skipped", !use);
        if (use) {
            row.querySelector(`input[type="radio"][value="${fit.role}"]`).checked = true;
            type.value = fit.type || c.types[fit.role];
            type.dispatchEvent(new Event("change")); // samples and Total follow
            if (fit.total) total.value = fit.total;
        }
        row.querySelectorAll('input[type="radio"]').forEach(r => { r.disabled = true; });
        type.disabled = !use || Boolean(fit.type);
        total.disabled = true;
    });
    const place = document.querySelector("#importPlace");
    const ask = Object.entries(session.plan.ask);
    place.hidden = !ask.length;
    place.innerHTML = ask.map(([dim, members]) => `
        <label>${hsEscape(dim)} (not in the new data) <select data-dim="${hsEscape(dim)}">
            ${members.length === 1 ? "" : '<option value="">Choose…</option>'}
            ${members.map(m => `<option>${hsEscape(m)}</option>`).join("")}
        </select></label>`).join("");
    hsShowUpdateNote();
}

function hsShowUpdateNote() {
    const { plan } = hsState.importSession;
    const note = document.querySelector("#importUpdateNote");
    note.hidden = !plan;
    if (!plan) return;
    const list = names => names.map(n => `<b>${hsEscape(n)}</b>`).join(", ");
    const replace = document.querySelector("#importMode").value === "replace";
    const parts = [replace
        ? "The old numbers of the ticked measures are deleted, also the ones typed by hand, and the new ones take their place."
        : "A cell that is in the new data takes the new number; every other number stays.",
    "Formulas, formats and layout do not change."];
    if (plan.new_columns.length) parts.push(`Not in the workbook, left out: ${list(plan.new_columns)}.`);
    if (plan.calculated.length) parts.push(`Calculated by a formula in the workbook, left out: ${list(plan.calculated)}.`);
    if (plan.missing_measures.length) parts.push(`Not in the new data, stays as it is: ${list(plan.missing_measures)}.`);
    note.innerHTML = parts.join(" ");
}

async function hsCommitUpdate() {
    const session = hsState.importSession;
    const target = document.querySelector("#importTarget").value;
    const errorBox = document.querySelector("#importError");
    const confirmButton = document.querySelector("#importConfirm");
    const place = {};
    let open = "";
    document.querySelectorAll("#importPlace select").forEach(s => {
        place[s.dataset.dim] = s.value;
        if (!s.value) open = open || s.dataset.dim;
    });
    if (open) {
        errorBox.textContent = `Choose where the new data goes in "${open}".`;
        return;
    }
    const types = {};
    session.columns.forEach((c, i) => {
        types[c.name] = document.querySelector(`#importColumns tr[data-col="${i}"] .col-type-box`).value;
    });
    confirmButton.disabled = true;
    errorBox.textContent = "";
    try {
        await hsWait("Updating…", async () => {
            if (hsState.file === target) await hsSaveLayoutNow(); // the view on screen is the one that stays
            const body = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(target)}/update`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    upload_id: session.upload_id, sheet: session.sheet, header_row: session.header_row,
                    types, place, mode: document.querySelector("#importMode").value,
                }),
            });
            hsCloseImport();
            hsDisk.dirty.add(target);
            hsUndoForget(target); // its steps hold numbers from before the update
            await hsRefreshFileList(target);
            await hsOpenFile(target);
            hsShowMessage(hsUpdateMessage(target, body), false);
        });
    } catch (error) {
        errorBox.textContent = error.message;
    } finally {
        confirmButton.disabled = false;
    }
}

function hsUpdateMessage(target, body) {
    const some = names => names.slice(0, 3).join(", ") + (names.length > 3 ? ` and ${names.length - 3} more` : "");
    const parts = [`Updated "${target}": ${body.source_rows} rows into ${body.cells} cells`];
    Object.entries(body.added).forEach(([dim, names]) => parts.push(`new in ${dim}: ${some(names)}`));
    if (body.hidden_by_filter.length) parts.push(`new items are hidden by the filter on ${body.hidden_by_filter.join(", ")}`);
    if (body.assumed_year) parts.push(`months without a year were read as ${body.assumed_year}`);
    if (body.calculated_cells) parts.push(`${body.calculated_cells} numbers were left out: the workbook calculates them`);
    if (body.skipped_text_values) parts.push(`${body.skipped_text_values} non-numeric values in measure columns were skipped`);
    if (body.no_total_conflicts) parts.push(`${body.no_total_conflicts} No total cells were left empty: the data has different values for them`);
    return parts.join(" · ");
}

// ---------------------------------------------------------------------------
// Import from SQL Server: run a SELECT, then the same Dimension / Measure screen
// ---------------------------------------------------------------------------

const HS_SQL_FIELDS = ["sqlServer", "sqlPort", "sqlDatabase", "sqlUser", "sqlQuery"];  // şifre hariç

function hsSetupSqlImport() {
    const modal = document.querySelector("#sqlModal");
    document.querySelector("#importSqlButton").addEventListener("click", () => {
        let saved = {};
        try {
            saved = JSON.parse(localStorage.getItem("hsSqlImport") || "{}");
        } catch (error) {
            saved = {};
        }
        for (const id of HS_SQL_FIELDS) {
            if (saved[id] !== undefined) document.getElementById(id).value = saved[id];
        }
        document.querySelector("#sqlPassword").value = "";
        document.querySelector("#sqlError").textContent = "";
        modal.hidden = false;
        const first = HS_SQL_FIELDS.map(id => document.getElementById(id)).find(el => !el.value);
        (first || document.querySelector("#sqlPassword")).focus();
    });
    document.querySelector("#sqlCancel").addEventListener("click", () => {
        document.querySelector("#sqlPassword").value = "";
        modal.hidden = true;
    });
    document.querySelector("#sqlRun").addEventListener("click", hsRunSqlImport);
    document.querySelector("#sqlQuery").addEventListener("keydown", event => {
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) hsRunSqlImport();
    });
}

async function hsRunSqlImport() {
    const value = id => document.getElementById(id).value;
    const errorBox = document.querySelector("#sqlError");
    const button = document.querySelector("#sqlRun");
    const missing = [["sqlServer", "Server"], ["sqlDatabase", "Database"], ["sqlUser", "User"], ["sqlQuery", "Query"]]
        .filter(([id]) => !value(id).trim()).map(([, label]) => label);
    if (missing.length) {
        errorBox.textContent = `Eksik: ${missing.join(", ")}`;
        return;
    }
    try {
        localStorage.setItem("hsSqlImport", JSON.stringify(Object.fromEntries(HS_SQL_FIELDS.map(id => [id, value(id)]))));
    } catch (error) {
        // tarayıcı depolaması yoksa sorun değil
    }
    button.disabled = true;
    errorBox.textContent = "Sorgu çalışıyor…";
    try {
        const preview = await hsFetchJson(`${HS_API}/import/sql`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                server: value("sqlServer").trim(),
                port: Number(value("sqlPort") || 1433),
                database: value("sqlDatabase").trim(),
                user: value("sqlUser").trim(),
                password: value("sqlPassword"),
                query: value("sqlQuery"),
            }),
        });
        document.querySelector("#sqlPassword").value = "";
        document.querySelector("#sqlModal").hidden = true;
        errorBox.textContent = "";
        hsState.importSession = preview;
        hsRenderImportDialog(preview, null);
        hsShowMessage(`${preview.row_count} satır geldi. Sütunları işaretleyip Import'a basın.`, false);
    } catch (error) {
        errorBox.textContent = error.message;
    } finally {
        button.disabled = false;
    }
}

// ---------------------------------------------------------------------------
// Untangle Data (formerly Excel X-ray): what does this file calculate?
// ---------------------------------------------------------------------------

async function hsOpenXray() {
    const session = hsState.importSession;
    if (!session) return;
    const modal = document.querySelector("#xrayModal");
    const body = document.querySelector("#xrayBody");
    document.querySelector("#xrayFile").textContent = session.original_filename;
    body.innerHTML = "";
    modal.hidden = false;
    try {
        const x = await hsWait("Untangling…", () => hsFetchJson(`${HS_API}/import/xray`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ upload_id: session.upload_id }),
        }));
        body.innerHTML = hsRenderXray(x);
        body.querySelectorAll(".xray-group").forEach(box => {
            box.addEventListener("toggle", () => hsFillXrayGroup(box, x), { once: true });
        });
        body.querySelectorAll(".xray-import").forEach(box => {
            const input = box.querySelector(".xray-coldim");
            box.querySelector(".xray-import-btn").addEventListener("click", () => hsCommitXray(box, false));
            input.addEventListener("keydown", event => {
                if (event.key === "Enter") hsCommitXray(box, false);
            });
        });
    } catch (error) {
        body.innerHTML = `<p class="import-error">${hsEscape(error.message)}</p>`;
    }
}

// Röntgenin bulduğu yapıyla içe aktar: Ay × (sütunlar) × Kalem, formüller adlandırılmış formül olur
async function hsCommitXray(box, overwrite) {
    const session = hsState.importSession;
    const errorBox = box.querySelector(".xray-import-error");
    const button = box.querySelector(".xray-import-btn");
    const columnDimension = box.querySelector(".xray-coldim").value.trim();
    const name = document.querySelector("#importName").value.trim();
    if (!columnDimension) {
        errorBox.textContent = "Sütunlara bir ad verin (örnek: Bölge).";
        box.querySelector(".xray-coldim").focus();
        return;
    }
    if (!name) {
        errorBox.textContent = "Import ekranında dosya adı (Save as) boş.";
        return;
    }
    button.disabled = true;
    errorBox.textContent = "";
    try {
        await hsWait("Importing…", async () => {
            const response = await fetch(`${HS_API}/import/xray/commit`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    upload_id: session.upload_id,
                    name,
                    column_dimension: columnDimension,
                    model: Number(box.dataset.model || 0),
                    overwrite: Boolean(overwrite),
                    year: box.querySelector(".xray-year") && box.querySelector(".xray-year").value
                        ? Number(box.querySelector(".xray-year").value) : null,
                }),
            });
            const body = await response.json().catch(() => ({}));
            if (response.status === 409) {
                errorBox.innerHTML = `${hsEscape(body.detail)}. <button class="link-button xray-overwrite">Üzerine yaz</button>`;
                errorBox.querySelector(".xray-overwrite").addEventListener("click", () => hsCommitXray(box, true));
                return;
            }
            if (!response.ok) {
                throw new Error(body.detail || `HTTP ${response.status}`);
            }
            document.querySelector("#xrayModal").hidden = true;
            hsCloseImport();
            hsDisk.dirty.add(body.file);
            delete hsDisk.handles[body.file];
            await hsRefreshFileList(body.file);
            hsUndoForget(body.file); // may have replaced a workbook of the same name
            await hsOpenFile(body.file);
            const formulas = Object.entries(body.formulas).map(([k, v]) => `${k} = ${v}`).join(", ");
            const head = `${body.cells} hücre aktarıldı` + (formulas ? ` · formüller: ${formulas}` : "")
                + ((body.calendar_linked || []).length ? ` · takvime bağlandı: ${body.calendar_linked.join(", ")} (Date paneli)` : "");
            hsShowMessage([head, ...body.notes.map(n => `• ${n}`)].join("\n"), false);
        });
    } catch (error) {
        errorBox.textContent = error.message;
    } finally {
        button.disabled = false;
    }
}

// A summarised group: its cells are drawn when it is first opened, 200 at a time, so thousands do not freeze the page
function hsFillXrayGroup(box, x) {
    const e = hsEscape;
    const members = x.issue_groups[Number(box.dataset.group)].issues;
    const list = box.querySelector("ul");
    const more = document.createElement("button");
    more.type = "button";
    more.className = "link-button";
    let shown = 0;
    const draw = () => {
        const first = shown;
        list.insertAdjacentHTML("beforeend", members.slice(shown, shown + 200).map(n => x.issues[n]).map(i =>
            `<li tabindex="-1"><b>${e(i.cell)}</b> <span class="hint">(${e(i.context)})</span> ${e(i.found)}</li>`).join(""));
        shown = Math.min(shown + 200, members.length);
        more.textContent = `Show more (${(members.length - shown).toLocaleString("tr-TR")})`;
        more.hidden = shown === members.length;
        if (first && more.hidden) list.children[first].focus();      // the button is gone: keep the keyboard place
    };
    more.addEventListener("click", draw);
    box.append(more);
    draw();
}

function hsRenderXray(x) {
    const e = hsEscape;
    const list = items => items.map(e).join(", ");
    const parts = [];
    parts.push(`<div class="xray-headline">
        <div><b>${x.formulas}</b><span>Excel formülü</span></div>
        <div class="xray-arrow">→</div>
        <div><b>${x.rules.length}</b><span>kural</span></div>
        <div class="${x.issues.length ? "xray-bad" : "xray-good"}"><b>${x.issues.length}</b><span>şüpheli hücre</span></div>
    </div>`);

    parts.push("<h3>Kalıbı bozan hücreler</h3>");
    if (x.issues.length) {
        // yan yana "elle eklenmiş rakam" uyarıları tek satır; hücreler açılınca çizilir (hsFillXrayGroup)
        const groups = x.issue_groups || [];
        const summary = new Map(groups.map((g, n) => [g.issues[0], n]));
        const grouped = new Set(groups.flatMap(g => g.issues));
        parts.push(`<ul class="xray-issues">${x.issues.map((i, n) => {
            const g = groups[summary.get(n)];
            if (g) {
                return `<li><details class="xray-group" data-group="${summary.get(n)}"><summary><b>${e(g.sheet)}!${e(g.range)}</b>: ${e(g.title)}</summary><ul></ul></details><span class="hint">Beklenen: ${e(i.expected)}.</span></li>`;
            }
            return grouped.has(n) ? "" :
                `<li><b>${e(i.sheet)}!${e(i.cell)}</b> <span class="hint">(${e(i.context)})</span><br>${e(i.found)}.<br><span class="hint">Beklenen: ${e(i.expected)}.</span></li>`;
        }).join("")}</ul>`);
    } else {
        parts.push(x.compared
            ? '<p class="xray-good">Karşılaştırılabilen formüllerde kalıbı bozan hücre bulunamadı.</p>'
            : '<p class="hint">Karşılaştırılabilecek formül yok; bu dosya için "hatasız" denemez.</p>');
    }
    if (x.formulas) {
        const alone = x.formulas - x.compared;
        parts.push(`<p class="hint">${x.formulas} formülün ${x.compared} tanesi benzerleriyle karşılaştırıldı.${
            alone ? ` ${alone} formülün benzeri yok; bunları gözle kontrol edin.` : ""}</p>`);
    }
    parts.push("<h3>Bu dosya aslında ne?</h3>");
    for (const m of x.models) {
        if (m.kind === "grid") {
            const dims = m.dimensions.map(d => `<li>Boyut <b>${e(d.name)}</b>: ${list(d.members)}</li>`).join("");
            const extra = [
                m.inputs.length ? `<li>Elle girilen ölçüler: ${list(m.inputs)}</li>` : "",
                m.formulas.length ? `<li>Hesaplanan ölçüler: ${list(m.formulas)}</li>` : "",
                m.auto_totals.length ? `<li>${list(m.auto_totals)}: HyperSheet toplamları kendisi hesaplar, formül gerekmez.</li>` : "",
                m.total_sheets.length ? `<li>${list(m.total_sheets)} sayfası: Ay toplamı, HyperSheet kendisi hesaplar.</li>` : "",
            ].join("");
            parts.push(`<p><b>${e(m.name)}</b> tek bir tablo olabilir:</p><ul>${dims}${extra}</ul>`);
            const cal = m.calendar || {};
            const yearField = cal.needs_year
                ? `<label title="Ocak…Aralık takvime bağlanır: Yıl, Yarıyıl ve Çeyrek toplamları çıkar. Boş bırakırsanız bağlanmaz.">Ayların yılı
                       <input class="xray-year" type="number" min="1990" max="2040" step="1" value="${cal.year || new Date().getFullYear()}"></label>`
                : "";
            parts.push(`<div class="xray-import" data-model="${m.index}">
                <label>Sütunlara ad ver <input class="xray-coldim" type="text" maxlength="60" placeholder="örn. Bölge"></label>
                ${yearField}
                <button class="btn primary xray-import-btn" type="button">Bu yapıyla içe aktar</button>
                <span class="import-error xray-import-error"></span>
            </div>`);
        } else if (m.kind === "table") {
            parts.push(`<p><b>${e(m.name)}</b> zaten düzgün bir tablo: ${m.rows} satır. Boyutlar: ${list(m.dimensions)}. Ölçüler: ${list(m.measures)}.</p>`);
        } else {
            parts.push(`<p><b>${e(m.name)}</b> bir rapor: elle girilmiş rakam yok, her şey ${list(m.sources)} sayfalarından hesaplanıyor.</p>`);
        }
    }
    if ((x.unmapped_sheets || []).length) {
        parts.push(`<p class="hint">Tablo yapısı çıkarılamayan sayfalar (formülleri yine de incelendi): ${list(x.unmapped_sheets)}.</p>`);
    }
    if (x.text_sheets.length) {
        parts.push(`<p class="hint">Hesap içermeyen sayfalar: ${list(x.text_sheets)}.</p>`);
    }

    parts.push("<h3>Formüller, okunur halde</h3>");
    if (x.rules.length) {
        parts.push(`<table class="xray-table"><thead><tr><th>Kural</th><th>Ne hesaplıyor</th><th>Hücre</th><th>Nerede</th></tr></thead><tbody>${
            x.rules.map(r => `<tr><td><b>${e(r.name)}</b></td><td><code>${e(r.expr)}</code></td><td class="num">${r.count}</td><td>${e(r.where)}</td></tr>`).join("")
        }</tbody></table>`);
    } else {
        parts.push('<p class="hint">Tekrarlanan formül bulunamadı.</p>');
    }

    return parts.join("");
}

function hsImportRole(i) {
    const row = document.querySelector(`#importColumns tr[data-col="${i}"]`);
    if (!row.querySelector(".col-use-box").checked) {
        return "ignore";
    }
    const picked = row.querySelector('input[type="radio"]:checked');
    return picked ? picked.value : "dimension";
}

function hsCloseImport() {
    document.querySelector("#importModal").hidden = true;
    hsState.importSession = null;
}

async function hsCommitImport(event, overwrite) {
    const session = hsState.importSession;
    if (document.querySelector("#importTarget").value) return hsCommitUpdate();
    const errorBox = document.querySelector("#importError");
    const name = document.querySelector("#importName").value.trim();
    const columns = session.columns.map((c, i) => ({
        name: c.name,
        role: hsImportRole(i),
        type: document.querySelector(`#importColumns tr[data-col="${i}"] .col-type-box`).value,
        total: document.querySelector(`#importColumns tr[data-col="${i}"] .col-total-box`).value,
    }));
    if (!name) {
        errorBox.textContent = "Please enter a file name.";
        return;
    }
    if (!columns.some(c => c.role === "measure")) {
        errorBox.textContent = "Mark at least one column as Measure.";
        return;
    }
    const confirmButton = document.querySelector("#importConfirm");
    confirmButton.disabled = true;
    errorBox.textContent = "";
    try {
        await hsWait("Importing…", async () => {
            const response = await fetch(`${HS_API}/import/commit`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    upload_id: session.upload_id,
                    sheet: session.sheet,
                    header_row: session.header_row,
                    name,
                    columns,
                    overwrite: Boolean(overwrite),
                }),
            });
            const body = await response.json().catch(() => ({}));
            if (response.status === 409) {
                errorBox.innerHTML = `${hsEscape(body.detail)}. <button id="importUpdate" class="link-button">Update it</button> or <button id="importOverwrite" class="link-button">Replace it</button>`;
                document.querySelector("#importUpdate").addEventListener("click", () => {
                    const select = document.querySelector("#importTarget");
                    const same = [...select.options].find(o => o.value.toLowerCase() === name.toLowerCase());
                    if (same) select.value = same.value;
                    hsImportTargetChanged();
                });
                document.querySelector("#importOverwrite").addEventListener("click", () => hsCommitImport(null, true));
                return;
            }
            if (!response.ok) {
                throw new Error(body.detail || `HTTP ${response.status}`);
            }
            hsCloseImport();
            hsDisk.dirty.add(body.file);
            delete hsDisk.handles[body.file];
            await hsRefreshFileList(body.file);
            hsUndoForget(body.file); // may have replaced a workbook of the same name
            await hsOpenFile(body.file);
            const skipped = body.skipped_text_values
                ? ` · ${body.skipped_text_values} non-numeric values in measure columns were skipped`
                : "";
            const undated = body.unread_dates
                ? ` · ${body.unread_dates} values in Date columns are not full dates and were kept as text`
                : "";
            const differing = body.no_total_conflicts
                ? ` · ${body.no_total_conflicts} No total cells were left empty: the file has different values for them`
                : "";
            const linked = (body.calendar_linked || []).length ? ` · on the calendar: ${body.calendar_linked.join(", ")}` : "";
            hsShowMessage(`Imported ${body.source_rows} rows into ${body.cells} cells${skipped}${undated}${differing}${linked}`, false);
        });
    } catch (error) {
        errorBox.textContent = error.message;
    } finally {
        confirmButton.disabled = false;
    }
}
