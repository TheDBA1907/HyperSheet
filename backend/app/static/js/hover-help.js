// Every clickable thing explains itself while the mouse is on it, until it is clicked (Yuri, 30 Dec).
// The text is the element's own title, or the first line below that fits. The browser's own title
// box goes away after a few seconds; this one stays.

(function () {
    "use strict";

    const FORMAT_WHERE = "The value does not change";
    // [selector, text] — the first match wins, so special ones come first
    const HELP = [
        ['[data-action="file-new"]', "Open an empty Workbench sheet"],
        ['[data-action="template-budget"]', "Start with a ready budget table for 12 months"],
        ['[data-action="template-cashflow"]', "Start with a ready cash flow table for 13 weeks"],
        ['[data-action="template-sales"]', "Start with a ready sales plan for 12 months"],
        ['[data-action="template-staff"]', "Start with a ready staff cost table for 12 months"],
        ['[data-action="file-open"]', "Open a file from your computer"],
        ['[data-action="file-save"]', "Save to the file on your computer"],
        ['[data-action="file-saveas"]', "Save under another name"],
        ['[data-action="file-export"]', "Download this table as an Excel file"],
        ['[data-action="delete-row"]', "Delete the selected row"],
        ['[data-action="delete-column"]', "Delete the selected column"],
        ['[data-action="insert-row"]', "Add an empty row at the selected cell"],
        ['[data-action="insert-column"]', "Add an empty column at the selected cell"],
        ['[data-action="source-file"]', "Choose an Excel or CSV file; it opens as a workbook"],
        ['[data-action="source-market"]', "Go to exchange rates, gold, stock markets and interest rates"],
        ['[data-action="export-xlsx"]', "Download as an Excel file"],
        ['[data-action="export-csv"]', "Download as CSV: columns separated with ; and decimals with a comma"],
        ['[data-action="export-txt"]', "Download as text, columns separated with tabs"],
        ['[data-action="color-none"]', "Give the text its normal color back"],
        ['[data-action^="color-"]', "Color the text of the selected cells"],
        ['[data-action="fill-none"]', "Remove the background color of the selected cells"],
        ['[data-action^="fill-"]', "Color the background of the selected cells"],
        ['[data-action="border-none"]', "Remove the borders of the selected cells"],
        ['[data-action^="border-"]', "Draw this border on the selected cells"],
        ['[data-action="numfmt-general"]', `Show the number as it is. ${FORMAT_WHERE}`],
        ['[data-action="numfmt-k"]', `Show in thousands. ${FORMAT_WHERE}`],
        ['[data-action="numfmt-m"]', `Show in millions. ${FORMAT_WHERE}`],
        ['[data-action^="numfmt-"]', `Show the selected numbers like this. ${FORMAT_WHERE}`],
        ['[data-action="cond-list"]', "See the color rules of the selected cells and delete them one by one"],
        ['[data-action="cond-clear"]', "Remove the color rules of the selected cells"],
        ['[data-action="cond-neg"]', "Show negative numbers in red"],
        ['[data-action^="cond-"]', "Color the cells whose number fits this rule"],
        ['.commandbar .menu > .menu-item:nth-child(1) > .menu-button', "New, open, save and export"],
        ['.commandbar .menu > .menu-item:nth-child(2) > .menu-button', "Delete rows and columns"],
        ['.commandbar .menu > .menu-item:nth-child(3) > .menu-button', "Add rows and columns"],
        ['.commandbar .menu > .menu-item:nth-child(4) > .menu-button', "Bring in data from a file or an online source"],
        ['a[href="/market-network"]', "Go to exchange rates, gold, stock markets and interest rates"],
        ['#hyperFileSelect', "Choose which open workbook to show"],
        ['#cellAddress', "The address of the selected cell"],
        ['#formulaInput', "What the selected cell holds. Click to change it; = starts a formula"],
        ['#addFormulaButton', "Add a calculated measure, for example Profit = Revenue - Cost"],
        ['#addCompareButton', "Compare a measure with last year or last month, or add it up from the start of the year"],
        ['#compareMeasure', "Choose which measure to compare"],
        ['#compareClose', "Close without adding"],
        ['#addUsdButton', "Show a measure in dollars, each month at its own TCMB rate"],
        ['#usdMeasure', "Choose which measure to show in dollars"],
        ['#usdAdd', "Add the dollar column and the rate next to it"],
        ['#usdClose', "Close without adding"],
        ['#formulaName', "The name of the calculated measure"],
        ['#formulaExpr', "The calculation, written with the names of the measures"],
        ['#formulaSave', "Save this formula"],
        ['[data-edit]', "Change this formula"],
        ['[data-delete]', "Delete this formula"],
        ['.measure-item', "Show or hide this measure in the table"],
        ['.zone-chip', "Drag to Rows, Columns or Filters"],
        ['#importSheet', "Choose which sheet of the file to import"],
        ['#importName', "The name of the new workbook"],
        ['#importTarget', "Make a new workbook, or put this data into one that is open. Its formulas and layout stay"],
        ['#importMode', "Keep: a cell that is in the new data takes the new number, the rest stay. Replace: the old numbers go first"],
        ['.import-place select', "The new data has no such column: choose the item its numbers belong to"],
        ['#importUpdate', "Put this data into the workbook that has this name; its formulas and layout stay"],
        ['#importConfirm', "Make the workbook with these columns"],
        ['.col-use-box', "Import this column or leave it out"],
        ['.role-option input[value="dimension"], .role-option:has(input[value="dimension"])', "Dimension: names to group by, such as city or month"],
        ['.role-option input[value="measure"], .role-option:has(input[value="measure"])', "Measure: numbers to calculate with, such as sales"],
        ['.col-type-box', "What the column holds. Text keeps codes like 00123 as they are; Date reads 03.04.2026 as 3 April"],
        ['.col-total-box', "What a total of these numbers shows: their sum, their average, or nothing"],
        ['#importOverwrite, .xray-overwrite', "Replace the workbook that has this name"],
        ['#dimName', "The name of the new dimension"],
        ['#dimMembers', "Write its items, one on each line"],
        ['[name="dimExisting"][value="first"], label:has([name="dimExisting"][value="first"])', "Keep the numbers under the first item; the others start empty"],
        ['[name="dimExisting"][value="copy"], label:has([name="dimExisting"][value="copy"])', "Every item starts with the same numbers"],
        ['#dimSave', "Add this dimension to the workbook"],
        ['#condOp', "Choose how to compare"],
        ['#condV1, #condV2', "The number to compare with"],
        ['#condStyle', "How the cells that fit will look"],
        ['#condSave', "Use this rule on the selected cells"],
        ['#calPrev', "Go to the previous year"],
        ['#calNext', "Go to the next year"],
        ['.cal-all', "Pick all of them for this year"],
        ['[data-cal-to="filters"]', "Show only the picked periods"],
        ['[data-cal-to="rows"]', "Put the picked periods on the rows"],
        ['[data-cal-to="columns"]', "Put the picked periods on the columns"],
        ['#sqlServer', "The name or address of the server"],
        ['#sqlPort', "The port of the server, usually 1433"],
        ['#sqlDatabase', "The name of the database"],
        ['#sqlUser', "The user name for the database"],
        ['#sqlPassword', "The password is not saved"],
        ['#sqlQuery', "The query that reads the data (SELECT only)"],
        ['#sqlRun', "Run the query and show the columns"],
        ['.xray-group > summary', "Show or hide the cells of this group"],
        ['.xray-coldim', "A name for what the columns are, for example Region"],
        ['.xray-import-btn', "Make a workbook with this structure"],
        ['#untangleBack', "Go back to the previous question"],
        ['#untangleNext', "Go on to the next step"],
        ['.untangle-answer', "Choose this answer"],
        ['.untangle-form button', "Use what is written here"],
        ['.untangle-form input', "Write the right value here"],
        ['#hsDialogInput', "Write here"],
        ['#hsDialogOk', "Accept and go on"],
        ['#xrayClose, #calClose', "Close this window"],
        ['#formulaCancel, #importCancel, #dimCancel, #condCancel, #sqlCancel, #untangleCancel, #hsDialogCancel, #cellRowsClose', "Close without changing anything"],
    ];

    let shown = null;      // { el, title }: the title is set aside, so the browser does not draw its own box
    let bubble = null;
    let timer = null;
    let pressed = "";      // where the mouse was clicked: what appears under it then waits for a move

    function helpFor(target) {   // -> { el, text } or null
        for (let el = target; el && el.nodeType === 1; el = el.parentElement) {
            if (el === (shown && shown.el)) return { el, text: shown.text };
            if (el.title) return { el, text: el.title };
            const line = HELP.find(([selector]) => el.matches(selector));
            if (line) return { el, text: line[1] };
            if (el.tagName === "LABEL" && el.control && el.control !== target) {   // the words next to a box
                const line = HELP.find(([selector]) => el.control.matches(selector));
                if (el.control.title || line) return { el, text: el.control.title || line[1] };
            }
            if (el.matches("button, a")) return null;
        }
        return null;
    }
    window.hsHelpFor = target => { const help = helpFor(target); return help ? help.text : ""; };

    function hide() {
        clearTimeout(timer);
        if (bubble) bubble.hidden = true;
        if (shown && shown.title && !shown.el.title) shown.el.title = shown.title;   // unless the page set a new one
        shown = null;
    }

    function show() {
        const box = shown.el.getBoundingClientRect();
        if (!shown.el.isConnected || !box.width) return;
        if (!bubble) {
            bubble = document.createElement("div");
            bubble.className = "hover-help";
            bubble.setAttribute("role", "tooltip");
            // looks are set here: the Market Data page has its own style sheet
            Object.assign(bubble.style, {
                position: "fixed", zIndex: 4000, maxWidth: "300px", padding: "5px 9px", borderRadius: "5px",
                background: "#26313d", color: "#ffffff", font: "12px/1.4 system-ui, sans-serif", whiteSpace: "pre-line",
                boxShadow: "0 2px 8px rgba(0, 0, 0, 0.3)", pointerEvents: "none",
            });
            document.body.append(bubble);
        }
        bubble.textContent = shown.text;
        bubble.hidden = false;
        bubble.style.left = bubble.style.top = "0px";
        const size = bubble.getBoundingClientRect();
        const below = box.bottom + 6 + size.height <= window.innerHeight;
        bubble.style.left = `${Math.max(4, Math.min(box.left, window.innerWidth - size.width - 4))}px`;
        bubble.style.top = `${below ? box.bottom + 6 : Math.max(4, box.top - size.height - 6)}px`;
    }

    document.addEventListener("pointerover", event => {
        if (event.pointerType === "touch" || event.buttons) return;
        const help = helpFor(event.target);
        if (help && shown && help.el === shown.el) return;
        hide();
        if (!help || pressed === `${event.clientX},${event.clientY}`) return;
        shown = { el: help.el, text: help.text, title: help.el.title };
        if (shown.title) help.el.title = "";
        timer = setTimeout(show, 400);
    }, true);
    document.documentElement.addEventListener("pointerleave", hide);
    ["pointerdown", "keydown", "wheel"].forEach(name => window.addEventListener(name, event => {
        if (name === "pointerdown") pressed = `${event.clientX},${event.clientY}`;
        clearTimeout(timer);
        if (bubble) bubble.hidden = true;   // `shown` stays: it comes back only after the mouse has left
    }, { capture: true, passive: true }));
})();
