// HyperSheet — Local (preview)
// The workbook (.hyper) is opened, calculated and saved in this browser only (DuckDB-WASM).
// Nothing is sent to the server. Save writes back to the file the user picked
// (File System Access API: Chrome / Edge, needs HTTPS or localhost); otherwise it downloads.

const CFG = window.HS_DUCKDB;
const $ = sel => document.querySelector(sel);

const state = {
    duckdb: null, db: null, conn: null,
    handle: null, fileName: null, dirty: false,
    dims: [], members: {}, memberName: {}, formulas: {}, measureDim: null,
    rows: null, cols: null, filters: {},
};

// ---------------------------------------------------------------- helpers

function message(text, isError) {
    const box = $("#localMessage");
    box.textContent = text || "";
    box.classList.toggle("error", Boolean(isError));
    box.hidden = !text;
}

function esc(v) {
    return String(v ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}

function sqlStr(s) {
    return "'" + String(s).replaceAll("'", "''") + "'";
}

async function q(sql) {
    const table = await state.conn.query(sql);
    return table.toArray().map(r => r.toJSON());
}

function num(v) {
    return typeof v === "bigint" ? Number(v) : v;
}

function setDirty(d) {
    state.dirty = d;
    $("#localDirty").textContent = !state.fileName ? "" : d ? "● Unsaved changes" : "All changes saved ✓";
    $("#localDirty").classList.toggle("dirty", d);
}

const fmt = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });

// ---------------------------------------------------------------- engine

async function startEngine() {
    const duckdb = await import(CFG.jsBase + "duckdb-bundle.mjs");
    const bundles = {
        mvp: { mainModule: CFG.wasmBase + "duckdb-mvp.wasm", mainWorker: CFG.jsBase + "duckdb-browser-mvp.worker.js" },
        eh: { mainModule: CFG.wasmBase + "duckdb-eh.wasm", mainWorker: CFG.jsBase + "duckdb-browser-eh.worker.js" },
    };
    const bundle = await duckdb.selectBundle(bundles);
    const worker = new Worker(bundle.mainWorker);
    const db = new duckdb.AsyncDuckDB(new duckdb.VoidLogger(), worker);
    await db.instantiate(bundle.mainModule);
    state.duckdb = duckdb;
    state.db = db;
    state.conn = await db.connect();
    const v = await q("SELECT version() AS v");
    $("#localEngine").textContent = `Engine: DuckDB ${v[0].v} (in this browser)`;
    ["#localOpen", "#localSave", "#localSaveAs"].forEach(s => { $(s).disabled = false; });
}

// ---------------------------------------------------------------- open / save

const PICKER_TYPES = [{ description: "HyperSheet workbook", accept: { "application/octet-stream": [".hyper"] } }];

async function pickFile() {
    if (window.showOpenFilePicker) {
        const [handle] = await window.showOpenFilePicker({ types: PICKER_TYPES, excludeAcceptAllOption: false });
        return { handle, file: await handle.getFile() };
    }
    // Firefox / Safari: no write-back, Save downloads a copy
    return new Promise((resolve, reject) => {
        const input = document.createElement("input");
        input.type = "file";
        input.accept = ".hyper";
        input.onchange = () => input.files[0] ? resolve({ handle: null, file: input.files[0] }) : reject(new Error("cancelled"));
        input.click();
    });
}

async function openWorkbook(picked) {
    if (state.dirty && !confirm("Unsaved changes will be lost. Open another workbook?")) return;
    let chosen = picked;
    try {
        chosen = chosen || await pickFile();
    } catch (error) {
        if (error.name !== "AbortError" && error.message !== "cancelled") message(error.message, true);
        return;
    }
    message("Opening…");
    const bytes = new Uint8Array(await chosen.file.arrayBuffer());
    try {
        await loadBytes(bytes);
    } catch (error) {
        const text = String(error.message || error);
        message(text.includes("version number")
            ? "This workbook was saved by a newer engine and cannot be opened in the browser yet. Ask Claude to convert it (app.tools.browser_compat)."
            : `Could not open: ${text}`, true);
        return;
    }
    state.handle = chosen.handle;
    state.fileName = chosen.file.name;
    $("#localTitle").textContent = chosen.file.name.replace(/\.hyper$/i, "");
    document.title = `${$("#localTitle").textContent} — HyperSheet`;
    await loadModel();
    setDirty(false);
    message(state.handle ? `Opened ${chosen.file.name}. Save writes back to this file.`
        : `Opened ${chosen.file.name}. This browser cannot write files directly: Save downloads a copy.`);
}

// The workbook is the engine's main database ("work.hyper", in this tab's memory).
// Saving closes it for a moment so the file is complete (no .wal), takes its bytes and reopens it.
const WORK = "work.hyper";

async function openWork() {
    await state.db.open({ path: WORK, accessMode: state.duckdb.DuckDBAccessMode.READ_WRITE });
    state.conn = await state.db.connect();
}

async function closeWork() {
    if (state.conn) {
        await state.conn.close();
        state.conn = null;
    }
    await state.db.open({ path: ":memory:" });
}

async function loadBytes(bytes) {
    await closeWork();
    await state.db.dropFiles();
    await state.db.registerFileBuffer(WORK, bytes);
    try {
        await openWork();
        const meta = await q("SELECT value FROM hs_meta WHERE key = 'format_version'");
        if (!meta.length) throw new Error("This is not a HyperSheet workbook");
    } catch (error) {
        await closeWork();
        state.conn = await state.db.connect();
        throw error.message && error.message.includes("hs_meta") ? new Error("This is not a HyperSheet workbook") : error;
    }
    await q("CREATE TABLE IF NOT EXISTS hs_formulas (member_id INTEGER, tokens VARCHAR NOT NULL)");
}

async function workbookBytes() {
    await closeWork();
    try {
        return await state.db.copyFileToBuffer(WORK);
    } finally {
        await openWork();
    }
}

async function writeTo(handle, bytes) {
    if (handle.queryPermission && (await handle.queryPermission({ mode: "readwrite" })) !== "granted") {
        if ((await handle.requestPermission({ mode: "readwrite" })) !== "granted") throw new Error("Permission to write was not given");
    }
    const writable = await handle.createWritable();
    await writable.write(bytes);
    await writable.close();
}

function download(bytes, name) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([bytes], { type: "application/octet-stream" }));
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

async function save(asNew) {
    if (!state.fileName) {
        message("Open a workbook first.", true);
        return;
    }
    try {
        const bytes = await workbookBytes();
        let handle = asNew ? null : state.handle;
        if (!handle && window.showSaveFilePicker) {
            handle = await window.showSaveFilePicker({ suggestedName: state.fileName, types: PICKER_TYPES });
        }
        if (handle) {
            await writeTo(handle, bytes);
            state.handle = handle;
            state.fileName = handle.name || state.fileName;
            $("#localTitle").textContent = state.fileName.replace(/\.hyper$/i, "");
            message(`Saved to ${state.fileName} on this computer (${fmt.format(bytes.length / 1024)} KB).`);
        } else {
            download(bytes, state.fileName);
            message(`Downloaded ${state.fileName}.`);
        }
        setDirty(false);
    } catch (error) {
        if (error.name === "AbortError") return;
        message(`Could not save: ${error.message || error}`, true);
    }
}

// ---------------------------------------------------------------- model

async function loadModel() {
    state.dims = (await q("SELECT id, name FROM hs_dimensions ORDER BY sort_order")).map(d => ({ id: num(d.id), name: d.name }));
    state.members = {};
    state.memberName = {};
    for (const m of await q("SELECT id, dimension_id, name FROM hs_members ORDER BY sort_order")) {
        const did = num(m.dimension_id);
        (state.members[did] = state.members[did] || []).push({ id: num(m.id), name: m.name });
        state.memberName[num(m.id)] = m.name;
    }
    state.formulas = {};
    for (const f of await q("SELECT member_id, tokens FROM hs_formulas")) {
        state.formulas[num(f.member_id)] = JSON.parse(f.tokens);
    }
    const md = await q("SELECT value FROM hs_meta WHERE key = 'measure_dimension'");
    state.measureDim = md.length ? md[0].value : null;
    let layout = null;
    try {
        const l = await q("SELECT value FROM hs_meta WHERE key = 'layout'");
        layout = l.length ? JSON.parse(l[0].value) : null;
    } catch (error) { layout = null; }

    const byName = n => state.dims.find(d => d.name === n);
    const pick = (list, fallback) => (list && list.length && byName(list[0])) ? byName(list[0]).id : fallback;
    state.rows = pick(layout && layout.rows, state.dims[0] && state.dims[0].id);
    const measure = state.measureDim && byName(state.measureDim);
    state.cols = pick(layout && layout.columns, measure ? measure.id : (state.dims[1] || state.dims[0]).id);
    if (state.cols === state.rows) state.cols = (state.dims.find(d => d.id !== state.rows) || {}).id ?? null;
    state.filters = {};
    renderControls();
    await renderPivot();
    $("#localWorkspace").hidden = false;
}

function isFormula(mid) {
    return Object.prototype.hasOwnProperty.call(state.formulas, mid);
}

function renderControls() {
    const opts = sel => state.dims.map(d => `<option value="${d.id}" ${d.id === sel ? "selected" : ""}>${esc(d.name)}</option>`).join("");
    $("#localRows").innerHTML = opts(state.rows);
    $("#localCols").innerHTML = '<option value="">(none)</option>' + opts(state.cols);
    $("#localRows").onchange = e => { state.rows = Number(e.target.value); if (state.cols === state.rows) state.cols = null; renderControls(); renderPivot(); };
    $("#localCols").onchange = e => { state.cols = e.target.value ? Number(e.target.value) : null; if (state.cols === state.rows) state.rows = state.dims.find(d => d.id !== state.cols).id; renderControls(); renderPivot(); };
    const others = state.dims.filter(d => d.id !== state.rows && d.id !== state.cols);
    $("#localFilters").innerHTML = others.map(d => `
        <label>${esc(d.name)}
            <select data-dim="${d.id}">
                <option value="">All</option>
                ${(state.members[d.id] || []).map(m => `<option value="${m.id}" ${state.filters[d.id] === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
            </select>
        </label>`).join("");
    $("#localFilters").querySelectorAll("select").forEach(s => {
        s.onchange = () => {
            const did = Number(s.dataset.dim);
            if (s.value) state.filters[did] = Number(s.value); else delete state.filters[did];
            renderPivot();
        };
    });
    for (const k of Object.keys(state.filters)) {
        if (Number(k) === state.rows || Number(k) === state.cols) delete state.filters[k];
    }
}

// ---------------------------------------------------------------- formulas (same rules as the server)

function parseTokens(tokens) {
    let pos = 0;
    const peek = () => tokens[pos];
    const expr = () => {
        let node = term();
        while (peek() && peek()[0] === "op" && "+-".includes(peek()[1])) { const op = tokens[pos++][1]; node = ["bin", op, node, term()]; }
        return node;
    };
    const term = () => {
        let node = unary();
        while (peek() && peek()[0] === "op" && "*/".includes(peek()[1])) { const op = tokens[pos++][1]; node = ["bin", op, node, unary()]; }
        return node;
    };
    const unary = () => {
        const t = peek();
        if (t && t[0] === "op" && "+-".includes(t[1])) { pos++; const inner = unary(); return t[1] === "-" ? ["neg", inner] : inner; }
        return atom();
    };
    const atom = () => {
        const t = tokens[pos++];
        if (!t) throw new Error("Formula ends too early");
        if (t[0] === "num") return ["num", t[1]];
        if (t[0] === "ref") return ["ref", t[1]];
        if (t[0] === "mkt") return ["mkt", t[1]];
        if (t[0] === "(") { const n = expr(); pos++; return n; }
        throw new Error("Bad formula");
    };
    return expr();
}

function evaluate(node, valueOf) {
    // null = no data. + and −: a missing side counts as 0; × and ÷: missing side → no data; ÷0 → no data
    switch (node[0]) {
        case "num": return node[1];
        case "ref": return valueOf(node[1]);
        case "mkt": return null;   // market data: not in the local preview yet
        case "neg": { const v = evaluate(node[1], valueOf); return v === null ? null : -v; }
        default: {
            const [, op, l, r] = node;
            const a = evaluate(l, valueOf), b = evaluate(r, valueOf);
            if (op === "+" || op === "-") {
                if (a === null && b === null) return null;
                return op === "+" ? (a || 0) + (b || 0) : (a || 0) - (b || 0);
            }
            if (a === null || b === null) return null;
            if (op === "*") return a * b;
            return b === 0 ? null : a / b;
        }
    }
}

// ---------------------------------------------------------------- pivot

async function renderPivot() {
    const table = $("#localTable");
    const rowDim = state.rows, colDim = state.cols;
    const rowMembers = state.members[rowDim] || [];
    const colMembers = colDim ? (state.members[colDim] || []) : [{ id: null, name: "Total" }];

    // dimensions grouped in SQL: the axes + filter dimensions set to a formula member (computed afterwards)
    const groupDims = [rowDim];
    if (colDim) groupDims.push(colDim);
    const where = [];
    for (const [k, mid] of Object.entries(state.filters)) {
        const did = Number(k);
        if (isFormula(mid)) groupDims.push(did);
        else where.push(`d_${did} = ${mid}`);
    }
    const cols = groupDims.map(d => `d_${d}`);
    const rows = await q(`SELECT ${cols.join(", ")}, sum(value) AS v FROM hs_cells ${where.length ? "WHERE " + where.join(" AND ") : ""} GROUP BY ${cols.join(", ")}`);
    const lookup = new Map();
    for (const r of rows) lookup.set(cols.map(c => num(r[c])).join("|"), r.v === null ? null : Number(r.v));

    const memo = new Map();
    const cell = (key, depth = 0) => {
        const k = key.join("|");
        if (memo.has(k)) return memo.get(k);
        if (depth > 50) throw new Error("Formulas nested too deep");
        let result = null;
        const pos = key.findIndex(mid => isFormula(mid));
        if (pos >= 0) {
            result = evaluate(parseTokens(state.formulas[key[pos]]), ref => cell(key.map((m, i) => (i === pos ? ref : m)), depth + 1));
        } else {
            result = lookup.has(k) ? lookup.get(k) : null;
        }
        memo.set(k, result);
        return result;
    };
    const extra = groupDims.slice(colDim ? 2 : 1).map(d => state.filters[d]);

    const header = `<tr><th>${esc(state.dims.find(d => d.id === rowDim).name)}</th>${colMembers.map(m =>
        `<th class="${m.id !== null && isFormula(m.id) ? "formula" : ""}">${esc(m.name)}</th>`).join("")}</tr>`;
    const body = rowMembers.map(rm => `<tr><th class="${isFormula(rm.id) ? "formula" : ""}">${esc(rm.name)}</th>${colMembers.map(cm => {
        const key = colDim ? [rm.id, cm.id, ...extra] : [rm.id, ...extra];
        const v = cell(key);
        const f = isFormula(rm.id) || (cm.id !== null && isFormula(cm.id)) || extra.some(isFormula);
        return `<td class="${f ? "formula" : ""}" data-r="${rm.id}" data-c="${cm.id ?? ""}">${v === null ? "" : esc(fmt.format(v))}</td>`;
    }).join("")}</tr>`).join("");
    table.innerHTML = `<thead>${header}</thead><tbody>${body}</tbody>`;
    table.querySelectorAll("td").forEach(td => td.addEventListener("dblclick", () => editCell(td)));
}

// ---------------------------------------------------------------- write a value

function cellCoords(td) {
    const coords = { [state.rows]: Number(td.dataset.r) };
    if (state.cols) coords[state.cols] = Number(td.dataset.c);
    for (const d of state.dims) {
        if (coords[d.id] !== undefined) continue;
        if (state.filters[d.id] === undefined) return { error: `Choose one ${d.name} in the filters to write a value here (this cell is a total).` };
        coords[d.id] = state.filters[d.id];
    }
    if (Object.values(coords).some(isFormula)) return { error: "This cell is calculated by a formula." };
    return { coords };
}

function editCell(td) {
    const { coords, error } = cellCoords(td);
    if (error) {
        message(error, true);
        return;
    }
    const old = td.textContent;
    const input = document.createElement("input");
    input.className = "local-cell-input";
    input.value = old;
    td.textContent = "";
    td.appendChild(input);
    input.focus();
    input.select();
    let done = false;
    const finish = async commit => {
        if (done) return;
        done = true;
        if (!commit) { td.textContent = old; return; }
        const text = input.value.trim();
        let value = null;
        if (text !== "") {
            // 1.234,5 (Turkish) or 1234.5
            value = text.includes(",") ? Number(text.replace(/\./g, "").replace(",", ".")) : Number(text);
            if (!Number.isFinite(value)) { message(`Not a number: ${text}`, true); td.textContent = old; return; }
        }
        try {
            const match = Object.entries(coords).map(([d, m]) => `d_${d} = ${m}`).join(" AND ");
            await state.conn.query(`DELETE FROM hs_cells WHERE ${match}`);
            if (value !== null) {
                const names = Object.keys(coords).map(d => `d_${d}`).join(", ");
                await state.conn.query(`INSERT INTO hs_cells (${names}, value) VALUES (${Object.values(coords).join(", ")}, ${value})`);
            }
            setDirty(true);
            message("");
        } catch (e) {
            message(`Could not write: ${e.message || e}`, true);
        }
        await renderPivot();
    };
    input.addEventListener("keydown", e => {
        if (e.key === "Enter") finish(true);
        if (e.key === "Escape") finish(false);
    });
    input.addEventListener("blur", () => finish(true));
}

// ---------------------------------------------------------------- wiring

window.addEventListener("beforeunload", e => {
    if (state.dirty) { e.preventDefault(); e.returnValue = ""; }
});
document.addEventListener("keydown", e => {
    const ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && e.key.toLowerCase() === "o") { e.preventDefault(); if (!$("#localOpen").disabled) openWorkbook(); }
    if (ctrl && e.key.toLowerCase() === "s") { e.preventDefault(); if (!$("#localSave").disabled) save(false); }
});
$("#localOpen").addEventListener("click", () => openWorkbook());
$("#localSave").addEventListener("click", () => save(false));
$("#localSaveAs").addEventListener("click", () => save(true));

// test hook (Playwright): open bytes without the picker
window.hsLocal = { state, openWorkbook, save, workbookBytes, renderPivot };

startEngine().catch(error => {
    $("#localEngine").textContent = "Engine could not start";
    message(`The engine could not be loaded: ${error.message || error}. It is downloaded once from cdn.jsdelivr.net (~36 MB).`, true);
});
