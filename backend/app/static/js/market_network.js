// Market Data page: pick instruments from the group menus, see end-of-day values.
// UI languages: English, Deutsch, Español, Türkçe (choice and selection are kept in this browser).

(function () {
    const STRINGS = {
        en: {
            tabWorkbenchTitle: "A blank sheet to prepare your data: type or paste a table", tabSpreadsheetTitle: "Your data as rows, columns and filters", tabMarketTitle: "Exchange rates, gold, stock markets and interest rates. End-of-day values, not live prices", searchTitle: "Show only the instruments with this name", langTitle: "Choose the language of this page", logoTitle: "Back to HyperSheet", groupTitle: "Choose which instruments of this group to show", itemTitle: "Show or hide this instrument", allTitle: "Show all of this group", noneTitle: "Hide all of this group", sourceTitle: "Open the website of this source",
            toSheet: "⇩ Copy to sheet", toSheetTitle: "Copy the selected instruments into a new HyperSheet file (a snapshot; also usable in formulas by code, e.g. USDTRY)", askName: "Name of the new file:", fileExists: "A file with this name already exists. Replace it?", toSheetError: "Could not create the file", codeTitle: "Code for formulas in the spreadsheet, e.g. Revenue / USDTRY",
            tabWorkbench: "Workbench", tabSpreadsheet: "Workbook", tabMarket: "Market Data",
            search: "Search instrument…", refresh: "⟳ Refresh", refreshTitle: "Fetch again from the sources",
            loading: "Loading…", refreshing: "Refreshing…", updated: "Updated", loadError: "Could not load market data",
            colInstrument: "Instrument", colLast: "Last", col1D: "1D", col1M: "1M", colYTD: "YTD", colDate: "Date",
            notAvailable: "Not available", noSource: "needs a data provider",
            all: "All", none: "None",
            emptySelection: "Nothing selected. Pick instruments from the menus above.",
            noMatch: "No selected instrument matches the search.",
            footerIntro: "End-of-day data for information only, not live prices. 1D = since the previous observation, 1M = since 30 days earlier, YTD = since the end of last year. Monthly series show the month.",
            source: "Source", bpTitle: "Change in basis points (1 bp = 0.01 percentage point)", pctTitle: "Change in %",
            noProviderNote: "Greyed-out items have no free source yet (usually licensed data).",
        },
        de: {
            tabWorkbenchTitle: "Ein leeres Blatt zum Vorbereiten Ihrer Daten: Tabelle eintippen oder einfügen", tabSpreadsheetTitle: "Ihre Daten als Zeilen, Spalten und Filter", tabMarketTitle: "Wechselkurse, Gold, Börsen und Zinsen. Tagesschlusswerte, keine Echtzeitkurse", searchTitle: "Nur Instrumente mit diesem Namen zeigen", langTitle: "Sprache dieser Seite wählen", logoTitle: "Zurück zu HyperSheet", groupTitle: "Instrumente dieser Gruppe auswählen", itemTitle: "Dieses Instrument ein- oder ausblenden", allTitle: "Alle dieser Gruppe zeigen", noneTitle: "Alle dieser Gruppe ausblenden", sourceTitle: "Website dieser Quelle öffnen",
            toSheet: "⇩ In Tabelle übernehmen", toSheetTitle: "Ausgewählte Instrumente in eine neue HyperSheet-Datei kopieren (Momentaufnahme; in Formeln per Code nutzbar, z. B. USDTRY)", askName: "Name der neuen Datei:", fileExists: "Eine Datei mit diesem Namen gibt es schon. Ersetzen?", toSheetError: "Datei konnte nicht erstellt werden", codeTitle: "Code für Formeln in der Tabelle, z. B. Umsatz / USDTRY",
            tabWorkbench: "Werkbank", tabSpreadsheet: "Arbeitsmappe", tabMarket: "Marktdaten",
            search: "Instrument suchen…", refresh: "⟳ Aktualisieren", refreshTitle: "Erneut von den Quellen abrufen",
            loading: "Wird geladen…", refreshing: "Wird aktualisiert…", updated: "Aktualisiert", loadError: "Marktdaten konnten nicht geladen werden",
            colInstrument: "Instrument", colLast: "Letzter", col1D: "1T", col1M: "1M", colYTD: "Lfd. J.", colDate: "Datum",
            notAvailable: "Nicht verfügbar", noSource: "benötigt einen Datenanbieter",
            all: "Alle", none: "Keine",
            emptySelection: "Nichts ausgewählt. Wählen Sie Instrumente in den Menüs oben.",
            noMatch: "Kein ausgewähltes Instrument passt zur Suche.",
            footerIntro: "Tagesschlussdaten nur zur Information, keine Echtzeitkurse. 1T = seit der vorherigen Beobachtung, 1M = seit 30 Tagen, Lfd. J. = seit Ende des Vorjahres. Monatliche Reihen zeigen den Monat.",
            source: "Quelle", bpTitle: "Veränderung in Basispunkten (1 Bp = 0,01 Prozentpunkte)", pctTitle: "Veränderung in %",
            noProviderNote: "Ausgegraute Einträge haben noch keine kostenlose Quelle (meist lizenzierte Daten).",
        },
        es: {
            tabWorkbenchTitle: "Una hoja en blanco para preparar sus datos: escriba o pegue una tabla", tabSpreadsheetTitle: "Sus datos en filas, columnas y filtros", tabMarketTitle: "Tipos de cambio, oro, bolsas y tipos de interés. Valores de cierre, no en tiempo real", searchTitle: "Mostrar solo los instrumentos con este nombre", langTitle: "Elegir el idioma de esta página", logoTitle: "Volver a HyperSheet", groupTitle: "Elegir qué instrumentos de este grupo mostrar", itemTitle: "Mostrar u ocultar este instrumento", allTitle: "Mostrar todos los de este grupo", noneTitle: "Ocultar todos los de este grupo", sourceTitle: "Abrir el sitio web de esta fuente",
            toSheet: "⇩ Copiar a la hoja", toSheetTitle: "Copiar los instrumentos seleccionados a un nuevo archivo HyperSheet (una instantánea; también se usan en fórmulas por su código, p. ej. USDTRY)", askName: "Nombre del nuevo archivo:", fileExists: "Ya existe un archivo con ese nombre. ¿Reemplazarlo?", toSheetError: "No se pudo crear el archivo", codeTitle: "Código para fórmulas en la hoja, p. ej. Ingresos / USDTRY",
            tabWorkbench: "Banco de trabajo", tabSpreadsheet: "Libro", tabMarket: "Datos de mercado",
            search: "Buscar instrumento…", refresh: "⟳ Actualizar", refreshTitle: "Volver a consultar las fuentes",
            loading: "Cargando…", refreshing: "Actualizando…", updated: "Actualizado", loadError: "No se pudieron cargar los datos de mercado",
            colInstrument: "Instrumento", colLast: "Último", col1D: "1D", col1M: "1M", colYTD: "En el año", colDate: "Fecha",
            notAvailable: "No disponible", noSource: "necesita un proveedor de datos",
            all: "Todos", none: "Ninguno",
            emptySelection: "No hay nada seleccionado. Elija instrumentos en los menús de arriba.",
            noMatch: "Ningún instrumento seleccionado coincide con la búsqueda.",
            footerIntro: "Datos de cierre solo informativos, no son precios en tiempo real. 1D = desde la observación anterior, 1M = desde hace 30 días, En el año = desde el cierre del año pasado. Las series mensuales muestran el mes.",
            source: "Fuente", bpTitle: "Variación en puntos básicos (1 pb = 0,01 punto porcentual)", pctTitle: "Variación en %",
            noProviderNote: "Los elementos en gris aún no tienen una fuente gratuita (suelen ser datos con licencia).",
        },
        tr: {
            tabWorkbenchTitle: "Verini hazırladığın boş sayfa: tablo yaz ya da yapıştır", tabSpreadsheetTitle: "Verin satır, kolon ve filtre olarak", tabMarketTitle: "Döviz, altın, borsa ve faiz. Gün sonu değerleri, anlık fiyat değil", searchTitle: "Yalnızca bu ada uyan araçları göster", langTitle: "Bu sayfanın dilini seç", logoTitle: "HyperSheet'e dön", groupTitle: "Bu gruptan hangi araçların görüneceğini seç", itemTitle: "Bu aracı göster ya da gizle", allTitle: "Bu grubun hepsini göster", noneTitle: "Bu grubun hepsini gizle", sourceTitle: "Bu kaynağın sitesini aç",
            toSheet: "⇩ Tabloya aktar", toSheetTitle: "Seçili araçları yeni bir HyperSheet dosyasına kopyala (anlık görüntü; formüllerde koduyla da kullanılır, örn. USDTRY)", askName: "Yeni dosyanın adı:", fileExists: "Bu adda bir dosya zaten var. Üzerine yazılsın mı?", toSheetError: "Dosya oluşturulamadı", codeTitle: "Tablodaki formüllerde kullanılacak kod, örn. Gelir / USDTRY",
            tabWorkbench: "Tezgâh", tabSpreadsheet: "Çalışma kitabı", tabMarket: "Piyasa Verileri",
            search: "Araç ara…", refresh: "⟳ Yenile", refreshTitle: "Kaynaklardan yeniden çek",
            loading: "Yükleniyor…", refreshing: "Yenileniyor…", updated: "Güncellendi", loadError: "Piyasa verileri yüklenemedi",
            colInstrument: "Araç", colLast: "Son", col1D: "1G", col1M: "1A", colYTD: "Yılbaşı", colDate: "Tarih",
            notAvailable: "Veri yok", noSource: "veri sağlayıcı gerekiyor",
            all: "Tümü", none: "Hiçbiri",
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
    const toSheetBtn = document.getElementById("marketToSheet");

    const state = {
        lang: "en",
        catalog: null,
        selected: new Set(),
        quotes: {},
        fetchedAt: null,
        loading: false,
        openMenu: null,
        flash: {},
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

    // ------------------------------------------------------------ row icons (drawn here, nothing loaded from outside)

    const CURRENCY_SIGNS = {
        USD: "$", EUR: "€", GBP: "£", CHF: "Fr", JPY: "¥", CNY: "¥", RUB: "₽", KRW: "₩", AZN: "₼", KZT: "₸",
        AUD: "A$", CAD: "C$", NZD: "N$", SEK: "kr", NOK: "kr", DKK: "kr", INR: "₹", TRY: "₺", XDR: "SDR",
    };
    const ICONS = {
        GOLDGRAMTRY: ["Au", "gold"], XAUUSD: ["Au", "gold"], SILVERGRAMTRY: ["Ag", "silver"], XAGUSD: ["Ag", "silver"],
        XPTUSD: ["Pt", "silver"], XPDUSD: ["Pd", "silver"],
        BTCUSD: ["₿", "crypto"], ETHUSD: ["Ξ", "crypto"], LTCUSD: ["Ł", "crypto"], BCHUSD: ["₿", "crypto"],
        BRENT: ["B", "oil"], WTI: ["W", "oil"], NATGAS: ["G", "oil"],
        COPPER: ["Cu", "metal"], ALUMINIUM: ["Al", "metal"], NICKEL: ["Ni", "metal"], ZINC: ["Zn", "metal"],
        WHEAT: ["Wh", "agri"], CORN: ["Co", "agri"], SOYBEANS: ["So", "agri"], COFFEE: ["Cf", "agri"], SUGAR: ["Su", "agri"], COTTON: ["Ct", "agri"],
        SP500: ["S", "index"], NASDAQCOM: ["N", "index"], NASDAQ100: ["N", "index"], DJIA: ["D", "index"], NIKKEI225: ["N", "index"],
        BIST100: ["B", "index"], BIST30: ["B", "index"], DAX: ["D", "index"], FTSE100: ["F", "index"], CAC40: ["C", "index"],
        STOXX50: ["E", "index"], HANGSENG: ["H", "index"], SHCOMP: ["S", "index"],
        VIX: ["V", "risk"], VXN: ["V", "risk"], TR_CDS: ["C", "risk"],
    };

    // Flags: flag-icons 7.6.0 (MIT), kept in static/vendor/flag-icons (flags.css, only the flags we use)
    const CCY_FLAG = {
        USD: "us", EUR: "eu", GBP: "gb", CHF: "ch", JPY: "jp", CNY: "cn", AUD: "au", CAD: "ca", DKK: "dk",
        SEK: "se", NOK: "no", SAR: "sa", KWD: "kw", QAR: "qa", AED: "ae", RUB: "ru", RON: "ro", PKR: "pk",
        KRW: "kr", AZN: "az", KZT: "kz", NZD: "nz", MXN: "mx", BRL: "br", INR: "in", SGD: "sg", HKD: "hk",
        ZAR: "za", THB: "th", TRY: "tr",
    };
    const CODE_FLAG = {
        SP500: "us", NASDAQCOM: "us", NASDAQ100: "us", DJIA: "us", NIKKEI225: "jp", BIST100: "tr", BIST30: "tr",
        DAX: "de", FTSE100: "gb", CAC40: "fr", STOXX50: "eu", HANGSENG: "hk", SHCOMP: "cn",
        FEDFUNDS: "us", US1M: "us", US3M: "us", US1Y: "us", US2Y: "us", US5Y: "us", US10Y: "us", US30Y: "us",
        US10Y_REAL: "us", US10Y_BE: "us", US10Y2Y: "us", ECBDEPO: "eu", TCMB_POLICY: "tr", TR2Y: "tr", TR10Y: "tr",
        DE10Y: "de", US_HY: "us", US_IG: "us", TR_CDS: "tr", USDBROAD: "us",
    };
    const BARS = { GOLDGRAMTRY: "gold", XAUUSD: "gold", SILVERGRAMTRY: "silver", XAGUSD: "silver", XPTUSD: "platinum", XPDUSD: "platinum" };

    function flagFor(group, it) {
        if (CODE_FLAG[it.code]) return CODE_FLAG[it.code];
        if (group.id === "fx_try") return CCY_FLAG[it.code.slice(0, 3)];
        if (group.id === "fx_world") {
            const a = it.code.slice(0, 3), b = it.code.slice(3, 6);
            return CCY_FLAG[a === "USD" ? b : a];
        }
        return null;
    }

    // A small metal bar, drawn here
    function barIcon(kind) {
        const colors = {
            gold: ["#fde68a", "#f5c542", "#b7841b"],
            silver: ["#f8fafc", "#cbd5e1", "#8391a5"],
            platinum: ["#f1f5f9", "#b8c2cf", "#6b7a90"],
        }[kind];
        const ns = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(ns, "svg");
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("class", "row-bar");
        svg.setAttribute("aria-hidden", "true");
        svg.innerHTML =
            '<path d="M6.5 8.5h11l3.5 8h-18z" fill="' + colors[1] + '"/>' +
            '<path d="M6.5 8.5h11l-1.2 2.6H7.7z" fill="' + colors[0] + '"/>' +
            '<path d="M3 16.5h18l-0.6 1.5H3.6z" fill="' + colors[2] + '"/>';
        return svg;
    }

    function iconFor(group, it) {
        if (ICONS[it.code]) return ICONS[it.code];
        if (group.id === "fx_try" || group.id === "fx_world") {
            const base = it.code === "USDBROAD" ? "USD" : it.code.slice(0, 3);
            return [CURRENCY_SIGNS[base] || base.slice(0, 2), "fx"];
        }
        if (group.id === "rates" || it.kind === "rate") return ["%", "rate"];
        return [it.code.slice(0, 2), "other"];
    }

    function shortCode(group, it) {
        if (group.id === "fx_try") return it.code.replace(/TRY$/, "");
        return "";
    }

    // TRY rates: "USD  US Dollar" (currency name in the chosen language) instead of "USD  USD/TRY"
    function displayName(group, it) {
        const code = shortCode(group, it);
        if (code && code !== "XDR" && typeof Intl.DisplayNames === "function") {
            try {
                const label = new Intl.DisplayNames([locale()], { type: "currency" }).of(code);
                if (label && label !== code) return label;
            } catch (e) { /* fall back to the catalog name */ }
        }
        return nameOf(it.name);
    }

    function nameCell(group, it) {
        const td = document.createElement("td");
        const wrap = document.createElement("div");
        wrap.className = "cell-name";
        td.appendChild(wrap);
        const flag = flagFor(group, it);
        if (BARS[it.code]) {
            wrap.appendChild(barIcon(BARS[it.code]));
        } else if (flag) {
            const img = document.createElement("span");
            img.className = "row-flag flag-" + flag;
            img.setAttribute("aria-hidden", "true");
            wrap.appendChild(img);
        } else {
            const [glyph, kind] = iconFor(group, it);
            const icon = document.createElement("span");
            icon.className = "row-icon icon-" + kind;
            icon.textContent = glyph;
            icon.setAttribute("aria-hidden", "true");
            wrap.appendChild(icon);
        }
        const code = shortCode(group, it);
        if (code) {
            const c = document.createElement("span");
            c.className = "row-code";
            c.textContent = code;
            wrap.appendChild(c);
        }
        const text = document.createElement("span");
        text.className = "row-text";
        const n = document.createElement("span");
        n.className = "row-name";
        n.textContent = displayName(group, it);
        text.appendChild(n);
        const ticker = document.createElement("span");
        ticker.className = "row-ticker";
        ticker.textContent = it.code;
        ticker.title = t("codeTitle");
        text.appendChild(ticker);
        wrap.appendChild(text);
        td.title = it.code + (it.source ? " · " + it.source : "");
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
            button.title = t("groupTitle");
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
         ["none", function () { return false; }]].forEach(function ([key, keep]) {
            const b = document.createElement("button");
            b.type = "button";
            b.textContent = t(key);
            b.title = t(key + "Title");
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
            if (it.available) label.title = t("itemTitle");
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
            const count = document.createElement("span");
            count.className = "group-count";
            count.textContent = items.length;
            h2.appendChild(count);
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
                tr.dataset.search = (displayName(group, it) + " " + nameOf(it.name) + " " + it.name.en + " " + it.code + " " + nameOf(group.name)).toLowerCase();
                tr.appendChild(nameCell(group, it));
                if (!q) {
                    const td = cell("…", "muted");
                    td.colSpan = 5;
                    tr.appendChild(td);
                } else if (q.error) {
                    const td = cell(t("notAvailable") + ": " + (q.unavailable ? t("noSource") : q.error), "row-error");
                    td.colSpan = 5;
                    tr.appendChild(td);
                } else {
                    const flash = state.flash[it.code];
                    tr.appendChild(cell(formatValue(q.last, it.kind), "last" + (flash ? " flash-" + flash : "")));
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
            link.title = t("sourceTitle");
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
            const res = await hsWait(t(refresh ? "refreshing" : "loading"), function () {
                return fetch("/api/v1/market/quotes?codes=" + encodeURIComponent(codes.join(",")) + (refresh ? "&refresh=true" : ""));
            }, { block: false });       // more instruments can be ticked meanwhile
            if (!res.ok) throw new Error("HTTP " + res.status);
            const data = await res.json();
            // briefly mark values that moved since the last load
            state.flash = {};
            Object.entries(data.quotes).forEach(function ([code, q]) {
                const old = state.quotes[code];
                if (old && !old.error && !q.error && old.last !== q.last) state.flash[code] = q.last > old.last ? "up" : "down";
            });
            Object.assign(state.quotes, data.quotes);
            if (Object.keys(state.flash).length) {
                setTimeout(function () { state.flash = {}; renderGroups(); }, 1600);
            }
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
            const res = await hsWait(t("loading"), function () { return fetch("/api/v1/market/catalog"); });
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
        // First visit starts empty: the user picks what to see; later visits keep their choice.
        if (Array.isArray(stored)) {
            stored.forEach(function (c) { if (known.has(c)) state.selected.add(c); });
        }

        renderAll();
        fetchQuotes(false);
    }

    langEl.addEventListener("change", function () {
        state.lang = STRINGS[langEl.value] ? langEl.value : "en";
        save(LANG_KEY, state.lang);
        renderAll();
    });
    async function copyToSheet() {
        const codes = [];
        state.catalog.groups.forEach(function (g) {
            g.items.forEach(function (it) { if (state.selected.has(it.code) && it.available) codes.push(it.code); });
        });
        if (!codes.length) { window.alert(t("emptySelection")); return; }
        const today = new Date().toISOString().slice(0, 10);
        const name = window.prompt(t("askName"), t("tabMarket") + " " + today);
        if (!name || !name.trim()) return;
        // The workbook is made in the browser on the Workbook page, not on the server
        // (user data never goes to the server): hand the request over and go there.
        try {
            window.sessionStorage.setItem("hs-market-sheet", JSON.stringify({ codes: codes, name: name.trim(), lang: state.lang }));
            window.location.href = "/";
        } catch (err) {
            statusEl.textContent = t("toSheetError") + ": " + err.message;
        }
    }

    refreshBtn.addEventListener("click", function () { fetchQuotes(true); });
    toSheetBtn.addEventListener("click", copyToSheet);
    searchEl.addEventListener("input", applySearch);

    init();
})();
