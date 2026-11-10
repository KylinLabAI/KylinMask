# sampleMacWasmTest — matrix cell L5 (darwin, headless browser, js-lite WASM)

Consumer E2E app: `main.mjs` (runner, bare Node ≥22, zero dependencies) +
`page/` (in-page consumer). It proves the `wasm-any` slot in a real browser:
the published `@kylinlab/kylinmask-lite` package loads with the `browser`
module graph — `lib/engine.js` → wasm-bindgen glue → `kylinmask_bg.wasm`,
fetched over http — and runs the shared case set in-page.

## Vendor slot (must be restored before the cell runs)

```
test/e2e/vendor/kylinmask/wasm/        ← wasm-any slot: npm pack of wrappers/js-lite
├── package.json                       ← @kylinlab/kylinmask-lite (version read for C01)
├── lib/engine.js                      ← package entry (main/exports)
└── lib/wasm/
    ├── kylinmask.js                   ← wasm-bindgen --target web glue
    └── kylinmask_bg.wasm              ← the Rust core compiled to WebAssembly
```

Restore with `kyart install --frozen` from `test/e2e/` (offline hosts report
the cell as an explicit skip — the wasm slot is not in this machine store).

## How to run

```bash
cd test/e2e/apps/sampleMacWasmTest

# standalone (CHROME_PATH optional when Google Chrome/Chromium is installed):
node main.mjs --cases ../../cases/v1.json \
              --out /tmp/kylinmask-e2e/wasm-out.json \
              --report /tmp/kylinmask-e2e/wasm-report.json

# negative C08 run:
node main.mjs --cases ../../cases/v1.json \
              --out /tmp/kylinmask-e2e/wasm-out.negative.json \
              --report /tmp/kylinmask-e2e/wasm-report.negative.json \
              --negative-missing-lib

# via the suite harness (run.py invokes `node main.mjs` with VENDOR_DIR set):
python3 test/e2e/scripts/run.py --app sampleMacWasmTest
```

The runner: checks the slot (exit `2` when missing), serves `page/` +
`/vendor/` (the wasm slot) on a loopback http server, launches headless
Chromium (env `CHROME_PATH`, else the macOS app bundles, else `chromium` /
`google-chrome` on PATH — no browser → exit `2`), and waits for the in-page
run. Chromium's profile goes to the system temp folder, never the repo tree.

## Payload handover

`page/app.mjs` runs the cases, `console.log`s the payload with a
`KYLINMASK_E2E_PAYLOAD` marker, mirrors it into `document.title`, and POSTs
it to the runner's local server (`/result`). The POST is the transport the
runner consumes (a dependency-free Node runner cannot subscribe to console
messages without CDP; the console/title mirror keeps the payload inspectable
in-page).

## CLI & exit codes

```
--cases <path-to-test/e2e/cases/v1.json>   required
--out   <result.json>                      required — canonical payload (compared)
--report <env-report.json>                 required — environment report (never compared)
--negative-missing-lib                     C08 no-fallback run
```

Exit `0` all pass · `1` functional/conformance failure (a case `ok:false`) ·
`2` environment/setup failure (slot missing, no browser, page error, or
`native_loaded:false` in default mode).

Default mode runs the `default` cases (C01–C06); `--negative-missing-lib`
runs only C08: the page instantiates the wasm glue with a **nonexistent**
`.wasm` URL on the local server and asserts `WebAssembly.instantiate` fails
hard (`ok:true`, value `load_failed`; any fallback/silent success is
`ok:false` / exit `1`). The negative report records `native_loaded:false`.

## Public API surface used

From the published package (`@kylinlab/kylinmask-lite`):

- `new LiteEngine()` — default (built-in rules) engine; `mask(text)`,
  `maskBatch(texts)`, `destroy()`.
- `maskJson(json)` throws `Error("…no structured config")` on a default
  engine — C05 maps that documented failure to error code `5`, asserts the
  message is non-empty and one follow-up `mask` still succeeds.
- C08: wasm-bindgen glue default export `init({ module_or_path })`.

## C01 adaptation (wasm cell)

The wasm-bindgen export set is `LiteEngine` only (`maskText`/`maskBatch`/
`maskJson`); the C-ABI — including `kylinmask_version()` — is not compiled
into the wasm module, so this binding exposes no `version()`/`lastError()`.
C01 therefore resolves the version from the published slot's own package
metadata (`"kylinmask/" + package.json version`; wrapper versions are aligned
with the core per the distribution policy) and treats "clean create without a
throw" as the empty-last-error guard. This is asserted against the fixed
golden literal `kylinmask/0.1.0` like every other cell.

## Offline verification limits

Without the vendor slot, only `node --check main.mjs` / `node --check
page/app.mjs` (syntax) and the fast exit-2 slot check can run locally; the
in-page path needs a restored slot + a headless Chromium.
