# test/ — Suite Map (canonical peer-suite layout)

The KylinMask contract: **same input → byte-identical masked output in every
language wrapper** (the C-FFI in `core/` is the only compute layer).

Every test in the repository belongs to exactly one named suite below. Each
suite has ONE documented command, and every command goes through the single
build entry `scripts/build.py` (CI calls only the build entry). Suites that a
host cannot run are reported as explicit, counted skips with a justification —
never a silent pass. Justified deviations from the canonical `test/<suite>/`
physical layout are listed in the suite rows (language-idiomatic toolchain
homes stay put; moving them would break the toolchain).

> **`js-lite` runs the same core.** The browser / Electron / mini-program
> `js-lite` wrapper is a WebAssembly binding: the Rust core is compiled to
> `lib/wasm/kylinmask_bg.wasm` and called directly — **no pure-JS fallback and
> no reimplementation** (see `wrappers/js-lite/README.md`). Byte-identical
> output is therefore structural, not a parity promise; the conformance gate
> still asserts the WASM glue.

## Layout

```
test/
├── README.md         ← this suite map (the organizing document)
├── unit/             ← unit suite manifest (tests live in toolchain homes —
│                        see the deviation column)
├── integration/      ← integration suite: wrapper↔core tests that are not
│                        ecosystem-bound live here as standalone files
│                        (includes e2e/ — the in-repo harness case manifest)
├── e2e/              ← consumer-side E2E suite on PUBLISHED artifacts:
│                        kylinartifacts decl + lock, shared case set, goldens,
│                        and the 11-app consumer matrix under apps/
├── fixtures/         ← shared fixture set (cases.json — source of truth)
└── tools/            ← shared runners + helpers for the conformance gate
    ├── conformance.py      — the single offline conformance orchestrator
    ├── node_runner.mjs     — Node per-case runner
    └── jslite_runner.mjs   — WASM js-lite per-case runner
```

## Suite map

| Suite | What belongs there | One command (via the build entry) | Coverage | Required platform / device | Justified deviations & omissions |
|---|---|---|---|---|---|
| unit | per-crate unit tests: Rust core `#[cfg(test)]` modules, per-wrapper in-crate unit tests | `python3 scripts/build.py test --lang <l>` (each language's own unit tests run through its `test` phase) | every language entry point | host toolchains per language | Rust unit tests stay in-crate (`core/src`, `#[cfg(test)]` private access); go tests stay in-package (module layout); JVM tests in `src/test` (gradle); Swift in `Tests/` (SPM); Node/Dart/js-lite in their package trees (npm/dart toolchains). Moving any of these breaks the toolchain. Toolchain-portable Python units that need no built library are the exception and live in `test/unit/` as standalone files — `test_build_env.py` (build-env contract), `test_build_script_contract.py` (generated build-script contract stamp, command surface and signing gate), `test_module_contract.py` (module-location ban), `test_e2e_dependency_gate.py` (consumer E2E dependency gate) and `test_e2e_sample_bundle.py` (source-only sample native bundle), run with `python3 test/unit/test_build_env.py`, `python3 test/unit/test_build_script_contract.py`, `python3 test/unit/test_module_contract.py`, `python3 test/unit/test_e2e_dependency_gate.py` and `python3 test/unit/test_e2e_sample_bundle.py`; they are pure-Python checks, so no language cell's `test` phase runs them. |
| integration | wrapper↔core behaviour through the real library, plus the **cross-language conformance gate** | `python3 scripts/build.py test` (runs every language's integration suite, then the conformance gate below) | all 11 public language entry points | host toolchains; `arkts` needs an OHOS device/emulator | Rust integration tests stay in `core/tests/` + `wrappers/rust/tests/` (cargo convention); go/kotlin/swift/java suites stay in their modules. Standalone scripts live here: `integration/python/test_kylinmask.py`, `integration/cpp/test.cpp`. |
| conformance (part of integration) | the byte-identical golden gate over `fixtures/cases.json` — one orchestrator covers all 11 public entry points | `python3 test/tools/conformance.py --lang <l>...` (also invoked by `build.py test`) | all 11 public language entry points | per-case runners: host toolchains. `arkts`: OHOS device + DevEco tools (hvigorw/hdc) | per-case runners exist for python/node/dart/js-lite/go/rust. Suite-backed entries (cpp/java/kotlin/swift) enforce the same fixtures inside their own suites (embedded copies for cpp/java — no JSON dependency; direct fixture reads for kotlin/swift). `arkts` has no host runner (aarch64-ohos NAPI bridge): without a device the orchestrator reports an explicit counted SKIP. |
| e2e (integration harness) | app-level E2E: the in-repo harness drives the sample apps against the case manifest `integration/e2e/cases.json`. Development/integration evidence only — its samples link local wrapper sources and the staged build tree, so it is never cited as release evidence | `python3 scripts/build.py test --platform <p> --lang <l> [--e2e-args="<extras>"]` (desktop cells also run as sample smoke inside `build.py test`; mobile platforms dispatch to the instrumented suites) | sample apps per language/platform pairing | per-pairing: desktop hosts; android-arm64 / ios-arm64 / ohos-arm64 need a device/emulator + platform toolchain | the harness itself (`scripts/e2e.py`, `samples/`) stays outside `test/` — it is build tooling owned by the build entry; the case manifest lives at `integration/e2e/cases.json`. |
| e2e (consumer suite) | the consumer-side E2E layer: 11 independent consumer apps resolve the SDK only through the published KylinArtifacts bytes (`test/e2e/kylinartifacts.json` + committed lock), run the shared case set `test/e2e/cases/v1.json` and are compared byte-identically against `test/e2e/golden/v1.json` | build: `python3 scripts/build.py build --e2e [--platform <slug>] [--app <name>]` (deps + compile, never run); run + gate: `python3 scripts/build.py test --e2e [--platform <slug>] [--app <name>] [--version <pin>] [--strict]` | all 11 public language entry points × 6 platforms (see `test/e2e/README.md`) | desktop cells on macOS/Windows/Linux hosts; iOS Simulator, arm64 Android Emulator, OHOS device for the mobile cells; KylinArtifacts access for `kyart install --frozen` | runs after a candidate `-rcN` publish (the sanctioned online exception to the offline `test` gate). `--version` must match the committed pin (lock authoritative; auto-latest forbidden). Cells a host cannot run are explicit counted skips with a justification (`--strict` fails them). The arkts wrapper slot is not yet published; that cell skips until it ships. |
| performance | none yet | — | — | — | justified omission: no committed performance contract yet; add a `performance/` peer suite when one lands. |

## Conformance gate (test/tools/conformance.py)

Loads `fixtures/cases.json` and asserts exact per-kind equality for every
requested language. ONE orchestrator drives EVERY public language entry point
(11 total), so the offline gate has a single home and one summary line.

Runner classes:

- **Per-case runners** (emit one JSON array of per-case outputs; each case is
  compared here): `python` (ctypes import), `node` (`tools/node_runner.mjs`),
  `dart` (`wrappers/dart/tool/conformance_runner.dart`), `js-lite`
  (`tools/jslite_runner.mjs`), `go` (`wrappers/go/tool/conformance_runner`,
  `go run -tags kylinmask_conformance`), `rust`
  (`wrappers/rust/examples/conformance.rs`, `cargo run --example`).
- **Suite-backed entries** (the byte-identical comparison happens inside the
  language's own suite against the same fixture set; the orchestrator folds
  the suite result into the same gate): `cpp` (compiles + runs
  `test/integration/cpp/test.cpp` — embedded fixture copies, no JSON
  dependency), `java` (`gradle test` — `FixtureConformanceTest`, embedded
  copies), `kotlin` (`gradle test` — reads `test/fixtures/cases.json`),
  `swift` (`swift test` — reads `test/fixtures/cases.json`).
- **Device-backed**: `arkts` — the OHOS NAPI bridge is an aarch64-ohos module,
  so there is no host runner. With DevEco tools and an attached target the
  orchestrator delegates to the on-device hypium fixture suite
  (`sampleOhosArkTsTest` ohosTest `FixtureConformance.test.ets`, rawfile copy
  staged by the e2e runner); without one it prints an explicit counted SKIP.

Exit code 0 = no failures (skips are allowed and reported).

```bash
# per-case runners
python3 test/tools/conformance.py --lang python --lang node --lang dart \
    --lang js-lite --lang go --lang rust

# suite-backed entries (gradle/swift/g++ toolchains required)
python3 test/tools/conformance.py --lang cpp --lang java --lang kotlin --lang swift

# device-backed (OHOS device + DevEco tools required; explicit SKIP otherwise)
python3 test/tools/conformance.py --lang arkts
```

Build prerequisites per runner are the same as the language's `build` phase
(`python3 scripts/build.py build --lang <l>`); `conformance.py` resolves the
staged library and toolchain env through `scripts/local.py` — the single
build-entry helper — so there is exactly one compiler/env implementation.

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
  raw C-ABI. Python (ctypes), Dart (`FfiEngine.nativeLib`), Go (cgo), Rust
  (`Error::code`), C++/Java (raw `Lib`/direct linkage) read it directly; the
  Node NAPI addon, Kotlin (JNI) and Swift (module boundary) do not expose it
  and record a justified skip — the same ops' failure *behavior* is still
  asserted by those wrappers' own suites; the ArkTS on-device suite verifies
  the op throws and records the gap as a skipped detail.

## Coverage (Rust core + 10 language wrappers + js-lite surface)

| Language | Fixture-driven conformance | Where it runs |
|---|---|---|
| Rust | `conformance.py --lang rust` (`cargo run --example conformance`); source of truth stays `cargo test` | `bindings` job |
| C++ | suite-backed: `conformance.py --lang cpp` → `test/integration/cpp/test.cpp` (all kinds) | `bindings` job |
| Python | `conformance.py --lang python` (all kinds) | `bindings` job |
| Go | `conformance.py --lang go` (all kinds) | `bindings` job |
| Swift | suite-backed: `conformance.py --lang swift` → `swift test` (all kinds except `error` codes) | `bindings` job |
| Dart | `conformance.py --lang dart` (all kinds except `stream`/`stats`) | `bindings` job |
| Node/TS | `conformance.py --lang node` (all kinds except `error` codes) | `bindings` job |
| JS-lite | `conformance.py --lang js-lite` (mask/batch/json) | `bindings` job |
| Java | suite-backed: `conformance.py --lang java` → `FixtureConformanceTest` (all kinds) | `bindings` job |
| Kotlin | suite-backed: `conformance.py --lang kotlin` → `MaskEngineTest` (all kinds except `error` codes) | `bindings` job |
| ArkTS (OHOS) | device-backed: `conformance.py --lang arkts` → on-device hypium fixture suite (all kinds except `error` codes) | OHOS device/emulator runs |

CI runs the gate through the build entry in the `bindings` job of
`.github/workflows/ci.yml` (`scripts/build.py test` → conformance for the
per-case languages; suite-backed languages through their `test` phases).

## Adding a case family or a case

1. Add the case to `test/fixtures/cases.json` (seed the golden by running the
   Rust core, e.g. through the python wrapper; error codes come from the raw
   C-ABI `err` out-param).
2. Extend every consumer: the per-case runners in `test/tools/` + the wrapper
   runner programs (dart/go/rust), the suite-backed suites (cpp/java embedded
   copies — regenerate them; kotlin/swift read the file), and the on-device
   arkts rawfile copy is re-staged automatically by the e2e runner.
3. A wrapper that cannot perform a case must return/record an explicit,
   justified skip — never drop it silently (runner: `null` +
   `SKIP_REASONS`; suite: recorded skip detail).

## Adding a language

1. Prefer a **per-case runner**: create `test/tools/<lang>_runner.*` (or a
   runner program inside the wrapper's ecosystem, like the dart/go/rust ones)
   that reads `cases.json` and prints a JSON array of per-case results (same
   order, one per case; `null` where the wrapper surface cannot perform the
   case) on stdout. Register it in `RUNNERS` (and `SKIP_REASONS`, if it has
   capability gaps) in `conformance.py`, and add the language to the
   conformance list in `scripts/local.py`.
2. If the surface has no JSON dependency and the toolchain makes a runner
   impractical (C++ today), keep the cases as **embedded copies** inside the
   wrapper's suite with a keep-in-sync note and register the language in
   `SUITE_RUNNERS` instead — the gate folds the suite result in.
3. If the surface only runs on a device (arkts today), register a
   device-backed entry in `SUITE_RUNNERS` that probes the device and either
   delegates to the on-device suite or reports an explicit counted SKIP.
