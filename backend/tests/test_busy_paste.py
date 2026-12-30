"""Büyük yapıştırma: tablo bir kez yenilenir, iş dilimlere bölünür, çubuk dolar (busy.js, cell-undo.js).

Gerçek dosyalar küçük bir tablo taklidiyle Node'da çalışır; Node yoksa atlanır. Süre ve ekran
yalnız tarayıcı denemesinde görülür.
"""
from test_tab_and_formula_save import JS, function, run

PAGE = """
let refreshes = 0, bars = [], hidden = true, breaths = 0; const steps = [], listeners = {};
const lights = Array.from({ length: 9 }, () => ({ style: {} })), label = {};
const parts = { ".hs-busy-label": label, ".hs-busy-percent": { set textContent(t) { bars.push(parseInt(t)); } } };
const card = { set hidden(v) { hidden = v; }, get hidden() { return hidden; }, querySelector: s => parts[s], querySelectorAll: () => lights };
const document = { querySelector: () => card };
const requestAnimationFrame = f => setTimeout(f, 0);
const window = { hsSheetRecalc: () => { refreshes += 1; }, addEventListener: (type, f) => { listeners[type] = f; } };
let rows = [{}], selectionStartCell = null, selectionEndCell = null; const hsUpdateFormulaBar = () => {};
const createEmptyRows = n => Array.from({ length: n }, () => ({}));
const gridApi = { getDisplayedRowAtIndex: r => rows[r] && { data: rows[r] }, getDisplayedRowCount: () => rows.length,
    applyTransaction: ({ add }) => { rows.push(...add); }, setFocusedCell() {}, refreshCells() {} };
const hsUndoTable = () => "S", hsUndoAdd = (table, cells) => { steps.push(cells); }, hsFitSteps = function* () {};
const cellsOf = n => Array.from({ length: n * 10 }, (_, i) => ({ rowIndex: Math.floor(i / 10), field: "col_" + (i % 10 + 1), value: "v" + i }));
const paste = n => hsRunSteps(hsPasteSteps(cellsOf(n), { fields: ["col_1", "col_10"], firstRow: 0, lastRow: n - 1 }), n * 10, "Pasting");
""" + (JS / "busy.js").read_text(encoding="utf-8") + function("cell-undo.js", "hsWriteSheet") + function("hypersheet.js", "hsPasteSteps")


def test_a_small_paste_is_done_at_once_with_one_refresh():
    assert run(PAGE + """
const waits = paste(181) === undefined;
console.log(JSON.stringify([waits, rows.length, rows[180].col_10, refreshes, steps.length, steps[0].length, bars.length]));
""") == [True, 181, "v1809", 1, 1, 1810, 0]


def test_a_big_paste_lets_the_page_breathe_blocks_keys_and_fills_the_bar():
    assert run(PAGE + """
let clock = 0; performance.now = () => clock += 20;   // every step seems slow
const timer = setInterval(() => { breaths += 1; }, 0);
const stopped = []; const key = { preventDefault() {}, stopImmediatePropagation() { stopped.push(1); } };
const work = paste(5000); listeners.keydown(key);
work.then(() => { clearInterval(timer); listeners.keydown(key);
    console.log(JSON.stringify([rows.length, rows[4999].col_10, refreshes, steps.length, steps[0].length, stopped.length,
        breaths > 5, bars.length > 5, bars.every((b, i) => !i || b >= bars[i - 1]), hidden, bars.at(-1), lights.every(l => l.style.opacity === 1)])); });
""") == [5000, "v49999", 1, 1, 50000, 1, True, True, True, True, 100, True]


def test_an_error_takes_the_bar_away_and_what_was_written_can_be_undone():
    assert run(PAGE + """
window.hsSheetRecalc = () => { throw Error("x"); };
paste(400).then(() => console.log("0"), () => console.log(JSON.stringify([hsBusyRunning, hidden, steps.length])));
""") == [False, True, 1]


def test_many_reported_changes_share_one_refresh():
    source = (JS / "sheet-formula.js").read_text(encoding="utf-8")
    assert run("""
let refreshes = 0; const on = {}; const window = {};
const gridApi = { refreshCells: () => { refreshes += 1; }, addEventListener: (type, f) => { on[type] = f; } };
""" + source + """
for (let i = 0; i < 2000; i++) on.cellValueChanged();
setTimeout(() => { const first = refreshes; on.cellValueChanged(); setTimeout(() => console.log(JSON.stringify([first, refreshes])), 5); }, 5);
""") == [1, 2]


def test_an_unknown_wait_shows_the_card_without_a_number_and_the_outer_text():
    assert run(PAGE + """
const seen = [];
const inner = () => hsWait("Opening…", async () => { seen.push([label.textContent, hidden, card.className]); return 7; });
hsWait("Importing…", inner).then(async result => {
    const between = hidden;
    await hsWait("Saving…", async () => { throw Error("x"); }).catch(() => 0);
    await hsWait("Loading…", async () => { seen.push(card.className); }, { block: false });
    console.log(JSON.stringify([result, seen, between, hidden, bars.every(Number.isNaN), lights[0].style.opacity]));
});""") == [7, [["Importing…", False, "hs-busy"], "hs-busy hs-busy-open"], True, True, True, ""]


def test_the_cells_fill_one_by_one():
    assert run(PAGE + """
hsWaits.push({ label: "Pasting…", block: true, share: 0.5 }); hsBusyDraw();
console.log(JSON.stringify([bars, lights.map(l => Math.round(l.style.opacity * 100) / 100)]));
""") == [[50], [1, 1, 1, 1, 0.58, 0.16, 0.16, 0.16, 0.16]]
