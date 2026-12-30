// The one waiting sign of the app (css/busy.css): a card with 3x3 cells. It appears only when a wait
// passes half a second. Share known (a big paste): the cells fill one by one with a percentage and
// everything stops at 100%. Not known: they light up in turn, without a number.
//
// The Python engine works on the page's own thread, so no script can run meanwhile. The half second
// and the lights are therefore CSS animations of opacity, started before the work.
//
// Long work on the Workbench sheet (a big paste, its Ctrl+Z) is done in short slices, so the page
// keeps answering the browser (no "Page Unresponsive" box) and the cells can fill.
// Work is a generator: each `yield` gives the share done so far (0..1).

const HS_BUSY_CELLS = 3000;     // fewer cells than this: done at once, as before
const HS_BUSY_SLICE = 30;       // ms of work between two breaths
const HS_BUSY_SHOW_AFTER = 500; // ms, the same as in busy.css
const HS_BUSY_FULL = 350;       // ms: 100% stays readable, then the card closes
let hsBusyRunning = false;
const hsWaits = [];             // the waits now going on; the card shows the first (outermost) one

// hsWait("Opening…", () => promise): the sign while the work goes on; gives back its result.
// block: false = the user can go on using the page meanwhile.
async function hsWait(label, work, { block = true } = {}) {
    const wait = { label, block, share: null };
    hsWaits.push(wait);
    hsBusyDraw();
    try {
        await hsNextPaint();
        return await work();
    } finally {
        hsWaits.splice(hsWaits.indexOf(wait), 1);
        hsBusyDraw();
    }
}

// The card must be on the page before the work blocks it (a hidden tab does not paint: go on)
function hsNextPaint() {
    return new Promise(resolve => {
        setTimeout(resolve, 100);
        requestAnimationFrame(() => requestAnimationFrame(resolve));
    });
}

// Returns when the work is done; for big work, a promise of that.
function hsRunSteps(steps, size, label) {
    if (size < HS_BUSY_CELLS) {
        while (!steps.next().done);
        return undefined;
    }
    return hsRunInSlices(steps, label);
}

async function hsRunInSlices(steps, label) {
    const started = performance.now();
    const wait = { label, block: true, share: 0 };
    hsWaits.push(wait);
    hsBusyRunning = true;       // keys and clicks wait: the table is half written
    try {
        for (;;) {
            const end = performance.now() + HS_BUSY_SLICE;
            let step;
            do step = steps.next(); while (!step.done && performance.now() < end);
            wait.share = step.done ? 1 : step.value;
            hsBusyDraw();
            if (step.done) break;
            await new Promise(resolve => setTimeout(resolve, 0));
        }
        if (performance.now() - started > HS_BUSY_SHOW_AFTER) await new Promise(resolve => setTimeout(resolve, HS_BUSY_FULL));
    } finally {
        hsBusyRunning = false;
        hsWaits.splice(hsWaits.indexOf(wait), 1);
        hsBusyDraw();
    }
}

function hsBusyDraw() {
    let box = document.querySelector("#hsBusy");
    if (!box) {
        box = document.createElement("div");
        box.id = "hsBusy";
        box.hidden = true;
        box.innerHTML = `<div class="hs-busy-box" role="status"><div class="hs-busy-cells" aria-hidden="true">${
            [...Array(9).keys()].map(i => `<i style="--at: ${i % 3 + Math.floor(i / 3)}"></i>`).join("")
        }</div><div class="hs-busy-percent"></div><div class="hs-busy-label"></div></div>`;
        document.body.appendChild(box);
    }
    const wait = hsWaits[0];
    if (wait) {
        const known = wait.share !== null;
        box.className = `hs-busy${known ? " hs-busy-known" : ""}${wait.block ? "" : " hs-busy-open"}`;
        box.querySelector(".hs-busy-label").textContent = wait.label;
        box.querySelector(".hs-busy-percent").textContent = known ? `${Math.floor(wait.share * 100)}%` : "";
        box.querySelectorAll("i").forEach((cell, i) => {
            cell.style.opacity = known ? 0.16 + 0.84 * Math.min(1, Math.max(0, wait.share * 9 - i)) : "";
        });
    }
    box.hidden = !wait;
}

["keydown", "paste", "cut", "copy", "mousedown", "click", "dblclick", "contextmenu"].forEach(type =>
    window.addEventListener(type, event => {
        if (!hsBusyRunning) return;
        event.preventDefault();
        event.stopImmediatePropagation();
    }, true));
