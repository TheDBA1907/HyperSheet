// The right side of the Workbook (Yuri, 31 Dec, item 15): Measures, Number and Chart, one at a time.
// Number: the story of the number clicked in the table, worked out in this browser (cell_story in
// app/storage/hyperfile.py). Chart: side-chart.js. The strip at the far right opens, changes and closes
// them; closed stays closed, so a wide table keeps its room.

const hsSide = {
    open: "measures",   // "measures" | "number" | "chart" | "" (closed)
    raw: null,          // the pivot answer on screen
    key: "",            // its workbook and layout: another one ends the story
    story: null,        // { filters, year, dimension, data }
    request: 0,
    timer: null,
};

function hsSideRemember(key, value) {
    try {
        if (value === undefined) return window.localStorage.getItem(key);
        window.localStorage.setItem(key, value);
    } catch (error) { /* not kept, still works */ }
    return null;
}

// ---- numbers and words -----------------------------------------------------------

function hsSideNumber(v, code) {
    if (v === null || v === undefined) return "–";
    return (code && window.hsFormatCode(v, code)) || hsNumber.format(v);
}

// 1.020.000 -> 1,02 Mn, 730.384,34 -> 730.384; a percentage and a small number stay as they are
function hsSideShort(v, code) {
    const size = Math.abs(v ?? 0);
    if (!code && size >= 1000 && size < 1e6) return hsNumber.format(Math.round(v));
    if (size < 1e6 || /^pct/.test(code || "")) return hsSideNumber(v, code);
    const sign = { try: "₺", usd: "$", eur: "€" }[(code || "").slice(0, 3)] || "";
    const [by, unit] = size >= 1e9 ? [1e9, "Mr"] : [1e6, "Mn"];
    return `${v < 0 ? "-" : ""}${sign}${hsNumber.format(size / by)} ${unit}`;
}

function hsSidePercent(part, signed) {
    const size = Math.abs(part * 100);
    if (size < 0.05) return "%0";
    const digits = size < 99.95 ? 1 : 0;
    const text = size.toLocaleString("tr-TR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    return `${part < 0 ? "-" : signed ? "+" : ""}%${text}`;
}

function hsSideChange(now, before) {
    return typeof now === "number" && typeof before === "number" && before !== 0 ? (now - before) / Math.abs(before) : null;
}

function hsSideChangeHtml(change, className) {
    if (change === null) return "";
    const flat = hsSidePercent(change) === "%0";
    const kind = flat ? "flat" : change > 0 ? "up" : "down";
    return `<span class="${className} ${kind}">${flat ? "" : change > 0 ? "▲ " : "▼ "}${hsSidePercent(change, true)}</span>`;
}

// The sentence under the number: how much more than last year, and who makes up most of it
function hsStorySentence(data, code, part) {
    const say = [];
    const { value, change } = data;
    const unknown = data.no_rate || [];
    if (unknown.length) say.push(`No TCMB dollar rate for ${hsShortList(unknown)}, so ${value === null ? "there is no dollar amount" : "there is nothing to compare with"}.`);
    if (value === null && unknown.length) return say.join(" ");
    if (value === null) return "There is no number here.";
    if (data.mixed) say.push("Different measures are added together here. Tick one in Measures, or put Measures on Columns.");
    if (change) {
        const diff = value - change.before;
        const points = /^pct/.test(code || "");
        const size = points ? `${hsNumber.format(Math.abs(diff) * (code === "pctv" ? 1 : 100))} points` : hsSideShort(Math.abs(diff), code);
        say.push(diff === 0 ? `The same as ${change.when}.` : `${size} ${diff > 0 ? "more" : "less"} than ${change.when}.`);
    } else if (data.year && data.years.length > 1 && !unknown.length) {
        say.push(`Nothing to compare with: ${data.year - 1} has no numbers for all of these months.`);
    } else if (!data.year && data.years.length > 1) {
        say.push("All these years together. Click a year below to see it alone.");
    }
    if (!data.mixed && part && part.adds_up && value > 0 && part.items.every(i => (i.now ?? 0) >= 0)) {
        const top = part.items[0].now / value >= 0.5 ? part.items.slice(0, 1) : part.items.slice(0, 2);
        const share = top.reduce((sum, i) => sum + (i.now || 0), 0) / value;
        if (share > 0 && part.items.length > top.length) {
            say.push(`${top.map(i => i.name).join(" and ")} ${top.length > 1 ? "make" : "makes"} up ${hsSidePercent(share)} of it.`);
        }
    }
    return say.join(" ");
}

// ---- the parts of the story --------------------------------------------------------

// A round number a little above the highest value, for the gridlines
function hsNiceStep(range, lines) {
    const raw = range / lines, power = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 2.5, 5, 10].map(n => n * power).find(n => n >= raw * 0.999);
}

function hsNiceScale(values, lines) {
    const low = Math.min(0, ...values), high = Math.max(0, ...values);
    const step = hsNiceStep((high - low) || 1, lines);
    const from = Math.floor(low / step + 1e-9) * step, to = Math.ceil(high / step - 1e-9) * step || step;
    const ticks = [];
    for (let i = 0; from + i * step <= to + step / 2; i++) ticks.push(from + i * step);
    return { from, to, ticks };
}

function hsStoryYears(data, code, width) {
    const years = data.years, height = 158, top = 26, bottom = 24, side = 20;
    const known = years.map(y => y.value).filter(v => v !== null);
    if (years.length < 2 || known.length < 2) return "";
    const { from, to, ticks } = hsNiceScale(known, 3);
    const x = i => side + i * (width - 2 * side) / (years.length - 1);
    const y = v => top + (to - v) / (to - from) * (height - top - bottom);
    const runs = [];
    years.forEach((point, i) => {
        if (point.value === null) return;
        if (i && years[i - 1].value !== null) runs[runs.length - 1].push(i); else runs.push([i]);
    });
    const line = run => run.map((i, n) => `${n ? "L" : "M"}${x(i).toFixed(1)} ${y(years[i].value).toFixed(1)}`).join("");
    const every = Math.ceil(years.length / Math.floor((width - 20) / 40));
    const picked = years.findIndex(p => p.year === data.year);
    const column = (width - 2 * side) / (years.length - 1);
    const shown = i => i === picked || (i % every === 0 && Math.abs(i - picked) >= (picked < 0 ? 0 : every === 1 ? 1 : every));
    const tip = p => `${p.only || ""} ${p.year}|${hsSideNumber(p.value, code)}`.trim();
    let mark = "";
    if (picked >= 0 && years[picked].value !== null) {
        const px = x(picked), py = y(years[picked].value);
        const anchor = px < 45 ? "start" : px > width - 45 ? "end" : "middle";
        mark = `<path class="drop" d="M${px} ${py + 8}V${height - bottom}"/>
            <circle class="halo" cx="${px}" cy="${py}" r="10"/><circle class="picked" cx="${px}" cy="${py}" r="5.5"/>
            <text class="value" x="${anchor === "middle" ? px : anchor === "start" ? px - 8 : px + 8}" y="${py - 14}" text-anchor="${anchor}">${hsEscape(hsSideShort(years[picked].value, code))}</text>`;
    }
    const partial = years.filter(p => p.only);
    return `<section><h4>${data.months ? `${hsEscape(data.months)} over the years` : "Over the years"}</h4>
        <svg class="story-years" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="group" aria-label="The number in each year">
        <defs><linearGradient id="storyArea" x1="0" y1="0" x2="0" y2="1"><stop class="area-1" offset="0"/><stop class="area-2" offset="1"/></linearGradient></defs>
        ${ticks.map(t => `<path class="${t === 0 ? "base" : "grid"}" d="M0 ${y(t)}H${width}"/>`).join("")}
        ${runs.filter(r => r.length > 1).map(r => `<path fill="url(#storyArea)" d="${line(r)}L${x(r[r.length - 1])} ${y(0)}L${x(r[0])} ${y(0)}Z"/><path class="line" d="${line(r)}"/>`).join("")}
        ${years.map((p, i) => (p.value === null || i === picked ? "" : `<circle class="dot ${p.only ? "partial" : ""}" cx="${x(i)}" cy="${y(p.value)}" r="3.5"/>`)).join("")}
        ${mark}
        ${years.map((p, i) => (shown(i) ? `<text class="year ${i === picked ? "on" : ""}" x="${x(i)}" y="${height - 6}" text-anchor="middle">${p.year}</text>` : "")).join("")}
        ${years.map((p, i) => (p.value === null ? "" : `<rect class="hit" data-year="${p.year}" data-tip="${hsEscape(tip(p))}" tabindex="0" role="button" aria-label="${hsEscape(tip(p).replace("|", ": "))}" x="${x(i) - column / 2}" y="0" width="${column}" height="${height}"/>`)).join("")}
        </svg>
        ${partial.length ? `<p class="story-note">Not full: ${partial.slice(0, 3).map(p => `${p.year} (${hsEscape(p.only)})`).join(", ")}${partial.length > 3 ? " …" : ""}</p>` : ""}</section>`;
}

function hsStoryParts(data, code, dimension) {
    if (!data.parts.length) return "";
    const part = data.parts.find(p => p.dimension === dimension) || data.parts[0];
    const rows = part.items.map(i => ({ ...i }));
    if (part.rest) rows.push({ name: `${part.rest.count} more`, now: part.rest.now, before: part.rest.before, rest: true });
    const numbers = rows.flatMap(r => [r.now, r.before]).filter(v => typeof v === "number");
    const low = Math.min(0, ...numbers), range = (Math.max(0, ...numbers) - low) || 1;
    const at = v => (v - low) / range * 100;
    const list = rows.map(r => {
        const now = r.now ?? 0;
        const tip = `${r.name}|${hsSideNumber(r.now, code)}${data.change && typeof r.before === "number" ? `|${data.change.when}: ${hsSideNumber(r.before, code)}` : ""}`;
        return `<li class="${r.rest ? "rest" : ""}" data-tip="${hsEscape(tip)}"><span class="name">${hsEscape(r.name)}</span>
            <span class="num">${r.now === null && r.rest ? "" : hsEscape(hsSideShort(r.now, code))}</span>
            ${data.change ? hsSideChangeHtml(hsSideChange(r.now, r.before), "delta") || '<span class="delta"></span>' : ""}
            <span class="track"><i style="left:${at(Math.min(0, now))}%;width:${Math.abs(now) / range * 100}%"></i>
            ${data.change && typeof r.before === "number" ? `<b style="left:${at(r.before)}%"></b>` : ""}</span></li>`;
    }).join("");
    return `<section><div class="story-head"><h4>${part.adds_up ? "What it is made of" : "One by one"}</h4>
        <div class="story-tabs" role="group" aria-label="Split by">${data.parts.map(p =>
            `<button type="button" data-part="${hsEscape(p.dimension)}" aria-pressed="${p === part}" title="Split by ${hsEscape(p.dimension)}">${hsEscape(p.dimension)}</button>`).join("")}</div></div>
        <ul class="story-bars ${data.change ? "compared" : ""}">${list}</ul>
        ${part.adds_up ? "" : '<p class="story-note">These do not add up to the number: it is an average or a calculation.</p>'}
        ${data.change ? `<p class="story-note"><span class="mark"></span>${hsEscape(data.change.when)}</p>` : ""}</section>`;
}

// One line from the slowest to the fastest. A member that grew far more than the others (from almost
// nothing) sits at the edge, so that it does not press the rest into one spot; its percent is written.
function hsGrowthRange(growths) {
    const at = q => growths[Math.round(q * (growths.length - 1))];
    const room = Math.max(3 * (at(0.75) - at(0.25)), 0.05);
    return [Math.max(growths[0], at(0.25) - room), Math.min(growths[growths.length - 1], at(0.75) + room)];
}

function hsStoryGrowth(data, width) {
    const growth = data.growth;
    if (!growth || !data.change) return "";
    const total = hsSideChange(data.value, data.change.before);
    const list = growth.items, first = list[0], last = list[list.length - 1];
    let [from, to] = hsGrowthRange(list.map(i => i.growth));
    if (total !== null) { from = Math.min(from, total); to = Math.max(to, total); }
    const pad = 9, height = 92, y = 42;
    const x = v => pad + (Math.min(Math.max(v, from), to) - from) / ((to - from) || 1) * (width - 2 * pad);
    const end = (item, anchor) => `<text class="who" x="${anchor === "start" ? 0 : width}" y="${y + 26}" text-anchor="${anchor}">${hsEscape(item.name.length > 20 ? `${item.name.slice(0, 19)}…` : item.name)}</text>
        <text class="much ${item.growth < 0 ? "down" : "up"}" x="${anchor === "start" ? 0 : width}" y="${y + 43}" text-anchor="${anchor}">${hsSidePercent(item.growth, true)}</text>`;
    const tx = total === null ? 0 : x(total);
    const anchor = tx < 50 ? "start" : tx > width - 50 ? "end" : "middle";
    return `<section><h4>Growth by ${hsEscape(growth.dimension)}</h4>
        <svg class="story-growth" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img"
            aria-label="From ${hsEscape(first.name)} ${hsSidePercent(first.growth, true)} to ${hsEscape(last.name)} ${hsSidePercent(last.growth, true)}">
        <path class="axis" d="M${pad} ${y}H${width - pad}"/>
        ${total === null ? "" : `<path class="total" d="M${tx} 18V${y + 12}"/><text class="year" x="${tx}" y="11" text-anchor="${anchor}">Total ${hsSidePercent(total, true)}</text>`}
        ${list.map((i, n) => `<circle class="${n === 0 || n === list.length - 1 ? "end" : ""}" cx="${x(i.growth).toFixed(1)}" cy="${y}" r="5.5"/>`).join("")}
        ${list.map(i => `<circle class="hit" cx="${x(i.growth).toFixed(1)}" cy="${y}" r="10" data-tip="${hsEscape(`${i.name}|${hsSidePercent(i.growth, true)}`)}"/>`).join("")}
        ${end(first, "start")}${end(last, "end")}</svg></section>`;
}

// ---- drawing -----------------------------------------------------------------------

function hsSideEmpty(title, text) {
    return `<div class="side-card side-empty"><button type="button" class="side-close" data-close aria-label="Close" title="Close the panel; the table gets the room">✕</button>
        <h3>${title}</h3><p>${text}</p></div>`;
}

function hsDrawStory(moved) {
    const box = document.querySelector("#sidePanel");
    const story = hsSide.story;
    if (!story || !story.data) {
        box.innerHTML = story ? '<div class="side-card side-wait" aria-label="Reading"><i></i><i></i><i></i><i></i></div>' : hsSideEmpty("Number", "Click a number in the table. You will see how it changed, how it went over the years and what it is made of.");
        return;
    }
    const data = story.data, measureDim = hsState.model.measure_dimension;
    data.mixed = Boolean(measureDim && !data.measure);
    const code = ((hsFormats().numbers || {})[measureDim] || {})[data.measure] || null;
    const part = data.parts.find(p => p.dimension === story.dimension) || data.parts[0];
    const width = box.clientWidth - 24 - 36; // the panel's and the card's own margins
    const title = [data.measure || (measureDim ? "All measures" : "Total"), ...data.place, data.when].filter(Boolean).join(" · ");
    const full = hsSideNumber(data.value, code);
    const number = full.length > 15 ? hsSideShort(data.value, code) : full;
    const scroll = box.scrollTop;
    box.innerHTML = `<article class="side-card story ${moved ? "moved" : ""}" aria-label="${hsEscape(title)}">
        <header><div class="story-title"><span title="${hsEscape(title)}">${hsEscape(title)}</span>
            <button type="button" class="side-close" data-close aria-label="Close" title="Close the panel; the table gets the room">✕</button></div>
            <div class="story-number"><strong title="${hsEscape(full)}">${hsEscape(number)}</strong>${data.change ? hsSideChangeHtml(hsSideChange(data.value, data.change.before), "pill") : ""}</div>
            <p>${hsEscape(hsStorySentence(data, code, part))}</p></header>
        ${hsStoryYears(data, code, width)}${hsStoryParts(data, code, story.dimension)}${hsStoryGrowth(data, width)}</article>`;
    box.scrollTop = moved ? 0 : scroll;
}

async function hsLoadStory(moved) {
    const story = hsSide.story;
    if (!story || hsSide.open !== "number") return;
    const request = ++hsSide.request, file = hsState.file;
    document.querySelector("#sidePanel").classList.add("loading");
    try {
        const data = await hsFetchJson(`${HS_API}/files/${encodeURIComponent(file)}/story`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ filters: story.filters, year: story.year }),
        });
        if (request !== hsSide.request || hsSide.story !== story || hsState.file !== file) return;
        story.data = data;
        story.stale = false;
        if (hsSide.open === "number") hsDrawStory(moved);
    } catch (error) {
        if (request !== hsSide.request || hsSide.story !== story) return;
        document.querySelector("#sidePanel").innerHTML = hsSideEmpty("Number", `This number could not be read: ${hsEscape(error.message)}`);
    } finally {
        if (request === hsSide.request) document.querySelector("#sidePanel").classList.remove("loading");
    }
}

function hsStorySoon(moved, wait) {
    clearTimeout(hsSide.timer);
    hsSide.timer = setTimeout(() => hsLoadStory(moved), wait);
}

// A click on a number of the table. It only selects the cell, as before; the panel follows a moment
// later, so that a double-click (typing, or the list of rows) is not disturbed.
function hsSideCellClicked(params) {
    const field = params.colDef.field || "", result = params.data && params.data._result;
    const event = params.event || {};
    if (!window.hsPivotMode || !result || !/^c\d+$/.test(field) || !hsSide.open || hsIsTyping()
        || event.shiftKey || event.ctrlKey || event.metaKey) return;
    const number = params.data[field];
    if (number === null || number === undefined || number === "") return;
    const filters = hsCellFilters(result, params.data._r, field);
    const before = hsSide.story;
    if (before && JSON.stringify(before.filters) === JSON.stringify(filters) && before.year === null && hsSide.open === "number") return;
    hsSide.story = { filters, year: null, dimension: before && before.dimension, data: null, stale: true };
    if (hsSide.open === "chart") return; // the chart stays; Number shows this cell when it is opened
    if (hsSide.open === "measures") {
        clearTimeout(hsSide.timer);
        hsSide.timer = setTimeout(() => {
            if (hsSide.open !== "measures" || hsIsTyping()) return;
            hsOpenSide("number");
            const cell = gridApi.getFocusedCell();   // the panel is wider: the clicked cell stays in sight
            if (cell) gridApi.ensureColumnVisible(cell.column);
        }, 350);
        return;
    }
    hsStorySoon(true, 200);
}

function hsApplySide() {
    const inTable = Boolean(window.hsPivotMode && hsState.file);
    const main = document.querySelector(".main");
    main.dataset.side = inTable ? hsSide.open || "closed" : "none";
    document.querySelectorAll(".side-rail [data-side]").forEach(b =>
        b.setAttribute("aria-pressed", String(b.dataset.side === hsSide.open)));
    const chart = document.querySelector("#chartButton");
    chart.hidden = !inTable;
    chart.setAttribute("aria-pressed", String(hsSide.open === "chart"));
}

function hsOpenSide(name) {
    hsSide.open = name;
    hsSideRemember("hsSide", name);
    clearTimeout(hsSide.timer);
    hsApplySide();
    const box = document.querySelector("#sidePanel");
    box.classList.remove("loading");
    if (name === "number") {
        box.innerHTML = "";
        hsDrawStory(true);
        if (hsSide.story && hsSide.story.stale) hsStorySoon(true, 30); // the panel is drawn first
    }
    if (name === "chart") hsDrawChart();
}

// The table was drawn, or got new numbers. null: there is no workbook on screen.
window.hsSideTable = function (raw) {
    const same = raw === hsSide.raw; // a group was opened or closed
    const key = raw ? `${raw.file}\n${raw.layoutKey}` : "";
    hsSide.raw = raw;
    if (key !== hsSide.key) hsSide.story = null;
    hsSide.key = key;
    hsApplySide();
    if (!raw) return;
    if (hsSide.open === "chart") hsDrawChart();
    if (same || !hsSide.story) {
        if (hsSide.open === "number" && !hsSide.story) hsDrawStory();
        return;
    }
    hsSide.story.stale = true;
    if (hsSide.open === "number") hsStorySoon(false, 200);
};

// ---- names and numbers while the mouse is on a mark ----------------------------------

function hsSideTip(target, event) {
    let tip = document.querySelector("#sideTip");
    if (!tip) {
        tip = document.createElement("div");
        tip.id = "sideTip";
        tip.setAttribute("role", "status");
        document.body.append(tip);
    }
    tip.hidden = !target;
    if (!target) return;
    tip.innerHTML = target.dataset.tip.split("|").map((line, i) => {
        const [color, text] = line.startsWith("~") ? [line[1], line.slice(2)] : [null, line];
        return `<div class="${i ? "" : "first"}">${color === null ? "" : `<i style="background:var(--series-${color})"></i>`}${hsEscape(text)}</div>`;
    }).join("");
    const size = tip.getBoundingClientRect();
    tip.style.left = `${Math.max(6, Math.min(event.clientX - size.width / 2, window.innerWidth - size.width - 6))}px`;
    tip.style.top = `${event.clientY - size.height - 14 > 6 ? event.clientY - size.height - 14 : event.clientY + 18}px`;
}

document.addEventListener("DOMContentLoaded", () => {
    const saved = hsSideRemember("hsSide");
    if (["measures", "number", "chart", ""].includes(saved)) hsSide.open = saved;
    const box = document.querySelector("#sidePanel");
    gridApi.addEventListener("cellClicked", hsSideCellClicked);
    document.querySelector(".side-rail").addEventListener("click", event => {
        const button = event.target.closest("[data-side]");
        if (button) hsOpenSide(button.dataset.side === hsSide.open ? "" : button.dataset.side);
    });
    document.querySelector("#chartButton").addEventListener("click", () => hsOpenSide(hsSide.open === "chart" ? "" : "chart"));
    const act = event => {
        const at = name => event.target.closest(`[data-${name}]`);
        if (at("close")) return hsOpenSide("");
        if (at("part")) {
            const name = at("part").dataset.part;
            hsSide.story.dimension = name;
            hsDrawStory();
            const tab = [...box.querySelectorAll("[data-part]")].find(b => b.dataset.part === name);
            if (tab) tab.focus();
            return undefined;
        }
        if (at("year")) {
            hsSide.story.year = Number(at("year").dataset.year);
            return hsLoadStory(false);
        }
        return undefined;
    };
    box.addEventListener("click", act);
    box.addEventListener("keydown", event => {
        if ((event.key === "Enter" || event.key === " ") && event.target.matches(".hit[data-year]")) {
            event.preventDefault();
            act(event);
        }
    });
    box.addEventListener("pointermove", event => hsSideTip(event.target.closest("[data-tip]"), event));
    box.addEventListener("pointerleave", event => hsSideTip(null, event));
    box.addEventListener("pointerdown", event => hsSideTip(null, event));
    let width = window.innerWidth;
    window.addEventListener("resize", () => {
        if (width === window.innerWidth || !window.hsPivotMode) return;
        width = window.innerWidth;
        if (hsSide.open === "number") hsDrawStory(); else if (hsSide.open === "chart") hsDrawChart();
    });
    hsApplySide();
});
