// Long work on the Workbench sheet (a big paste, its Ctrl+Z): done in short slices, so the page
// keeps answering the browser (no "Page Unresponsive" box) and a filling bar can move.
// Work is a generator: each `yield` gives the share done so far (0..1).

const HS_BUSY_CELLS = 3000;     // fewer cells than this: done at once, as before
const HS_BUSY_SLICE = 30;       // ms of work between two breaths
const HS_BUSY_SHOW_AFTER = 200; // ms: quicker work shows no bar, it would only flash
let hsBusyRunning = false;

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
    hsBusyRunning = true;       // keys and clicks wait: the table is half written
    try {
        for (;;) {
            const end = performance.now() + HS_BUSY_SLICE;
            let step;
            do step = steps.next(); while (!step.done && performance.now() < end);
            if (step.done) return;
            if (performance.now() - started > HS_BUSY_SHOW_AFTER) hsBusyBar(label, step.value);
            await new Promise(resolve => setTimeout(resolve, 0));
        }
    } finally {
        hsBusyRunning = false;
        hsBusyBar(null);
    }
}

function hsBusyBar(label, share) {
    const box = document.querySelector("#hsBusy");
    box.hidden = label === null;
    if (label === null) return;
    const percent = Math.round(Math.min(1, share) * 100);
    box.querySelector(".hs-busy-label").textContent = `${label} ${percent}%`;
    box.querySelector("[role=progressbar]").setAttribute("aria-valuenow", percent);
    box.querySelector(".hs-busy-fill").style.width = `${percent}%`;
}

["keydown", "paste", "cut", "copy", "mousedown", "click", "dblclick", "contextmenu"].forEach(type =>
    window.addEventListener(type, event => {
        if (!hsBusyRunning) return;
        event.preventDefault();
        event.stopImmediatePropagation();
    }, true));
