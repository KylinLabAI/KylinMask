# test/ — Centralized Cross-Language Conformance

The KylinMask contract: **same input → byte-identical masked output in every
language wrapper** (the C-FFI in `core/` is the only compute layer).

> **Documented exception — `js-lite` (pure-JS fallback).** The browser /
> Electron / mini-program `js-lite` wrapper is a *deliberately sanctioned*
> pure-JS reimplementation of the masking rules (see
> `wrappers/js-lite/README.md`). This is the one accepted relaxation of the
> "compute only in core" rule, permitted because those renderer-only surfaces
> cannot load a native library. It is **not off-contract**: its output MUST stay
> byte-identical to the golden fixtures, and `conformance.py --lang js-lite` is a
> hard CI gate alongside the native wrappers. The strict path (js-lite = WASM
> compiled from `core/`) is tracked as a future task; until then the JS port is
> the sanctioned fallback and any parity drift fails the build.
> (References: `KylinLab.OPC.Engineering/KylinMask/kylinmask-desensitization-migration-plan.md` §2, and the architecture refactor plan `kylinmask-sdk-architecture-refactor-plan.md` Phase B.)

## Layout

- `fixtures/cases.json` — the canonical fixture set. Golden outputs were seeded
  from the Rust core 1.0.0 (`Engine::default()` + the custom config embedded in
  the `custom_word_rule` case). Each case: `name`, optional `config` (engine
  JSON config; omit for built-in default rules), `input`, `expected`.
- `runners/conformance.py` — orchestrator; asserts exact string equality
  against `expected` for every requested language.
- `runners/node_runner.mjs` — Node runner (ESM); prints masked outputs as a
  JSON array.

## Running

```bash
# Python wrapper (needs libkylinmask built: python3 scripts/build.py build; the
# loader finds build/<platform>/release/{libkylinmask.so|libkylinmask.dylib|
# kylinmask.dll} automatically — set KYLINMASK_LIB only to override)
python3 test/runners/conformance.py --lang python

# Node wrapper (needs the addon built first)
cd wrappers/node && npm install && npm run build && cd ../..
python3 test/runners/conformance.py --lang node

# Both
python3 test/runners/conformance.py --lang python --lang node
```

CI runs the conformance runners in the `bindings` job of
`.github/workflows/ci.yml`.

## Coverage (Rust core + 9 language wrappers)

The table below lists 10 rows: the Rust core (source of truth) plus the 9
language wrappers. `conformance.py` currently drives the text `mask()` path
only; structured (`mask_json`) cases live in each SDK's own test suite (C++ /
Swift / Java / Kotlin / Dart / js-lite / Python / Go / Node).

| Language | Fixture-driven conformance | Where it runs |
|---|---|---|
| Rust | `python3 scripts/build.py test` (source of truth; runs `cargo test`) | `test` job |
| Python | `conformance.py --lang python` | `bindings` job |
| Node/TS | `conformance.py --lang node` | `bindings` job |
| Dart | `conformance.py --lang dart` + `dart test` | `bindings` job |
| JS-lite | `conformance.py --lang js-lite` + `node --test` | `bindings` job |
| Java | via Kotlin module (Java sources are compiled into it) | `bindings` job (`gradle test`) |
| Kotlin | `MaskEngineTest.fixtureCasesAreByteIdentical` | `bindings` job (`gradle test`) |
| Swift | `KylinMaskTests.testFixtureCasesAreByteIdentical` | `bindings` job (`swift test`) |
| Go | `conformance_test.go` (encoding/json) | `bindings` job (`go test`) |
| C++ | fixture cases embedded in `test.cpp` (no JSON dep) | `bindings` job |

## Adding a language

1. Create `test/runners/<lang>_runner.*` that reads `cases.json` and prints a
   JSON array of masked outputs (same order, one per case) on stdout.
2. Register it in `RUNNERS` in `conformance.py`.
3. Wire it into the CI `bindings` job after that wrapper's build step.

   Alternatively, if the language's test suite already iterates
   `test/fixtures/cases.json` directly (Swift/Kotlin/Go) or embeds the cases
   with a sync note (C++), wire the suite itself into the `bindings` job —
   the conformance runners in `test/runners/` are only for languages without
   their own JSON parsing.
