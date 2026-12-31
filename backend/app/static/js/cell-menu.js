// Right-click menu on the grid (Yuri, 6 Dec): Cut / Copy / Paste, Format ▸,
// Align ▸, Clear contents, Insert / Delete row and column.
//
// - The selection is set by pivot.js before this menu opens (right-click outside the
//   selection selects that cell, like Excel).
// - Paste from a menu needs the browser's clipboard permission, which only exists on
//   HTTPS (e.g. the Cloudflare link). On plain http:// the item is greyed; Ctrl+V works,
//   and Shift + right-click still opens the browser's own menu with Paste.
// - Format items are copied from the "Format ▾" menu, so both stay the same.
// Loaded after pivot.js.

(function () {
    "use strict";

    let menu = null;

    function canReadClipboard() {
        return window.isSecureContext && navigator.clipboard && typeof navigator.clipboard.readText === "function";
    }

    function close() {
        if (menu) {
            menu.remove();
            menu = null;
        }
        document.removeEventListener("mousedown", onOutside, true);
        document.removeEventListener("keydown", onKey, true);
        window.removeEventListener("blur", close);
        const scroller = document.querySelector("#hypersheet-grid .ag-body-viewport");
        if (scroller) scroller.removeEventListener("scroll", close);
    }

    function onOutside(event) {
        if (menu && !menu.contains(event.target)) close();
    }

    function onKey(event) {
        if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            close();
        }
    }

    function item(label, kbd, run, disabled, title) {
        const b = document.createElement("button");
        b.type = "button";
        b.setAttribute("role", "menuitem");
        b.innerHTML = `<span></span>${kbd ? "<kbd></kbd>" : ""}`;
        b.querySelector("span").textContent = label;
        if (kbd) b.querySelector("kbd").textContent = kbd;
        if (disabled) b.disabled = true;
        if (title) b.title = title;
        b.addEventListener("mousedown", e => e.preventDefault());   // keep the grid selection
        b.addEventListener("click", () => {
            close();
            run();
        });
        return b;
    }

    function separator() {
        const d = document.createElement("div");
        d.className = "menu-separator";
        d.setAttribute("role", "separator");
        return d;
    }

    function submenu(label, build) {
        const wrap = document.createElement("div");
        wrap.className = "cell-menu-sub";
        const b = document.createElement("button");
        b.type = "button";
        b.setAttribute("role", "menuitem");
        b.setAttribute("aria-haspopup", "true");
        b.innerHTML = "<span></span><kbd>▸</kbd>";
        b.querySelector("span").textContent = label;
        b.addEventListener("mousedown", e => e.preventDefault());
        const panel = document.createElement("div");
        panel.className = "cell-menu-panel menu-dropdown";
        panel.setAttribute("role", "menu");
        build(panel);
        wrap.append(b, panel);
        // open towards the side that has room
        wrap.addEventListener("mouseenter", () => {
            panel.classList.remove("left");
            const r = panel.getBoundingClientRect();
            if (r.right > window.innerWidth - 4) panel.classList.add("left");
            const r2 = panel.getBoundingClientRect();
            if (r2.bottom > window.innerHeight - 4) {
                panel.style.top = `${Math.min(0, window.innerHeight - 4 - r2.bottom)}px`;
            }
        });
        b.addEventListener("click", () => wrap.classList.toggle("open"));
        return wrap;
    }

    function paste() {
        if (!canReadClipboard()) return;
        navigator.clipboard.readText().then(text => {
            if (text) hsPasteClipboard(text, "");
        }).catch(() => {
            if (typeof hsShowMessage === "function") {
                hsShowMessage("The browser did not allow reading the clipboard. Use Ctrl+V.", true);
            }
        });
    }

    // a submenu = the items of a toolbar menu (same actions, same names)
    function copyFrom(prefix) {
        return panel => {
            const first = document.querySelector(`.menu-dropdown [data-action^="${prefix}"]`);
            const source = first ? first.closest(".menu-dropdown") : null;
            if (!source) return;
            source.querySelectorAll(`[data-action^="${prefix}"], .menu-separator`).forEach(src => {
                if (src.classList.contains("menu-separator")) {
                    if (panel.lastChild && !panel.lastChild.classList.contains("menu-separator")) panel.append(separator());
                    return;
                }
                const action = src.dataset.action;
                const b = item("", "", () => hsRunAction(action));
                b.innerHTML = src.innerHTML;
                panel.append(b);
            });
        };
    }

    function build(where) {
        const m = document.createElement("div");
        m.className = "cell-menu menu-dropdown";
        m.setAttribute("role", "menu");
        const httpsHint = "Paste from this menu works on https:// links. Here: Ctrl+V, or Shift + right-click for the browser's menu.";

        m.append(
            item("Cut", "Ctrl+X", () => copySelectedCells(true)),
            item("Copy", "Ctrl+C", () => copySelectedCells(false)),
            item("Paste", "Ctrl+V", paste, !canReadClipboard(), canReadClipboard() ? "" : httpsHint),
            separator(),
            item("Bold", "Ctrl+B", () => hsRunAction("style-bold")),
            item("Italic", "Ctrl+I", () => hsRunAction("style-italic")),
            submenu("Format", copyFrom("numfmt-")),
            submenu("Text color", copyFrom("color-")),
            submenu("Fill", copyFrom("fill-")),
            submenu("Borders", copyFrom("border-")),
            submenu("Highlight cells", copyFrom("cond-")),
            submenu("Align", panel => {
                [["left", "Left"], ["center", "Center"], ["right", "Right"]].forEach(([a, name]) => {
                    panel.append(item(name, "", () => hsApplyAlignment(a)));
                });
            }),
            separator(),
            item("Clear contents", "Delete", () => clearSelectedCells()),
            item("Clear formats", "", () => hsRunAction("style-clear")),
            separator(),
        );
        if (window.hsHasGroups && window.hsHasGroups()) {
            m.append(
                item("Open all groups", "", () => window.hsExpandAllGroups(true)),
                item("Close all groups", "", () => window.hsExpandAllGroups(false)),
                separator(),
            );
        }
        const field = window.hsPivotMode || window.hsView !== "workbench" || where === "row" ? null
            : (gridApi.getFocusedCell() || { column: null }).column;
        if (field) {     // sheet-view.js
            const id = field.getColId(), grouped = hsSheetView.group === id;
            m.append(
                item("Filter…", "", () => hsOpenFilter(id)),
                item(grouped ? "Clear grouping" : "Group by this column", "", () => hsGroupBy(grouped ? null : id)),
                separator(),
            );
        }
        if (where !== "column") {
            m.append(
                item("Insert row", "Ctrl +", () => hsRunAction("insert-row")),
                item("Delete row", "Ctrl −", () => hsRunAction("delete-row")),
            );
        }
        if (where !== "row") {
            m.append(
                item("Insert column", "", () => hsRunAction("insert-column")),
                item("Delete column", "", () => hsRunAction("delete-column")),
            );
        }
        return m;
    }

    // where: "cell" | "row" (row number) | "column" (column header)
    window.hsShowCellMenu = function (x, y, where) {
        close();
        menu = build(where || "cell");
        document.body.appendChild(menu);
        const r = menu.getBoundingClientRect();
        menu.style.left = `${Math.max(4, Math.min(x, window.innerWidth - r.width - 4))}px`;
        menu.style.top = `${Math.max(4, Math.min(y, window.innerHeight - r.height - 4))}px`;
        document.addEventListener("mousedown", onOutside, true);
        document.addEventListener("keydown", onKey, true);
        window.addEventListener("blur", close);
        const scroller = document.querySelector("#hypersheet-grid .ag-body-viewport");
        if (scroller) scroller.addEventListener("scroll", close);
    };

    window.hsCloseCellMenu = close;
})();
