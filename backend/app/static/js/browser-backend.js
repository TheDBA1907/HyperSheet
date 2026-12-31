// HyperSheet runs in this browser. User data never goes to the server.
//
// The same Python back end (FastAPI, DuckDB) runs here in Pyodide. Requests to /api/v1/hyper/...
// are answered by that local Python, not sent over the network. Workbooks live in this tab's
// memory; File → Open reads them from the user's disk and File → Save writes them back there.
// Only the app's own files and market data (not user data) come from the server.

(function () {
    const API = "/api/v1/hyper";
    const LOCAL_PATHS = [API, "/api/v1/market/to-sheet"];   // answered here, never by the server
    const PYODIDE_BASE = "/static/pyodide/";
    const realFetch = window.fetch.bind(window);
    let rt = null;
    let py = null;
    let readyResolve;
    let readyReject;
    const ready = new Promise((resolve, reject) => { readyResolve = resolve; readyReject = reject; });

    function banner(text, isError) {
        let el = document.getElementById("hsEngine");
        if (!el) {
            el = document.createElement("div");
            el.id = "hsEngine";
            el.className = "engine-banner";
            el.setAttribute("role", "status");
            (document.body || document.documentElement).appendChild(el);
        }
        el.textContent = text || "";
        el.classList.toggle("error", Boolean(isError));
        el.hidden = !text;
    }

    function isLocal(url) {
        try {
            const u = new URL(url, window.location.href);
            return u.origin === window.location.origin && LOCAL_PATHS.some(p => u.pathname.startsWith(p));
        } catch (error) {
            return false;
        }
    }

    // ---------------------------------------------------------------- start

    async function start() {
        const t0 = performance.now();
        banner("Starting HyperSheet");
        // no-cache: a new wheel (e.g. xlrd for .xls) must be seen without the user clearing the cache
        const manifest = await (await realFetch(PYODIDE_BASE + "manifest.json", { cache: "no-cache" })).json();
        const base = `${PYODIDE_BASE}${manifest.version}/`;
        const { loadPyodide } = await import(base + "pyodide.mjs");
        py = await loadPyodide({ indexURL: base });
        await py.loadPackage(manifest.packages);
        await py.loadPackage(manifest.wheels.map(w => base + w));
        const code = await (await realFetch("/browser/app.zip")).arrayBuffer();
        py.unpackArchive(code, "zip", { extractDir: "/hs/src" });
        py.runPython("import sys; sys.path.insert(0, '/hs/src')");
        rt = py.pyimport("app.browser.runtime");
        const info = rt.start();
        loadMarketQuotes();   // in the background; not user data
        await loadUsdMonths("/static/data/tcmb_usd_monthly.json"); // finished months come with the app
        loadUsdMonths("/api/v1/market/usd-months");                // the months after them, in the background
        const seconds = ((performance.now() - t0) / 1000).toFixed(1);
        banner("");
        console.info(`HyperSheet engine ready in ${seconds} s (${info}). Your data stays in this browser.`);
        window.hsBackend.info = `${info}, started in ${seconds} s`;
        readyResolve();
    }

    async function loadMarketQuotes(wanted) {
        try {
            const codes = wanted || rt.formula_codes().toJs();
            if (!codes.length) return;
            const r = await realFetch(`/api/v1/market/quotes?codes=${encodeURIComponent(codes.slice(0, 200).join(","))}`);
            if (!r.ok) return;
            const body = await r.json();
            rt.set_market_quotes(py.toPy(body.quotes || {}));
        } catch (error) {
            console.warn("Market data not loaded:", error);
        }
    }

    // Average TCMB dollar rate of each month, for USD( ) in formulas. Every month is asked for,
    // so nothing about the workbook goes out.
    async function loadUsdMonths(url) {
        try {
            const r = await realFetch(url, { cache: "no-cache" });
            if (!r.ok) return;
            const isNew = rt.set_usd_months(py.toPy((await r.json()).months || {}));
            if (isNew) window.dispatchEvent(new Event("hs-usd-rates"));
        } catch (error) {
            console.warn("Dollar rates not loaded:", error);
        }
    }

    // ---------------------------------------------------------------- requests → local Python

    async function localFetch(input, init) {
        await ready;
        const req = new Request(input, init);
        const u = new URL(req.url);
        const body = ["GET", "HEAD"].includes(req.method) ? new Uint8Array() : new Uint8Array(await req.arrayBuffer());
        const headers = [...req.headers.entries()];
        const pyHeaders = py.toPy(headers);
        // ASGI wants the decoded path (a real web server does this): "dag%C4%B1n%C4%B1k" -> "dagınık"
        const result = await rt.request(req.method, decodeURIComponent(u.pathname), u.search.replace(/^\?/, ""), pyHeaders, body);
        const [status, outHeaders, data] = result.toJs();
        result.destroy();
        pyHeaders.destroy();
        return new Response(status === 204 || status === 304 ? null : data, { status, headers: outHeaders });
    }

    window.fetch = function (input, init) {
        const url = typeof input === "string" ? input : (input && input.url) || String(input);
        return isLocal(url) ? localFetch(input, init) : realFetch(input, init);
    };

    // ---------------------------------------------------------------- workbooks (File menu)

    window.hsBackend = {
        ready,
        info: "",
        async putWorkbook(name, bytes) {
            await ready;
            return rt.put_workbook(name, bytes);
        },
        async getWorkbook(name) {
            await ready;
            const proxy = rt.get_workbook(name);
            const bytes = proxy.toJs();
            proxy.destroy();
            return bytes;
        },
        async renameWorkbook(oldName, newName) {
            await ready;
            return rt.rename_workbook(oldName, newName);
        },
        async dropWorkbook(name) {
            await ready;
            rt.drop_workbook(name);
        },
        async loadMarketQuotes(codes) {
            await ready;
            await loadMarketQuotes(codes);
        },
    };

    start().catch(error => {
        console.error(error);
        banner(`HyperSheet could not start in this browser: ${error.message || error}`, true);
        readyReject(error);
    });
})();
