// Chart (Yuri, 31 Dec, item 15): draws what the Workbook table shows, one measure at a time, as bars or
// a line. It is redrawn with the table, so it follows Rows, Columns, Filters and the open groups.

const HS_CHART_SERIES = 6;      // as many colors as can be told apart
const HS_CHART_BARS = 60;       // more items than this on one axis are not drawn, and the chart says so
const hsChart = { type: "bar", measure: null, slots: new Map(), slotsOf: "", totals: new WeakMap() };

// The table as { measures, measure, x: [labels], series: [{ name, values }], time, moreX, moreSeries }.
// Totals are not drawn beside their own parts: an open group gives its rows, a closed one its total.
// shown: the table on screen (hsGroupedResult); totals: { depth of a closed group: its total for each
// measure } (hsChartTotals); isTime(dimension).
function hsChartTable(shown, totals, measureDim, wanted, isTime) {
    const l = shown.layout, onRows = l.rows.indexOf(measureDim), onColumns = l.columns.indexOf(measureDim);
    const label = (headers, at) => headers.filter((h, i) => i !== at && h !== "").join(" · ");
    let lines = [];
    shown.row_headers.forEach((headers, r) => {
        const sub = shown.sub[r];
        if (sub < 0 || (sub > 0 && shown.open[r])) return;
        if (onRows < 0 || sub === 0 || sub > onRows) {
            lines.push({ headers, values: shown.values[r] });
            return;
        }
        // a closed group adds different measures together: take its total for each measure instead
        const level = totals[sub];
        if (!level) return;
        const place = new Map(level.column_headers.map((h, c) => [JSON.stringify(h), c]));
        level.row_headers.forEach((h, i) => {
            if (!h.slice(0, sub).every((v, k) => v === headers[k])) return;
            lines.push({
                headers: l.rows.map((_, k) => (k < sub ? h[k] : k === onRows ? h[sub] : "")),
                values: shown.column_headers.map(c => level.values[i][place.get(JSON.stringify(c))] ?? null),
            });
        });
    });
    const columns = shown.column_headers.map((headers, c) => ({ headers, c }));
    const measures = [...new Set(onRows >= 0 ? lines.map(x => x.headers[onRows]) : onColumns >= 0 ? columns.map(x => x.headers[onColumns]) : [])];
    const measure = measures.includes(wanted) ? wanted : measures[0] ?? null;
    lines = lines.filter(x => onRows < 0 || x.headers[onRows] === measure);
    const kept = columns.filter(x => onColumns < 0 || x.headers[onColumns] === measure);

    const dims = (list, at) => list.filter((d, i) => i !== at);
    const used = l.rows.filter((_, i) => lines.some(line => line.headers[i] !== "")); // inside closed groups: not drawn
    const rowDims = used.filter(d => d !== measureDim), columnDims = dims(l.columns, onColumns);
    // Time runs along the axis when it is on Columns (Ocak … Aralık); otherwise the rows do
    const across = columnDims.length > 0 && (!rowDims.length
        || (columnDims.some(isTime) && !rowDims.some(isTime) && kept.length > 3));
    const grid = lines.map(x => kept.map(c => x.values[c.c] ?? null));
    const rowNames = lines.map(x => label(x.headers, onRows)), columnNames = kept.map(x => label(x.headers, onColumns));
    let x = across ? columnNames : rowNames;
    let series = across ? rowNames.map((name, r) => ({ name, values: grid[r] }))
        : columnNames.map((name, c) => ({ name, values: grid.map(row => row[c]) }));
    const filled = v => typeof v === "number";
    series = series.filter(s => s.values.some(filled));
    const places = x.map((_, i) => i).filter(i => series.some(s => filled(s.values[i])));
    const drawn = places.slice(0, HS_CHART_BARS);
    x = drawn.map(i => x[i]);
    series = series.map(s => ({ ...s, values: drawn.map(i => (filled(s.values[i]) ? s.values[i] : null)) }));
    const size = s => s.values.reduce((sum, v) => sum + Math.abs(v || 0), 0);
    const largest = new Set([...series].sort((a, b) => size(b) - size(a)).slice(0, HS_CHART_SERIES));
    const all = series.length;
    series = series.filter(s => largest.has(s));
    const xDims = across ? columnDims : rowDims;
    return { measures, measure, x, series, xDims, seriesDims: across ? rowDims : columnDims, time: xDims.some(isTime), moreX: places.length - drawn.length, moreSeries: all - series.length };
}

// With Measures inside the groups, the row of a closed group adds different measures together. Its total
// for each measure is asked here, once for each table: { depth: pivot answer }.
async function hsChartTotals(shown, raw, measureDim) {
    const l = shown.layout, onRows = l.rows.indexOf(measureDim);
    const depths = [...new Set(shown.sub.filter((sub, r) => sub > 0 && sub <= onRows && !shown.open[r]))];
    if (!hsChart.totals.has(raw)) hsChart.totals.set(raw, {});
    const known = hsChart.totals.get(raw);
    for (const depth of depths.filter(d => !known[d])) {
        known[depth] = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(hsState.file)}/pivot`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ rows: [...l.rows.slice(0, depth), measureDim], columns: l.columns, filters: l.filters }),
        });
    }
    return known;
}

// A color belongs to its item: filtering others away does not repaint it
function hsChartColors(series, slots) {
    const names = new Set(series.map(s => s.name));
    [...slots.keys()].forEach(name => { if (!names.has(name)) slots.delete(name); });
    const used = new Set(slots.values());
    series.forEach(s => {
        if (slots.has(s.name)) return;
        let n = 1;
        while (used.has(n)) n++;
        used.add(n);
        slots.set(s.name, n);
    });
    return series.map(s => slots.get(s.name));
}

function hsChartLegend(series, colors) {
    return series.length < 2 ? "" : `<div class="chart-legend">${series.map((s, i) =>
        `<span><i style="background:var(--series-${colors[i]})"></i>${hsEscape(s.name)}</span>`).join("")}</div>`;
}

function hsChartTip(table, colors, i, code) {
    const { series, x } = table;
    return hsEscape([x[i] || "Total", ...series.map((s, n) => (series.length > 1
        ? `~${colors[n]}${s.name}: ${hsSideNumber(s.values[i], code)}` : hsSideNumber(s.values[i], code)))].join("|"));
}

function hsShortLabel(text, length) {
    return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

// Items of the rows: bars lie down, so that their names can be read
function hsBarsLying(table, colors, code, width) {
    const { x, series } = table;
    const values = series.flatMap(s => s.values).filter(v => v !== null);
    const low = Math.min(0, ...values), range = (Math.max(0, ...values) - low) || 1;
    const thick = series.length === 1 ? 14 : series.length < 4 ? 10 : 7, room = series.length === 1 ? 64 : 4;
    const left = Math.min(130, 12 + 6.4 * Math.max(...x.map(t => Math.min(t.length, 20))));
    const at = v => left + (v - low) / range * (width - left - room);
    const step = series.length * (thick + 2) + (series.length === 1 ? 12 : 14);
    const height = x.length * step + 4;
    return `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Bar chart">
        ${x.map((name, i) => {
            const top = i * step + 6, middle = top + (series.length * (thick + 2) - 2) / 2;
            return `<g class="chart-group"><rect class="back" x="0" y="${i * step}" width="${width}" height="${step}" rx="6"/>
                <text class="tick" x="${left - 8}" y="${middle + 4}" text-anchor="end">${hsEscape(hsShortLabel(name || "Total", 20))}</text>
                ${series.map((s, n) => {
                    const v = s.values[i];
                    if (v === null) return "";
                    const from = at(Math.min(0, v)), size = Math.max(1.5, Math.abs(at(v) - at(0)));
                    return `<path fill="var(--series-${colors[n]})" d="${hsBarPath(from, top + n * (thick + 2), size, thick, v < 0 ? "left" : "right")}"/>
                        ${series.length === 1 ? `<text class="amount" x="${v < 0 ? at(0) + 6 : from + size + 6}" y="${middle + 4}">${hsEscape(hsSideShort(v, code))}</text>` : ""}`;
                }).join("")}<rect class="hit" x="0" y="${i * step}" width="${width}" height="${step}" data-tip="${hsChartTip(table, colors, i, code)}"/></g>`;
        }).join("")}<path class="base" d="M${at(0)} 0V${height}"/></svg>`;
}

// A bar with its far end rounded; the end on the baseline stays square
function hsBarPath(x, y, w, h, end) {
    const r = Math.min(4, w, h, end === "up" || end === "down" ? w / 2 : h / 2);
    if (end === "right") return `M${x} ${y}h${w - r}q${r} 0 ${r} ${r}v${h - 2 * r}q0 ${r} ${-r} ${r}h${r - w}z`;
    if (end === "left") return `M${x + w} ${y}h${r - w}q${-r} 0 ${-r} ${r}v${h - 2 * r}q0 ${r} ${r} ${r}h${w - r}z`;
    if (end === "up") return `M${x} ${y + h}v${r - h}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}v${h - r}z`;
    return `M${x} ${y}v${h - r}q0 ${r} ${r} ${r}h${w - 2 * r}q${r} 0 ${r} ${-r}v${r - h}z`;
}

// Time, or a line: the axis runs from left to right
function hsChartUpright(table, colors, code, room, type) {
    const { x, series } = table;
    const values = series.flatMap(s => s.values).filter(v => v !== null);
    const { from, to, ticks } = hsNiceScale(values, 4);
    const names = ticks.map(t => hsSideShort(t, code));
    const left = 10 + 6.4 * Math.max(...names.map(n => n.length)), top = 12, bottom = 28, height = 300;
    const smallest = type === "bar" ? series.length * 6 + 8 : 14;
    const width = Math.max(room, left + 10 + x.length * smallest);
    const step = (width - left - 10) / x.length;
    const mid = i => left + (i + 0.5) * step;
    const y = v => top + (to - v) / (to - from) * (height - top - bottom);
    const longest = Math.min(12, Math.max(...x.map(t => t.length)));
    const every = Math.ceil((longest * 6.4 + 8) / step);
    const thick = Math.min(26, (step * 0.72 - (series.length - 1) * 2) / series.length);
    const bars = i => series.map((s, n) => {
        const v = s.values[i];
        if (v === null) return "";
        const start = mid(i) - (series.length * (thick + 2) - 2) / 2 + n * (thick + 2);
        const size = Math.max(1.5, Math.abs(y(v) - y(0)));
        return `<path fill="var(--series-${colors[n]})" d="${hsBarPath(start, v < 0 ? y(0) : y(0) - size, thick, size, v < 0 ? "down" : "up")}"/>`;
    }).join("");
    const line = (s, n) => {
        const runs = [];
        s.values.forEach((v, i) => {
            if (v === null) return;
            if (i && s.values[i - 1] !== null) runs[runs.length - 1].push(i); else runs.push([i]);
        });
        const color = `var(--series-${colors[n]})`;
        const path = run => run.map((i, k) => `${k ? "L" : "M"}${mid(i).toFixed(1)} ${y(s.values[i]).toFixed(1)}`).join("");
        return runs.map(run => `${series.length === 1 && run.length > 1 ? `<path fill="url(#chartArea)" d="${path(run)}L${mid(run[run.length - 1])} ${y(0)}L${mid(run[0])} ${y(0)}Z"/>` : ""}
            <path class="line" stroke="${color}" d="${path(run)}"/>`).join("")
            + (x.length <= 24 ? s.values.map((v, i) => (v === null ? "" : `<circle cx="${mid(i)}" cy="${y(v)}" r="3.5" fill="${color}"/>`)).join("")
                : runs.filter(r => r.length === 1).map(([i]) => `<circle cx="${mid(i)}" cy="${y(s.values[i])}" r="3.5" fill="${color}"/>`).join(""));
    };
    return `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${type === "bar" ? "Bar" : "Line"} chart">
        <defs><linearGradient id="chartArea" x1="0" y1="0" x2="0" y2="1"><stop class="area-1" offset="0"/><stop class="area-2" offset="1"/></linearGradient></defs>
        ${ticks.map((t, i) => `<path class="${Math.abs(t) < 1e-9 ? "base" : "grid"}" d="M${left} ${y(t)}H${width}"/><text class="tick" x="${left - 8}" y="${y(t) + 4}" text-anchor="end">${hsEscape(names[i])}</text>`).join("")}
        ${x.map((name, i) => (i % every ? "" : `<text class="tick" x="${mid(i)}" y="${height - 8}" text-anchor="middle">${hsEscape(hsShortLabel(name || "Total", 12))}</text>`)).join("")}
        ${type === "line" ? "" : x.map((_, i) => bars(i)).join("")}
        ${x.map((_, i) => `<g class="chart-group"><path class="cross" d="M${mid(i)} ${top}V${height - bottom}"/><rect class="hit" x="${left + i * step}" y="0" width="${step}" height="${height}" data-tip="${hsChartTip(table, colors, i, code)}"/></g>`).join("")}
        ${type === "line" ? `<g class="chart-lines">${series.map(line).join("")}</g>` : ""}</svg>`;
}

async function hsDrawChart() {
    const box = document.querySelector("#sidePanel");
    const shown = hsState.lastResult, raw = hsSide.raw;
    if (!shown || !raw || !window.hsPivotMode) return;
    const model = hsState.model, measureDim = model.measure_dimension;
    let totals;
    try {
        totals = await hsChartTotals(shown, raw, measureDim);
    } catch (error) {
        box.innerHTML = hsSideEmpty("Chart", `The chart could not be drawn: ${hsEscape(error.message)}`);
        return;
    }
    if (hsState.lastResult !== shown || hsSide.open !== "chart") return; // another table came meanwhile
    box.classList.remove("loading");
    const time = model.comparison || {};
    const dates = (model.date_dimensions || []).map(d => d.name);
    const isTime = d => d === time.year || d === time.month || dates.some(n => d === n || d.startsWith(`${n} › `));
    const table = hsChartTable(shown, totals, measureDim, hsChart.measure, isTime);
    const picked = measureDim ? shown.layout.filters[measureDim] || hsMembers(measureDim) : [];
    const measure = table.measure || (picked.length === 1 ? picked[0] : null);
    const code = measure ? ((hsFormats().numbers || {})[measureDim] || {})[measure] || null : null;
    const slotsOf = JSON.stringify([shown.file, shown.layout.rows, shown.layout.columns]);
    if (hsChart.slotsOf !== slotsOf) Object.assign(hsChart, { slotsOf, slots: new Map() });
    const colors = hsChartColors(table.series, hsChart.slots);
    const width = box.clientWidth - 24 - 32;
    const what = measure || (picked.length > 1 ? "All measures added together" : "Total");
    const by = table.xDims.length ? ` by ${table.xDims.join(" and ")}` : "";
    const each = table.seriesDims.length && table.series.length > 1 ? `, for each ${table.seriesDims.join(" and ")}` : "";
    const notes = [];
    if (table.moreSeries) notes.push(`The largest ${table.series.length} of ${table.series.length + table.moreSeries} are drawn.`);
    if (table.moreX) notes.push(`The first ${table.x.length} of ${table.x.length + table.moreX} are drawn.`);
    notes.push("Use Filters, Rows and Columns to change it.");
    const drawing = !table.x.length ? '<p class="story-note">The table has no numbers to draw.</p>'
        : hsChart.type === "bar" && !table.time ? hsBarsLying(table, colors, code, width)
        : hsChartUpright(table, colors, code, width, hsChart.type);
    box.innerHTML = `<article class="side-card chart"><header><div class="story-title"><span>Chart</span>
            <button type="button" class="side-close" data-close aria-label="Close" title="Close the panel; the table gets the room">✕</button></div>
            <h3>${hsEscape(what + by + each)}</h3>
            <div class="chart-tools">${table.measures.length > 1 ? `<select id="chartMeasure" aria-label="Measure" title="Choose the measure to draw">${table.measures.map(m =>
                `<option ${m === table.measure ? "selected" : ""}>${hsEscape(m)}</option>`).join("")}</select>` : ""}
            <div class="story-tabs" role="group" aria-label="Kind of chart">${[["bar", "Bar"], ["line", "Line"]].map(([id, name]) =>
                `<button type="button" data-chart="${id}" aria-pressed="${id === hsChart.type}" title="Draw as ${name.toLowerCase()}${id === "bar" ? "s" : ""}">${name}</button>`).join("")}</div></div></header>
        ${hsChartLegend(table.series, colors)}<div class="chart-room">${drawing}</div><p class="story-note">${notes.join(" ")}</p></article>`;
}

document.addEventListener("DOMContentLoaded", () => {
    if (hsSideRemember("hsChart") === "line") hsChart.type = "line";
    const box = document.querySelector("#sidePanel");
    box.addEventListener("click", async event => {
        const button = event.target.closest("[data-chart]");
        if (!button) return;
        hsChart.type = button.dataset.chart;
        hsSideRemember("hsChart", hsChart.type);
        await hsDrawChart();
        box.querySelector(`[data-chart="${hsChart.type}"]`).focus();
    });
    box.addEventListener("change", async event => {
        if (event.target.id !== "chartMeasure") return;
        hsChart.measure = event.target.value;
        await hsDrawChart();
        box.querySelector("#chartMeasure").focus();
    });
});
