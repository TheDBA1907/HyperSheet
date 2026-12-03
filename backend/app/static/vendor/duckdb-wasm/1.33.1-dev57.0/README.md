# duckdb-wasm 1.33.1-dev57.0 (DuckDB v1.5.4), MIT

- `duckdb-bundle.mjs`: `@duckdb/duckdb-wasm` + `apache-arrow`, esbuild ile tek dosya (ESM, minify).
  Yeniden üretmek: `echo 'export * from "@duckdb/duckdb-wasm";' > entry.mjs && npx esbuild entry.mjs --bundle --format=esm --minify --outfile=duckdb-bundle.mjs`
- `duckdb-browser-eh.worker.js`, `duckdb-browser-mvp.worker.js`: paketten aynen.
- `.wasm` dosyaları (~36–41 MB) projede tutulmuyor; sayfa jsDelivr'den indirir (tarayıcı önbelleğe alır):
  https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.33.1-dev57.0/dist/
- Python tarafı yeni .hyper dosyalarını bu sürümün okuyabileceği depolama sürümüyle yazar (`STORAGE_COMPATIBILITY` = v1.5.0).
