/*
 * Untangle Data for a CSV: row count -> questions one at a time -> clean Workbench sheet + report.
 *
 * The answers live here, in the order they were given. Every step sends all of them and the
 * file is cleaned again from the start (app/services/untangle.py), so "Back" is only taking
 * the last answer away.
 */

(function () {
    const API = `${HS_API}/untangle`;
    const $ = id => document.getElementById(id);
    let session = null;     // { id, answers: [[question id, answer]], step }
    let busy = false;

    const INPUTS = {
        replace: { label: "Doğru değer", placeholder: "örn. 1.250,00" },
        names: { label: "Doğru ad", placeholder: "Bütün bu yazımların yerine" },
        cells: { label: "Satırın doğru hücreleri" },
    };

    // ------------------------------------------------------------------ steps

    async function send(url, options) {
        if (busy) return null;
        busy = true;
        $("untangleError").textContent = "";
        $("untangleModal").classList.add("untangle-busy");
        try {
            return await hsWait("Untangling…", () => hsFetchJson(url, options));
        } finally {
            busy = false;
            $("untangleModal").classList.remove("untangle-busy");
        }
    }

    function step(answers, sheet = false) {
        return send(`${API}/${session.id}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                answers: Object.fromEntries(answers), sha256: session.step ? session.step.sha256 : null, sheet,
            }),
        });
    }

    async function start(request) {
        hsShowMessage("", false);
        try {
            const first = await request();
            if (!first) return;
            session = { id: first.upload_id, answers: [], step: first, started: false };
            hsShowMessage("", false);
            render();
            $("untangleModal").hidden = false;
            $("untangleNext").focus();
        } catch (error) {
            session = null;
            hsShowMessage(`Untangle failed: ${error.message}`, true);
        }
    }

    async function setAnswers(answers) {
        try {
            const next = await step(answers);
            if (!next) return;
            session.answers = answers;
            session.step = next;
            render();
        } catch (error) {
            $("untangleError").textContent = error.message;     // e.g. a value that cannot be read: ask again
        }
    }

    function answer(value) {
        setAnswers([...session.answers, [session.step.question.id, value]]);
    }

    function back() {
        if (session.answers.length) {
            setAnswers(session.answers.slice(0, -1));
        } else {
            session.started = false;
            render();
        }
    }

    function close() {
        if (busy || !session) return;
        const id = session.id;
        session = null;
        $("untangleModal").hidden = true;
        hsFetchJson(`${API}/${id}`, { method: "DELETE" }).catch(error => console.warn(error));
    }

    // ------------------------------------------------------------------ dialog

    const count = n => hsNumber.format(n);

    function render() {
        const s = session.step;
        const total = s.answered + s.remaining;
        $("untangleFile").textContent = s.file;
        $("untangleError").textContent = "";
        $("untangleBack").hidden = !session.started;
        const next = $("untangleNext");
        next.hidden = session.started && Boolean(s.question);
        if (!session.started) {
            $("untangleBody").innerHTML = `
                <div class="xray-headline">
                    <div><b>${count(s.rows)}</b><span>satır (başlık hariç)</span></div>
                    <div><b>${count(s.columns)}</b><span>sütun</span></div>
                    <div class="${total ? "xray-bad" : "xray-good"}"><b>${count(total)}</b><span>soru</span></div>
                </div>
                <p>Kesin olanlar kendiliğinden düzeltilir: fazla boşluk, boş satır, sayı ve tarih olduğu belli olan metin.
                Emin olunmayanlar tek tek size sorulur. Dosyanız değişmez.</p>`;
            next.textContent = total ? "Start" : "Continue";
            return;
        }
        $("untangleBody").innerHTML = s.question ? questionHtml(s) : readyHtml(s);
        $("untangleBody").scrollTop = 0;
        next.textContent = "Open in Workbench";
        const mark = $("untangleBody").querySelector(".affected");
        if (mark) mark.scrollIntoView({ block: "nearest" });
        $("untangleBody").focus({ preventScroll: true });    // not a button: Enter must not answer by accident
    }

    function questionHtml(s) {
        const q = s.question;
        const buttons = Object.entries(q.options).map(([key, label]) =>
            `<button type="button" class="btn untangle-answer" data-answer="${hsEscape(key)}">${hsEscape(label)}</button>`).join("");
        return `
            <p class="untangle-progress">Soru ${s.answered + 1} · kalan ${s.remaining}</p>
            <p class="untangle-question">${hsEscape(q.text)}</p>
            <div class="untangle-answers">${buttons}</div>
            <form id="untangleForm" class="untangle-form" hidden></form>
            ${rowsHtml(q)}`;
    }

    function rowsHtml(q) {
        const width = Math.max(q.headers.length, ...q.rows.map(r => r.cells.length));
        const heads = Array.from({ length: width }, (_, i) =>
            `<th class="${i === q.column ? "asked" : ""}">${hsEscape(q.headers[i] || "")}</th>`).join("");
        const rows = q.rows.map(r => `<tr class="${r.affected ? "affected" : ""}"><td class="num">${r.line}</td>${
            Array.from({ length: width }, (_, i) =>
                `<td class="${i === q.column ? "asked" : ""}">${hsEscape(r.cells[i])}</td>`).join("")}</tr>`).join("");
        return `<div class="modal-table-wrap untangle-rows"><table class="xray-table">
            <thead><tr><th class="num">Satır</th>${heads}</tr></thead><tbody>${rows}</tbody></table></div>
            ${q.more ? `<p class="hint">ve ${count(q.more)} satır daha</p>` : ""}`;
    }

    function readyHtml(s) {
        return `<p class="untangle-question xray-good">✓ ${hsEscape(s.message)}</p>${reportHtml(s.report)}`;
    }

    // An answer that carries a value: one box, or one box per column for a whole row
    function openForm(kind) {
        const q = session.step.question;
        const form = $("untangleForm");
        const input = INPUTS[kind];
        const row = kind === "cells" ? q.rows.find(r => r.affected) : null;
        const boxes = row
            ? q.headers.map((h, i) => `<label>${hsEscape(h)} <input type="text" value="${hsEscape(row.cells[i])}"></label>`).join("")
            : `<label>${input.label} <input type="text" placeholder="${input.placeholder}"></label>`;
        form.innerHTML = `${boxes}<button type="submit" class="btn primary">OK</button>`;
        form.dataset.kind = kind;
        form.hidden = false;
        form.querySelector("input").focus();
    }

    function submitForm(event) {
        event.preventDefault();
        const kind = event.target.dataset.kind;
        const values = [...event.target.querySelectorAll("input")].map(i => i.value);
        if (!values.some(v => v.trim())) {
            $("untangleError").textContent = "Bir değer yazın.";
            return;
        }
        if (kind === "cells") {
            while (!values[values.length - 1].trim()) values.pop();
            answer({ cells: values });
        } else if (kind === "names") {
            answer({ names: Object.fromEntries(session.step.question.values.map(v => [v, values[0].trim()])) });
        } else {
            answer({ replace: values[0] });
        }
    }

    // ------------------------------------------------------------------ clean table -> Workbench sheet

    async function openSheet() {
        let result;
        try {
            result = await step(session.answers, true);
        } catch (error) {
            $("untangleError").textContent = error.message;
            return;
        }
        if (!result) return;
        const { cells, formats, numeric_columns: numeric } = result.sheet;
        const field = c => `col_${c + 1}`;
        const rows = Array.from({ length: Math.max(EMPTY_ROW_COUNT, cells.length) }, (_, r) => {
            const row = {};
            (cells[r] || []).forEach((v, c) => { row[field(c)] = v; });
            return row;
        });
        const numbers = {};
        Object.entries(formats).forEach(([key, code]) => {
            const [r, c] = key.split(",").map(Number);
            numbers[`${r}:${field(c)}`] = code;
        });
        const align = {};
        cells.forEach((_, r) => numeric.forEach(c => { align[`${r}:${field(c)}`] = "right"; }));
        const styles = {};
        cells[0].forEach((_, c) => { styles[`0:${field(c)}`] = { b: true, bd: "b" }; });
        hsAddSheet({
            name: result.file.replace(/\.[^.]+$/, ""), rows, numbers, align, styles,
            columns: cells[0].length, report: { file: result.file, ...result.report, cells: 0 },
        });

        // Read the sheet back from the grid: every cell and format must be what was sent
        const sheet = hsStoreSheet();
        const problem = firstDifference(sheet, cells, numbers);
        if (problem) {
            hsRemoveSheet(hsBench.active);
            $("untangleError").textContent = `Sayfa temiz tabloyla aynı değil (${problem}). Sayfa açılmadı.`;
            return;
        }
        sheet.report.cells = cells.length * cells[0].length;
        fitColumns(cells);
        close();
        hsRenderSheetTabs();
        hsShowMessage(`${result.file}: ${count(cells.length - 1)} clean rows in a new sheet. Make a Model turns it into a workbook.`, false);
    }

    function firstDifference(sheet, cells, numbers) {
        const text = v => String(v ?? "");
        for (let r = 0; r < Math.max(sheet.rows.length, cells.length); r++) {
            const row = sheet.rows[r];
            const sent = cells[r] || [];
            if (!row) return `satır ${r + 1}`;
            for (let c = 0; c < sent.length; c++) {
                if (text(row[`col_${c + 1}`]) !== sent[c]) return `${getExcelColumnName(c + 1)}${r + 1}`;
            }
            const filled = Object.values(row).filter(v => text(v) !== "").length;
            if (filled !== sent.filter(v => v !== "").length) return `satır ${r + 1}`;
        }
        const keys = Object.keys(numbers);
        if (keys.length !== Object.keys(sheet.numbers).length) return "biçimler";
        return keys.find(k => sheet.numbers[k] !== numbers[k]) || null;
    }

    function fitColumns(cells) {
        const sample = cells.slice(0, 200);
        gridApi.setColumnWidths(cells[0].map((_, c) => ({
            key: `col_${c + 1}`,
            newWidth: Math.min(240, Math.max(64, 14 + 7.5 * Math.max(...sample.map(r => r[c].length)))),
        })));
    }

    // ------------------------------------------------------------------ report beside the sheet

    function reportHtml(r) {
        const line = (label, value, strong) => value === "" ? ""
            : `<tr class="${strong ? "strong" : ""}"><td>${label}</td><td class="num">${hsEscape(value)}</td></tr>`;
        const minus = v => (v === "" ? "" : `−${v}`.replace("−-", "+"));
        const rows = `<h4>Satırlar</h4><table>
            ${line("Önce", count(r.rows.before))}
            ${line("Boş satır", r.rows.blank_removed ? `−${count(r.rows.blank_removed)}` : "")}
            ${line("Toplam satırı", r.rows.total_rows_removed ? `−${count(r.rows.total_rows_removed)}` : "")}
            ${line("Sonra", count(r.rows.after), true)}</table>`;
        const totals = r.totals.map(t => `<h4>Toplam: ${hsEscape(t.column)}</h4><table>
            ${line("Önce", t.before)}
            ${line("Cevaplarınızla", t.by_answers)}
            ${line("Toplam satırları", minus(t.total_rows_removed))}
            ${line("Sonra", t.after, true)}</table>
            ${t.not_counted.length ? `<p class="hint">Sayılmayan: ${t.not_counted.map(n => `${n.line}. satır “${hsEscape(n.value)}”`).join(", ")}</p>` : ""}`).join("");
        const checks = r.total_rows.map(t => `<h4>Toplam satırı kontrolü (${t.line}. satır)</h4>${
            t.columns.length ? t.columns.map(c => `<table>
                ${line(`${hsEscape(c.column)}: dosyada`, c.file)}
                ${line("Hesaplanan", c.calculated)}
                ${line("Fark", c.difference, true)}</table>
                <p class="${c.same ? "xray-good" : "untangle-cause"}">${c.same ? "✓ Tutuyor" : hsEscape(c.cause || "Okunamadı")}</p>`).join("")
                : '<p class="hint">Karşılaştırılacak sayı yok.</p>'}`).join("");
        const changes = r.changes.map(c => `<details><summary>${hsEscape(c.label)} <b>${count(c.count)}</b></summary><ul>${
            c.examples.map(e => `<li>${e.line}. satır${e.column ? ` · ${hsEscape(e.column)}` : ""}${
                e.before || e.after ? `: <span>${hsEscape(e.before)}</span>${e.after ? ` → <span>${hsEscape(e.after)}</span>` : ""}` : ""}</li>`).join("")}${
            c.count > c.examples.length ? `<li>… ve ${count(c.count - c.examples.length)} tane daha</li>` : ""}</ul></details>`).join("");
        return `<div class="untangle-summary">${rows}${totals}${checks}
            <h4>Ne değişti</h4>${changes || '<p class="hint">Hiçbir şey.</p>'}</div>`;
    }

    window.hsShowUntangleReport = function (report) {
        const box = $("untangleReport");
        box.hidden = !report;
        box.closest(".rightbar").classList.toggle("has-report", Boolean(report));
        box.innerHTML = report ? `<h3>Untangle report</h3>
            <p class="hint">${hsEscape(report.file)} · sayfanın açıldığı andaki hali</p>
            ${report.cells ? `<p class="xray-good">✓ Sayfa temiz tabloyla birebir aynı (${count(report.cells)} hücre)</p>` : ""}
            ${reportHtml(report)}` : "";
    };

    // ------------------------------------------------------------------ public + events

    window.hsUntangle = {
        pick() {
            $("untangleFileInput").value = "";
            $("untangleFileInput").click();
        },
        open(uploadId) {        // a file already chosen in the import dialog
            session = { id: uploadId, answers: [], step: null };
            return start(() => step([]));
        },
    };

    document.addEventListener("DOMContentLoaded", () => {
        $("untangleFileInput").addEventListener("change", event => {
            const file = event.target.files[0];
            if (!file) return;
            const form = new FormData();
            form.append("file", file);
            start(() => send(API, { method: "POST", body: form }));
        });
        $("untangleBack").addEventListener("click", back);
        $("untangleCancel").addEventListener("click", close);
        $("untangleNext").addEventListener("click", () => {
            if (session.started || !session.step.question) {
                openSheet();
            } else {
                session.started = true;
                render();
            }
        });
        $("untangleBody").addEventListener("click", event => {
            const button = event.target.closest("[data-answer]");
            if (!button) return;
            if (INPUTS[button.dataset.answer]) openForm(button.dataset.answer); else answer(button.dataset.answer);
        });
        $("untangleBody").addEventListener("submit", submitForm);
        $("untangleModal").addEventListener("keydown", event => {
            if (event.key === "Escape") close();
        });
    });
})();
