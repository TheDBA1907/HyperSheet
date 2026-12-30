// Three looks to choose from (themes.css). Only the choice is kept, in this browser; no user data.
// Loaded in <head>, so the page opens in the chosen colour without a flash.

(function () {
    const KEY = "hsTheme";
    const THEMES = [
        { id: "bordo", name: "Burgundy", dot: "#83394c" },
        { id: "sakin", name: "Teal", dot: "#1c6b68" },
        { id: "mor", name: "Purple", dot: "#4f46e5" },
    ];

    function saved() {
        try {
            const id = window.localStorage.getItem(KEY);
            return THEMES.some(t => t.id === id) ? id : THEMES[0].id;
        } catch (error) {
            return THEMES[0].id;
        }
    }

    function apply(id) {
        document.documentElement.dataset.theme = id;
        document.querySelectorAll(".theme-dot").forEach(dot => {
            const on = dot.dataset.themeId === id;
            dot.setAttribute("aria-checked", String(on));
            dot.tabIndex = on ? 0 : -1;
        });
    }

    function choose(id) {
        apply(id);
        try { window.localStorage.setItem(KEY, id); } catch (error) { /* not kept, still works */ }
    }

    function build() {
        const actions = document.querySelector(".topbar .actions");
        if (!actions) return;
        const picker = document.createElement("div");
        picker.className = "theme-picker";
        picker.setAttribute("role", "radiogroup");
        picker.setAttribute("aria-label", "Color theme");
        THEMES.forEach((theme, i) => {
            const dot = document.createElement("button");
            dot.type = "button";
            dot.className = "theme-dot";
            dot.dataset.themeId = theme.id;
            dot.style.setProperty("--dot", theme.dot);
            dot.setAttribute("role", "radio");
            dot.setAttribute("aria-label", theme.name);
            dot.title = theme.name;
            dot.addEventListener("click", () => choose(theme.id));
            dot.addEventListener("keydown", event => {
                const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
                if (!step) return;
                event.preventDefault();
                event.stopPropagation();
                const next = THEMES[(i + step + THEMES.length) % THEMES.length];
                choose(next.id);
                picker.querySelector(`[data-theme-id="${next.id}"]`).focus();
            });
            picker.append(dot);
        });
        actions.append(picker);
        apply(document.documentElement.dataset.theme);
    }

    apply(saved());
    document.addEventListener("DOMContentLoaded", build);
})();
