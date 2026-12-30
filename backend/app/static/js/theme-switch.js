// The look (themes.css). It has no buttons any more (Yuri, 30 Dec); a look chosen earlier in this browser stays.
// Loaded in <head>, so the page opens in its colour without a flash.

(function () {
    const THEMES = ["bordo", "sakin", "mor"];
    let theme = THEMES[0];
    try {
        const saved = window.localStorage.getItem("hsTheme");
        if (THEMES.includes(saved)) theme = saved;
    } catch (error) { /* no storage: the first look */ }
    document.documentElement.dataset.theme = theme;
})();
