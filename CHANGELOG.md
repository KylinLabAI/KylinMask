# Changelog

All notable changes to KylinMask are documented here. This project follows
semantic versioning (`MAJOR.MINOR.PATCH`).

## [Unreleased]

### Changed (BREAKING — C-ABI v2)
- **Inputs are now UTF-8 + explicit byte length.** `kylinmask_create`,
  `kylinmask_mask_text`, `kylinmask_mask_json` and `kylinmask_mask_batch` take a
  `(data, len)` pair instead of NUL-terminated strings. NUL bytes inside the
  input are no longer treated as terminators (arch spec §2.2). `mask_batch`
  additionally accepts a nullable `lens` array (NULL → treat each element as a
  NUL-terminated C string, preserving the old behavior).
- **Structured `mask_json` no longer silently echoes input.** A NULL return now
  unambiguously means "unsupported (no structured config) or invalid JSON" — it
  is never the input passed through (arch spec §2.2, last-error contract).

### Added
- **Error codes + `kylinmask_last_error()`.** Every fallible function gained a
  nullable `int32_t* err` out-parameter carrying a `KylinMaskErrorCode`, and a
  thread-local last-error message is now retrievable via `kylinmask_last_error()`
  — wrappers surface detailed failure reasons instead of a bare NULL (arch spec
  §2.2). All 9 language wrappers were updated to the new signatures.
- `wrappers/python/README.md`: the Python wrapper had no README (unlike the
  other wrappers); it now documents install, `KYLINMASK_LIB` lookup and
  `mask_json`.
- **Go SDK**: `Engine.MaskJson()` — structured (key-based) JSON masking, bound to
  the `kylinmask_mask_json` FFI. Returns `(string, error)`; the error is non-nil
  when the engine has no structured config or the input is not valid JSON.
- **Node SDK**: `Engine.maskJson()` — same contract, surfaced through the NAPI
  addon and the TypeScript API; throws on the unsupported / invalid-JSON cases.

### Fixed
- **Python SDK**: `Engine.mask_json()` (structured, key-based JSON masking) was
  missing even though 1.2.0 advertised the feature for every language SDK. It
  now binds `kylinmask_mask_json` and raises `RuntimeError` when the engine has
  no structured config or the input is not valid JSON — same contract as the
  C++/Swift/Java/Kotlin/Dart/js-lite wrappers.
- **Go SDK**: `Engine.ptr` / `Stream.ptr` were declared as value types
  (`C.KylinMaskEngine` / `C.KylinMaskStream`) but the FFI returns pointers, so
  `MaskJson` never compiled under cgo (there is no `go.mod`, so CI skipped it).
  Both handles are now pointers — also required for `Mask` / `MaskBatch` /
  `Stream` / `Stats` to build.

### Removed
- **Dart pure-Dart fallback engine.** Dart is now `dart:ffi`-only; when
  `libkylinmask` cannot be loaded it is a hard `StateError` (no silent pure-Dart
  engine). Output remains byte-identical to the fixtures.
- **JS-lite pure-JS fallback engine.** JS-lite is now a WebAssembly binding over
  the Rust core (no JS reimplementation); the browser / Electron / mini-program
  path runs the same `Engine` as every other SDK.

## [1.2.0] — 2026-09-02

### Added
- **Structured (key-based) masking** in the core: recursive JSON walk with a
  case-insensitive key deny-list, whole-value mask (`***`) and depth caps;
  exposed via FFI (`kylinmask_mask_json`) and every language SDK. Output is
  re-serialized with recursively sorted keys — byte-identical across languages.
- **New built-in content rules**: `github_token`, `git_sha` (hex 40/64),
  `url_credentials`, `api_key` assignment.
- **Profiles** under `configs/profiles/`: `logger-v1` (logger deny-list +
  content rules) and `lite` (phone/idcard/email only).
- **Swift SDK** (`wrappers/swift`): SPM package over C-FFI (`CKylinMask`).
- **Kotlin facade SDK** (`wrappers/kotlin`): thin facade over the Java/JNA
  binding; Java gains `maskJson`/`destroy`.
- **Dart SDK** (`wrappers/dart`): `dart:ffi` binding with an automatic
  pure-Dart fallback engine (structured + PII subset) for platforms without
  the native library.
- **JS-lite fallback engine** (`wrappers/js-lite`): zero-dependency pure-JS
  ESM engine for browsers, Electron renderers and WeChat miniprograms
  (no lookbehind regexes).
- **9-language canonical-fixture conformance in CI**: the `bindings` job now
  runs byte-identity checks against `test/fixtures/cases.json` for
  Rust/Python/Node/Dart/JS-lite/Java/Kotlin/Swift/Go/C++ — via the
  `conformance.py` orchestrator or each language's native suite
  (`test/README.md` has the coverage table).

### Changed
- Consumers should pin the released version: language wrappers now carry
  matching `1.2.0` versions (Node `@kylinlab/kylinmask`, Python, Dart,
  JS-lite `@kylinlab/kylinmask-lite`); Go/Java/Swift/Kotlin report the core
  version via `kylinmask_version()`.

## [1.1.0] — 2026-09-01

### Changed
- **Repo structure realignment (path-level breaking):** `sdks/` renamed to
  `wrappers/` to match the KylinLab repo skeleton. Consumers pinning this repo
  via git dependencies or build scripts that reference `sdks/...` paths must
  update to `wrappers/...`.
- Added `dist/` as the single distribution root — `scripts/package.sh`
  (bash) / `scripts/package.ps1` (PowerShell) stage the shared/static libraries
  and the public C header into `dist/packages/{lib,include}`; no build
  artifacts in source dirs.

### Added
- Centralized cross-language conformance suite under `test/`
  (`fixtures/cases.json` golden fixtures + per-language runners
  `runners/conformance.py` orchestrator, `runners/node_runner.mjs`), wired into
  the CI `bindings` job; `test/README.md` documents how to add a language.
- Runnable examples under `examples/`: `core_only_rust/` (path dependency on
  the core crate) and `cpp_with_core/` (links the prebuilt `dist/packages/`
  artifacts), each with build prerequisites and verified in CI.

## [1.0.0] — 2026-09-01

### Added
- Initial production release of the KylinMask text-masking SDK engine.
- Rust core engine with SIMD-accelerated single-pass scanning, precompiled
  rule pool, thread-local buffer pool (lock-free hot path), and chunked
  streaming masker with overlap-carry for cross-chunk matches.
- Stable C-FFI surface (`libkylinmask`) exporting 14 functions covering
  create/destroy, single & batch masking, streaming, and hit statistics.
- Built-in rules: phone, id-card, email, bank-card, IP (enabled) plus
  name/address (opt-in). JSON-configurable custom rules with hot-reload.
- Official multi-language SDKs: Rust (native), C++ (RAII header), Python
  (ctypes), Node-TS (NAPI addon) — all verified by smoke tests; Go (cgo) and
  Java (JNA) source-complete with build instructions.
- CI pipeline (`ci.yml`): fmt/clippy gate, 3-OS test matrix, shared-lib build
  and language-binding smoke tests. Release pipeline (`release.yml`): tag `v*`
  → cross-platform lib build → GitHub Release with artifacts → optional Gitee
  mirror. `cleanup.yml` removes stale prereleases after a publish.
