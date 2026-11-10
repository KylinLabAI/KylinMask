# sampleMacNodeTest — consumer E2E app (cell P2, darwin, Node/TypeScript ts-any)

Standalone consumer project: the SDK comes **only** from the published npm
package `@kylinlab/kylinmask` (a `file:` dependency on the kyart-restored
`test/e2e/vendor/kylinmask/ts`). It never touches the repo's `core/`,
`wrappers/` or `build/` trees. Expected values are the fixed literals of the
shared case set (`--cases`); nothing is recomputed. `binding = "napi"`.

## Run

```bash
npm install --no-audit --no-fund
VENDOR_DIR=$PWD/../../vendor/kylinmask \
  node main.mjs --cases ../../cases/v1.json --out <out>/sampleMacNodeTest.json \
  --report <out>/sampleMacNodeTest.env.json

# negative mode (C08 no-fallback):
... node main.mjs ... --negative-missing-lib
```

`VENDOR_DIR` is set by the suite runner; main.mjs falls back to the suite
layout when run by hand. Exit codes: 0 all cases ok · 1 functional failure ·
2 environment/setup failure.

## Case mapping (published API)

- C01 `version()` + a fresh default `Engine` + empty `last_error`
- C02/C03 `Engine.mask` (fixed UTF-8 inputs)
- C04 `Engine.maskBatch` joined with U+001F
- C05 `Engine.maskJson` on a default engine → must throw, leave a non-empty
  `last_error` (via the addon's `lastError`, reached through the package's own
  require base because `dist/index.js` does not re-export it) and the engine
  must still mask afterwards. The published napi wrapper does not expose the
  numeric FFI code, so the documented code from the case set (`5`) is recorded
  once the failure contract holds.
- C06 100× `new Engine()` → `mask` (the published addon has no explicit
  destroy; `EngineWrap` releases the handle in its GC finalizer).
- C08 `--negative-missing-lib`: the binding's library resolution is a
  `require()` of the native addon; pointing it at
  `<vendor>/lib/<platform>/does-not-exist.dylib` must hard-fail (require has
  no fallback). The SDK import gate runs first, so a broken environment fails
  as exit 2 — the same order as the Rust app.

## Known upstream findings (as observed on darwin-x64, node v22.22.2, offline)

1. **`npm install` fails (exit 1).** The published ts-any slot carries
   `"install": "node-gyp rebuild"` + `"gypfile": true`, but the bundled
   `node_modules/node-gyp` (v10.3.1) is incomplete — `node-gyp/lib/log.js`
   requires `proc-log`, which is not in the store's bundled node_modules — so
   the install lifecycle crashes with `MODULE_NOT_FOUND` before building.
2. **The prebuilt addon cannot load (app exits 2 with native_loaded=false).**
   `build/Release/kylinmask.node` is shipped, but it dyld-links the core at
   the CI build host's absolute path
   (`/private/var/folders/.../woodpecker-local-.../libkylinmask.dylib`), which
   exists on no consumer host (`otool -L` confirms). This is a genuine
   upstream packaging defect (install name should be `@rpath`-relative), not
   an app bug.

Both must be fixed upstream before this cell can go green; until then exit 2
with the messages above is the correct, evidence-carrying cell outcome.
