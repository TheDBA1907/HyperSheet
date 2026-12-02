// Market Data page: pick instruments from the group menus, see end-of-day values.
// UI languages: English, Deutsch, Español, Türkçe (choice and selection are kept in this browser).

(function () {
    const STRINGS = {
        en: {
            tabSpreadsheet: "Spreadsheet", tabMarket: "Market Data",
            search: "Search instrument…", refresh: "⟳ Refresh", refreshTitle: "Fetch again from the sources",
            loading: "Loading…", refreshing: "Refreshing…", updated: "Updated", loadError: "Could not load market data",
            colInstrument: "Instrument", colLast: "Last", col1D: "1D", col1M: "1M", colYTD: "YTD", colDate: "Date",
            notAvailable: "Not available", noSource: "needs a data provider",
            all: "All", none: "None", defaults: "Default",
            emptySelection: "Nothing selected. Pick instruments from the menus above.",
            noMatch: "No selected instrument matches the search.",
            footerIntro: "End-of-day data for information only, not live prices. 1D = since the previous observation, 1M = since 30 days earlier, YTD = since the end of last year. Monthly series show the month.",
            source: "Source", bpTitle: "Change in basis points (1 bp = 0.01 percentage point)", pctTitle: "Change in %",
            noProviderNote: "Greyed-out items have no free source yet (usually licensed data).",
        },
        de: {
            tabSpreadsheet: "Tabelle", tabMarket: "Marktdaten",
            search: "Instrument suchen…", refresh: "⟳ Aktualisieren", refreshTitle: "Erneut von den Quellen abrufen",
            loading: "Wird geladen…", refreshing: "Wird aktualisiert…", updated: "Aktualisiert", loadError: "Marktdaten konnten nicht geladen werden",
            colInstrument: "Instrument", colLast: "Letzter", col1D: "1T", col1M: "1M", colYTD: "Lfd. J.", colDate: "Datum",
            notAvailable: "Nicht verfügbar", noSource: "benötigt einen Datenanbieter",
            all: "Alle", none: "Keine", defaults: "Standard",
            emptySelection: "Nichts ausgewählt. Wählen Sie Instrumente in den Menüs oben.",
            noMatch: "Kein ausgewähltes Instrument passt zur Suche.",
            footerIntro: "Tagesschlussdaten nur zur Information, keine Echtzeitkurse. 1T = seit der vorherigen Beobachtung, 1M = seit 30 Tagen, Lfd. J. = seit Ende des Vorjahres. Monatliche Reihen zeigen den Monat.",
            source: "Quelle", bpTitle: "Veränderung in Basispunkten (1 Bp = 0,01 Prozentpunkte)", pctTitle: "Veränderung in %",
            noProviderNote: "Ausgegraute Einträge haben noch keine kostenlose Quelle (meist lizenzierte Daten).",
        },
        es: {
            tabSpreadsheet: "Hoja de cálculo", tabMarket: "Datos de mercado",
            search: "Buscar instrumento…", refresh: "⟳ Actualizar", refreshTitle: "Volver a consultar las fuentes",
            loading: "Cargando…", refreshing: "Actualizando…", updated: "Actualizado", loadError: "No se pudieron cargar los datos de mercado",
            colInstrument: "Instrumento", colLast: "Último", col1D: "1D", col1M: "1M", colYTD: "En el año", colDate: "Fecha",
            notAvailable: "No disponible", noSource: "necesita un proveedor de datos",
            all: "Todos", none: "Ninguno", defaults: "Predeterminado",
            emptySelection: "No hay nada seleccionado. Elija instrumentos en los menús de arriba.",
            noMatch: "Ningún instrumento seleccionado coincide con la búsqueda.",
            footerIntro: "Datos de cierre solo informativos, no son precios en tiempo real. 1D = desde la observación anterior, 1M = desde hace 30 días, En el año = desde el cierre del año pasado. Las series mensuales muestran el mes.",
            source: "Fuente", bpTitle: "Variación en puntos básicos (1 pb = 0,01 punto porcentual)", pctTitle: "Variación en %",
            noProviderNote: "Los elementos en gris aún no tienen una fuente gratuita (suelen ser datos con licencia).",
        },
        tr: {
            tabSpreadsheet: "Tablo", tabMarket: "Piyasa Verileri",
            search: "Araç ara…", refresh: "⟳ Yenile", refreshTitle: "Kaynaklardan yeniden çek",
            loading: "Yükleniyor…", refreshing: "Yenileniyor…", updated: "Güncellendi", loadError: "Piyasa verileri yüklenemedi",
            colInstrument: "Araç", colLast: "Son", col1D: "1G", col1M: "1A", colYTD: "Yılbaşı", colDate: "Tarih",
            notAvailable: "Veri yok", noSource: "veri sağlayıcı gerekiyor",
            all: "Tümü", none: "Hiçbiri", defaults: "Varsayılan",
            emptySelection: "Hiçbir şey seçili değil. Yukarıdaki menülerden araç seçin.",
            noMatch: "Aramaya uyan seçili araç yok.",
            footerIntro: "Gün sonu verileri yalnızca bilgi amaçlıdır, anlık fiyat değildir. 1G = önceki gözleme göre, 1A = 30 gün öncesine göre, Yılbaşı = geçen yıl sonuna göre. Aylık serilerde ay gösterilir.",
            source: "Kaynak", bpTitle: "Baz puan olarak değişim (1 bp = 0,01 puan)", pctTitle: "% değişim",
            noProviderNote: "Soluk görünen araçların henüz ücretsiz kaynağı yok (genelde lisanslı veri).",
        },
    };
    const LOCALES = { en: "en-US", de: "de-DE", es: "es-ES", tr: "tr-TR" };
    const LANG_KEY = "hs.lang";
    const SELECTION_KEY = "hs.market.selection";

    const menusEl = document.getElementById("marketMenus");
    const groupsEl = document.getElementById("marketGroups");
    const sourcesEl = document.getElementById("marketSources");
    const statusEl = document.getElementById("marketStatus");
    const refreshBtn = document.getElementById("marketRefresh");
    const searchEl = document.getElementById("marketSearch");
    const langEl = document.getElementById("marketLang");

    const state = {
        lang: "en",
        catalog: null,
        selected: new Set(),
        quotes: {},
        fetchedAt: null,
        loading: false,
        openMenu: null,
    };

    // ------------------------------------------------------------ storage (may be unavailable)

    function load(key) {
        try { return window.localStorage.getItem(key); } catch (e) { return null; }
    }

    function save(key, value) {
        try { window.localStorage.setItem(key, value); } catch (e) { /* not kept, still works */ }
    }

    function pickLang() {
        const stored = load(LANG_KEY);
        if (stored && STRINGS[stored]) return stored;
        const nav = (navigator.language || "en").slice(0, 2).toLowerCase();
        return STRINGS[nav] ? nav : "en";
    }

    function t(key) {
        return STRINGS[state.lang][key] || STRINGS.en[key] || key;
    }

    function nameOf(obj) {
        return obj[state.lang] || obj.en;
    }

    // ------------------------------------------------------------ formatting

    function locale() {
        return LOCALES[state.lang];
    }

    function formatValue(value, kind) {
        if (value === null || value === undefined) return "—";
        const abs = Math.abs(value);
        const max = kind === "rate" ? 2 : abs >= 1000 ? 2 : abs >= 1 ? 4 : 6;
        const text = value.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: max });
        return kind === "rate" ? text + "%" : text;
    }

    function formatDate(iso, freq) {
        const d = new Date(iso + "T00:00:00");
        const opts = freq === "M" ? { month: "2-digit", year: "numeric" } : { day: "2-digit", month: "2-digit", year: "numeric" };
        return new Intl.DateTimeFormat(locale(), opts).format(d);
    }

    function changeCell(value, kind) {
        const td = document.createElement("td");
        if (value === null || value === undefined) {
            td.textContent = "—";
            td.className = "muted";
            return td;
        }
        const sign = value > 0 ? "+" : value < 0 ? "−" : "";
        const abs = Math.abs(value);
        td.textContent = kind === "rate"
            ? sign + abs.toLocaleString(locale(), { maximumFractionDigits: 1 }) + " bp"
            : sign + abs.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + "%";
        td.className = value > 0 ? "up" : value < 0 ? "down" : "";
        td.title = kind === "rate" ? t("bpTitle") : t("pctTitle");
        return td;
    }

    function cell(text, className) {
        const td = document.createElement("td");
        td.textContent = text;
        if (className) td.className = className;
        return td;
    }

    // ------------------------------------------------------------ static texts

    function applyStaticTexts() {
        document.documentElement.lang = state.lang;
        document.title = "HyperSheet - " + t("tabMarket");
        document.querySelectorAll("[data-i18n]").forEach(function (el) { el.textContent = t(el.dataset.i18n); });
        document.querySelectorAll("[data-i18n-placeholder]").forEach(function (el) { el.placeholder = t(el.dataset.i18nPlaceholder); });
        document.querySelectorAll("[data-i18n-title]").forEach(function (el) { el.title = t(el.dataset.i18nTitle); });
        langEl.value = state.lang;
    }

    // ------------------------------------------------------------ menus

    function renderMenus() {
        menusEl.innerHTML = "";
        state.catalog.groups.forEach(function (group) {
            const wrap = document.createElement("div");
            wrap.className = "menu-item";

            const count = group.items.filter(function (it) { return state.selected.has(it.code); }).length;
            const button = document.createElement("button");
            button.type = "button";
            button.className = "menu-button";
            button.setAttribute("aria-haspopup", "true");
            button.setAttribute("aria-expanded", state.openMenu === group.id ? "true" : "false");
            button.textContent = nameOf(group.name);
            if (count) {
                const badge = document.createElement("span");
                badge.className = "menu-count";
                badge.textContent = count;
                button.appendChild(badge);
            }
            button.addEventListener("click", function (ev) {
                ev.stopPropagation();
                state.openMenu = state.openMenu === group.id ? null : group.id;
                renderMenus();
            });
            wrap.appendChild(button);

            if (state.openMenu === group.id) {
                wrap.appendChild(renderDropdown(group));
            }
            menusEl.appendChild(wrap);
        });
    }

    function renderDropdown(group) {
        const drop = document.createElement("div");
        drop.className = "menu-dropdown";
        drop.addEventListener("click", function (ev) { ev.stopPropagation(); });

        const actions = document.createElement("div");
        actions.className = "menu-actions";
        [["all", function (it) { return it.available; }],
         ["none", function () { return false; }],
         ["defaults", function (it) { return group.default.includes(it.code); }]].forEach(function ([key, keep]) {
            const b = document.createElement("button");
            b.type = "button";
            b.textContent = t(key);
            b.addEventListener("click", function () {
                group.items.forEach(function (it) {
                    if (keep(it)) state.selected.add(it.code); else state.selected.delete(it.code);
                });
                selectionChanged();
            });
            actions.appendChild(b);
        });
        drop.appendChild(actions);

        const list = document.createElement("div");
        list.className = "menu-list";
        let anyMissing = false;
        group.items.forEach(function (it) {
            const label = document.createElement("label");
            label.className = "menu-option" + (it.available ? "" : " unavailable");
            const box = document.createElement("input");
            box.type = "checkbox";
            box.checked = state.selected.has(it.code);
            box.disabled = !it.available;
            box.addEventListener("change", function () {
                if (box.checked) state.selected.add(it.code); else state.selected.delete(it.code);
                selectionChanged();
            });
            const text = document.createElement("span");
            text.textContent = nameOf(it.name);
            label.appendChild(box);
            label.appendChild(text);
            if (!it.available) {
                anyMissing = true;
                const note = document.createElement("span");
                note.className = "menu-note";
                note.textContent = t("noSource");
                label.appendChild(note);
            }
            list.appendChild(label);
        });
        drop.appendChild(list);

        if (anyMissing) {
            const foot = document.createElement("div");
            foot.className = "menu-foot";
            foot.textContent = t("noProviderNote");
            drop.appendChild(foot);
        }
        return drop;
    }

    document.addEventListener("click", function () {
        if (state.openMenu) { state.openMenu = null; renderMenus(); }
    });
    document.addEventListener("keydown", function (ev) {
        if (ev.key === "Escape" && state.openMenu) { state.openMenu = null; renderMenus(); }
    });

    // ------------------------------------------------------------ tables

    function renderGroups() {
        groupsEl.innerHTML = "";
        let shown = 0;
        state.catalog.groups.forEach(function (group) {
            const items = group.items.filter(function (it) { return state.selected.has(it.code); });
            if (!items.length) return;
            shown += 1;

            const section = document.createElement("section");
            section.className = "market-group";
            const h2 = document.createElement("h2");
            h2.textContent = nameOf(group.name);
            section.appendChild(h2);

            const table = document.createElement("table");
            const head = document.createElement("thead");
            const hr = document.createElement("tr");
            ["colInstrument", "colLast", "col1D", "col1M", "colYTD", "colDate"].forEach(function (key) {
                const th = document.createElement("th");
                th.textContent = t(key);
                hr.appendChild(th);
            });
            head.appendChild(hr);
            table.appendChild(head);

            const tbody = document.createElement("tbody");
            items.forEach(function (it) {
                const q = state.quotes[it.code];
                const tr = document.createElement("tr");
                tr.dataset.search = (nameOf(it.name) + " " + it.name.en + " " + it.code + " " + nameOf(group.name)).toLowerCase();
                const name = cell(nameOf(it.name));
                name.title = it.code + (it.source ? " · " + it.source : "");
                tr.appendChild(name);
                if (!q) {
                    const td = cell("…", "muted");
                    td.colSpan = 5;
                    tr.appendChild(td);
                } else if (q.error) {
                    const td = cell(t("notAvailable") + ": " + (q.unavailable ? t("noSource") : q.error), "row-error");
                    td.colSpan = 5;
                    tr.appendChild(td);
                } else {
                    tr.appendChild(cell(formatValue(q.last, it.kind)));
                    tr.appendChild(changeCell(q.ch_1d, it.kind));
                    tr.appendChild(changeCell(q.ch_1m, it.kind));
                    tr.appendChild(changeCell(q.ch_ytd, it.kind));
                    tr.appendChild(cell(formatDate(q.date, it.freq), "muted"));
                }
                tbody.appendChild(tr);
            });
            table.appendChild(tbody);
            section.appendChild(table);
            groupsEl.appendChild(section);
        });

        if (!shown) {
            const empty = document.createElement("div");
            empty.className = "market-empty";
            empty.textContent = t("emptySelection");
            groupsEl.appendChild(empty);
        }
        applySearch();
    }

    function renderSources() {
        sourcesEl.innerHTML = "";
        const intro = document.createElement("div");
        intro.textContent = t("footerIntro");
        sourcesEl.appendChild(intro);
        state.catalog.sources.forEach(function (src) {
            const line = document.createElement("div");
            const link = document.createElement("a");
            link.href = src.url;
            link.target = "_blank";
            link.rel = "noopener";
            link.textContent = src.name;
            line.appendChild(document.createTextNode(t("source") + ": "));
            line.appendChild(link);
            line.appendChild(document.createTextNode(" — " + nameOf(src.note)));
            sourcesEl.appendChild(line);
        });
    }

    function applySearch() {
        const q = searchEl.value.trim().toLowerCase();
        let visibleTotal = 0;
        groupsEl.querySelectorAll(".market-group").forEach(function (section) {
            let visible = 0;
            section.querySelectorAll("tbody tr").forEach(function (tr) {
                const show = !q || tr.dataset.search.includes(q);
                tr.hidden = !show;
                if (show) visible += 1;
            });
            section.hidden = visible === 0;
            visibleTotal += visible;
        });
        let note = groupsEl.querySelector(".market-nomatch");
        if (q && !visibleTotal && groupsEl.querySelector(".market-group")) {
            if (!note) {
                note = document.createElement("div");
                note.className = "market-empty market-nomatch";
                groupsEl.appendChild(note);
            }
            note.textContent = t("noMatch");
        } else if (note) {
            note.remove();
        }
    }

    function renderStatus(error) {
        statusEl.className = "market-status" + (error ? " error" : "");
        if (error) {
            statusEl.textContent = t("loadError") + " (" + error + ")";
        } else if (state.loading) {
            statusEl.textContent = state.fetchedAt ? t("refreshing") : t("loading");
        } else if (state.fetchedAt) {
            statusEl.textContent = t("updated") + " " + new Intl.DateTimeFormat(locale(), { hour: "2-digit", minute: "2-digit" }).format(new Date(state.fetchedAt));
        } else {
            statusEl.textContent = "";
        }
    }

    function renderAll() {
        applyStaticTexts();
        renderMenus();
        renderGroups();
        renderSources();
        renderStatus();
    }

    // ------------------------------------------------------------ data

    let fetchTimer = null;

    function selectionChanged() {
        save(SELECTION_KEY, JSON.stringify(Array.from(state.selected)));
        renderMenus();
        renderGroups();
        clearTimeout(fetchTimer);
        fetchTimer = setTimeout(function () { fetchQuotes(false); }, 250);
    }

    async function fetchQuotes(refresh) {
        const codes = Array.from(state.selected).filter(function (c) { return refresh || !(c in state.quotes); });
        if (!codes.length) { renderStatus(); return; }
        state.loading = true;
        refreshBtn.disabled = true;
        renderStatus();
        try {
            const res = await fetch("/api/v1/market/quotes?codes=" + encodeURIComponent(codes.join(",")) + (refresh ? "&refresh=true" : ""));
            if (!res.ok) throw new Error("HTTP " + res.status);
            const data = await res.json();
            Object.assign(state.quotes, data.quotes);
            state.fetchedAt = data.fetched_at;
            state.loading = false;
            renderGroups();
            renderStatus();
        } catch (err) {
            state.loading = false;
            renderStatus(err.message);
        } finally {
            refreshBtn.disabled = false;
        }
    }

    async function init() {
        state.lang = pickLang();
        applyStaticTexts();
        statusEl.textContent = t("loading");
        try {
            const res = await fetch("/api/v1/market/catalog");
            if (!res.ok) throw new Error("HTTP " + res.status);
            state.catalog = await res.json();
        } catch (err) {
            renderStatus(err.message);
            return;
        }

        const known = new Set();
        state.catalog.groups.forEach(function (g) { g.items.forEach(function (it) { if (it.available) known.add(it.code); }); });
        let stored = null;
        try { stored = JSON.parse(load(SELECTION_KEY) || "null"); } catch (e) { stored = null; }
        if (Array.isArray(stored)) {
            stored.forEach(function (c) { if (known.has(c)) state.selected.add(c); });
        } else {
            state.catalog.groups.forEach(function (g) { g.default.forEach(function (c) { state.selected.add(c); }); });
        }

        renderAll();
        fetchQuotes(false);
    }

    langEl.addEventListener("change", function () {
        state.lang = STRINGS[langEl.value] ? langEl.value : "en";
        save(LANG_KEY, state.lang);
        renderAll();
    });
    refreshBtn.addEventListener("click", function () { fetchQuotes(true); });
    searchEl.addEventListener("input", applySearch);

    init();
})();
