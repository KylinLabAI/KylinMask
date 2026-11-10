# test/ — Centralized Cross-Language Conformance

The KylinMask contract: **same input → byte-identical masked output in every
language wrapper** (the C-FFI in `core/` is the only compute layer).

> **`js-lite` runs the same core.** The browser / Electron / mini-program
> `js-lite` wrapper is a WebAssembly binding: the Rust core is compiled to
> `lib/wasm/kylinmask_bg.wasm` and called directly — **no pure-JS fallback and
> no reimplementation** (see `wrappers/js-lite/README.md`). Byte-identical
> output is therefore structural, not a parity promise; `conformance.py
> --lang js-lite` still gates the WASM glue in CI.

## Layout

- `fixtures/cases.json` — the canonical fixture set. Golden outputs were seeded
  from the Rust core 1.0.0 (`Engine::default()` + the custom config embedded in
  the `custom_word_rule` case). Each case carries an optional `kind` (missing
  `kind` = `"mask"`); see "Case kinds" below.
- `runners/conformance.py` — orchestrator; asserts exact per-kind equality
  against `expected` for every requested language, printing explicit SKIP
  lines (with justification) for cases a wrapper's surface cannot perform.
- `runners/node_runner.mjs` — Node runner (ESM); prints per-case results as a
  JSON array.
- `runners/jslite_runner.mjs` — WASM `LiteEngine` runner; same output shape.

## Case kinds

| kind | case fields | contract | runner result |
|---|---|---|---|
| `mask` (default) | `input`, `expected` | `mask(input)` == expected, byte-identical | string |
| `batch` | `inputs`, `expected` (list) | `mask_batch(inputs)` == expected, elementwise | list |
| `stream` | `chunks`, `expected` | `push(chunk)` for each element then `finish()` concatenates to expected, byte-identical | string |
| `stats` | `inputs`, `expected` `{total, rules}` | mask each input in order on one engine; stats match the object exactly | `{total, rules}` |
| `json` | `config` (structured), `input`, `expected` | `mask_json(input)` == expected, byte-identical | string |
| `error` | `op` (`create` / `mask_json`), optional `config` / `config_raw` / `input`, `expected` `"code=<N>"` | the op must fail with that C-ABI `err` code | `"code=<N>"` |

Capability notes (a runner returns `null` → the orchestrator prints
`SKIP <case> (capability: <reason>)`; never a silent pass):

- `stream` / `stats` are absent from the Dart `MaskEngine` surface
  (`wrappers/dart/lib/src/ffi_engine.dart`) and from the js-lite
  wasm-bindgen export set.
- The numeric `err` code of the `error` kind is only reachable through the
  raw C-ABI. Python (ctypes), Dart (`FfiEngine.nativeLib`), C++ (`test.cpp`)
  and Go (cgo) read it directly; the Node NAPI addon, Kotlin (JNI) and Swift
  (module boundary) do not expose it and record a justified skip — the same
  ops' failure *behavior* is still asserted by those wrappers' own suites.

## Running

```bash
# Python wrapper (needs libkylinmask built: python3 scripts/build.py build; the
# loader finds build/<platform>/release/{libkylinmask.so|libkylinmask.dylib|
# kylinmask.dll} automatically — set KYLINMASK_LIB only to override)
python3 test/runners/conformance.py --lang python

# Node wrapper (needs the addon built first)
cd wrappers/node && npm install && npm run build && cd ../..
python3 test/runners/conformance.py --lang node

# js-lite (needs the wasm artifact built first)
cd wrappers/js-lite && npm install && npm run build:wasm && cd ../..
python3 test/runners/conformance.py --lang js-lite

# Dart (needs `dart pub get` in wrappers/dart first; the orchestrator
# forwards KYLINMASK_LIB to the runner, auto-detecting build/<platform>/...)
cd wrappers/dart && dart pub get && cd ../..
python3 test/runners/conformance.py --lang dart

# All four
python3 test/runners/conformance.py --lang python --lang node --lang js-lite --lang dart
```

The direct fixture consumers run through their own suites: Kotlin
`MaskEngineTest.fixtureCasesAreByteIdentical`, Swift
`KylinMaskTests.testFixtureCasesAreByteIdentical`, Go `conformance_test.go`,
C++ `test.cpp` (embedded copies with a keep-in-sync note — no JSON
dependency).

CI runs the conformance runners in the `bindings` job of
`.github/workflows/ci.yml`.

## Coverage (Rust core + 9 language wrappers)

| Language | Fixture-driven conformance | Where it runs |
|---|---|---|
| Rust | `python3 scripts/build.py test` (source of truth; runs `cargo test`) | `test` job |
| Python | `conformance.py --lang python` (all kinds) | `bindings` job |
| Node/TS | `conformance.py --lang node` (all kinds except `error` codes) | `bindings` job |
| Dart | `conformance.py --lang dart` (all kinds except `stream`/`stats`) | `bindings` job |
| JS-lite | `conformance.py --lang js-lite` (mask/batch/json) | `bindings` job |
| Java | via Kotlin module (Java sources are compiled into it) | `bindings` job (`gradle test`) |
| Kotlin | `MaskEngineTest.fixtureCasesAreByteIdentical` (all kinds except `error` codes) | `bindings` job (`gradle test`) |
| Swift | `KylinMaskTests.testFixtureCasesAreByteIdentical` (all kinds except `error` codes) | `bindings` job (`swift test`) |
| Go | `conformance_test.go` (all kinds) | `bindings` job (`go test`) |
| C++ | fixture cases embedded in `test.cpp` (all kinds) | `bindings` job |

## Adding a case family or a case

1. Add the case to `test/fixtures/cases.json` (seed the golden by running the
   Rust core, e.g. through the python wrapper; error codes come from the raw
   C-ABI `err` out-param).
2. Extend every consumer: the four `test/runners/` runners and the direct
   consumers (Kotlin / Swift / Go / C++). A wrapper that cannot perform a
   case must return/record an explicit, justified skip — never drop it
   silently.
3. Keep the C++ embedded copy in `test.cpp` in sync (same goldens).

## Adding a language

1. Create `test/runners/<lang>_runner.*` that reads `cases.json` and prints a
   JSON array of per-case results (same order, one per case; `null` where the
   wrapper surface cannot perform the case) on stdout.
2. Register it in `RUNNERS` (and `SKIP_REASONS`, if it has capability gaps)
   in `conformance.py`.
3. Wire it into the CI `bindings` job after that wrapper's build step.

   Alternatively, if the language's test suite already iterates
   `test/fixtures/cases.json` directly (Swift/Kotlin/Go) or embeds the cases
   with a sync note (C++), wire the suite itself into the `bindings` job —
   the conformance runners in `test/runners/` are only for languages without
   their own JSON parsing.
