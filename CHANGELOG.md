# Changelog

All notable changes to KylinMask are documented here. This project follows
semantic versioning (`MAJOR.MINOR.PATCH`).

## [Unreleased]

## [0.1.11] — 2027-01-02

### Changed (official release)
- **No product code change since `0.1.10`.** This official release ships the same
  product tree as `0.1.10`; every feature and fix listed below is included unchanged.
- Restored the source-repo release-tag contract: the source tag is now the bare
  annotated version `v0.1.11` (no product prefix); the `kylinmask-v<version>` tag is
  the KylinArtifacts store tag created automatically by `kyart publish` (TODO-022).
- Woodpecker release hub and GitHub SDK release asset selection now exclude macOS
  AppleDouble sidecar files (`._*`), so the ten spurious `default._*` assets from
  `v0.1.10` no longer appear.

## [0.1.10] — 2027-01-02

### Changed (official release)
- **No product code change since `0.1.9`.** This official release ships the same
  product tree as `0.1.6`–`0.1.9`; every feature and fix listed below is included
  unchanged. Changes since `0.1.9` are CI/build-script alignment and docs only.
- The `v0.1.7`, `v0.1.8` and `v0.1.9` pipelines reached no channel; `v0.1.10` is
  the next official release cut from the current `master`.

## [0.1.9] — 2026-12-16

### Changed (official release)
- **No code change since `0.1.8`.** This official release ships the same tree as
  `0.1.6`/`0.1.7`/`0.1.8`; every feature and fix listed below is included unchanged.
- The `v0.1.8` pipeline never produced a build (`build-native-apple` aborted before
  compiling), so that version was never published; the same tree ships as `0.1.9`.

## [0.1.8] — 2026-12-16

### Changed (official release)
- **No code change since `0.1.7`.** This official release ships the same tree as
  `0.1.6`/`0.1.7`; every feature and fix listed below is included unchanged.

## [0.1.7] — 2026-12-16

### Changed (official release)
- **No code change since `0.1.6`.** This official release ships the same tree as
  `0.1.6`; every feature and fix listed below is included unchanged.

## [0.1.6] — 2026-12-15

### Fixed (release — the version is re-cut after an interrupted publish)
- **No code change.** The `v0.1.5` pipeline published 16 of the 17 artifact-store
  packages and was terminated while the last one (`windows-x64`) was uploading, so that
  version exists in the store without a Windows slice and can never be completed —
  official versions are immutable. The same tree ships as `0.1.6`.
- The Gitee mirror fix from `0.1.5` travels with it: `target_commitish` on release
  creation, assets through `.../releases/{id}/attach_files`, and every Gitee call
  printing its HTTP status and body when it fails.

## [0.1.5] — 2026-12-14

### Fixed (release — the Gitee mirror stops failing silently)
- **The Gitee release step now sends `target_commitish`.** Gitee's `POST /releases`
  requires it (branch name or commit SHA) and answers `400 target_commitish is missing`
  without it — GitHub does not, so the omission looked harmless. The step now resolves
  the mirror tag's commit and passes it, and echoes it to the log.
- **Release assets are attached through `.../releases/{id}/attach_files`.** The previous
  upload targeted `.../releases/tags/{tag}/assets`, a GitHub-style path Gitee does not
  serve, so a release could be created and still carry zero files.
- **Gitee API failures print their HTTP status and body.** `curl -sf` produced no output
  on 4xx, so v0.1.4 aborted with an empty log after the store and the GitHub release had
  already landed. Every call is now checked explicitly, and an asset-less release fails
  the step instead of printing "published".

## [0.1.4] — 2026-12-14

### Fixed (release — store-mode E2E no longer depends on a throttled CDN)
- **The hub's store-mode E2E completes even when GitHub's asset CDN is throttled.** The
  cell pulls the 32 MB core slice through `gh`, and that transfer is rate-limited to
  ~10 KB/s (or stalls) from the runner for long stretches, so v0.1.1–v0.1.3 each blocked
  here *after* the version was already published. The step now tries the real pull twice
  under a 300-second bound, then seeds the store entry from the exact bytes this run
  published (the same file `kyart publish` uploaded, sha256 echoed to the log) and
  re-runs the identical cell.

## [0.1.3] — 2026-12-14

### Fixed (release — store-mode E2E hang)
- **The hub's store-mode E2E can no longer hang a published version.** Its `kyart pull`
  downloads the just-published asset through `gh`, which has no socket timeout: a dead
  TCP flow to the GitHub asset CDN left the step blocked for 35+ minutes *after* the
  version was already in the store, so the number could never reach a channel release.
  The check now runs under `timeout -k 10 900` with up to four attempts on a fresh
  connection.

### Changed (version)
- `v0.1.3` supersedes `v0.1.2` for channel delivery: `v0.1.2` reached the artifact store
  (17 assets) but its run stalled before the channel releases, and an official version is
  immutable once its store release exists.

## [0.1.2] — 2026-12-14

### Fixed (release — Gitee mirror)
- **The mirror step can create its annotated tag.** The linux agent runs as root with
  no global git identity, so `git tag -a` in the freshly cloned `<App>-SDK` mirror died
  with `Committer identity unknown` — after the artifact store and the GitHub release
  had already accepted the version, leaving `v0.1.1` half-delivered. The mirror repo now
  gets `user.name` / `user.email` right after the clone.

### Changed (version)
- `v0.1.2` supersedes `v0.1.1` for channel delivery: `v0.1.1` reached the artifact store
  (17 assets, store-mode E2E 36/36) and the GitHub release, but not the Gitee mirror, and
  an official version is immutable once its store release exists. The version is bumped
  across `Cargo.toml` / `Cargo.lock`, the `wrappers/*` manifests and every E2E-01 version
  expectation.

## [0.1.1] — 2026-12-14

### Fixed (release — hub asset upload)
- **The hub no longer hands a directory to `gh release create`.** Step 5 uploaded
  `build/dist/*`, which also matches `build/dist/slices/` (the staged per-slice
  input tree); `gh` read it as an asset and the whole call failed
  (`read build/dist/slices: is a directory`) *after* the store publish had
  already succeeded — a half-delivered release. Assets are now the regular files
  under `build/dist/` only, and an empty asset list fails the step loudly instead
  of minting an asset-free release.

### Changed (version)
- **Version bumped to 0.1.1** across `Cargo.toml` / `Cargo.lock` and the
  `wrappers/{rust,node,js-lite,dart}` manifests, so the official tag can advance
  past the immutable `v0.1.0` store release (see the 0.1.0 partial-delivery note
  below). The E2E-01 version expectation follows the build.

### Fixed (build — cross-target staging)
- **A cross build no longer overwrites its own core with the host library.**
  `scripts/local.py` `stage_module_bundle()` always copied `lib_path()` (the
  *host* core) into the target stage, so `scripts/build.py build --platform
  ios-sim-arm64,ios-sim-x64 --allow-cross` left both slices holding the host
  architecture; `package --platform ios-arm64` then failed in `lipo -create`
  (`rc=1`, "same architecture"), and `ios-arm64` / `darwin-x64` were poisoned
  the same way on an arm64 runner. Each target now stages from its own
  `build/<slug>/release/stage/lib/` slice (the host keeps `lib_path()`), and a
  cross build no longer writes the host wrapper-package copies.

### Fixed (E2E sample smoke)
- **Source-only samples get the core from an app-owned bundle.** Since native
  modules are resolved from bundles only, a `dart run` sample (no compiled
  binary) had no channel left: `scripts/e2e.py` now stages the build slice into
  `samples/<sample>/native/`, and the E2E-03 "missing core must hard-fail"
  check parks that bundle (and the `../lib/<slug>/` sibling) for its run, so
  the case still proves a fail-closed load instead of silently passing.

### Changed (native module lifecycle)
- **Native modules are now resolved from app-owned bundles only.** A committed
  module contract (`configs/module-contract.json`) drives build staging, wrapper
  packaging and verification. Dev/test/E2E no longer set `KYLINMASK_LIB`,
  `KYLINMASK_LIB_DIR`, `PYTHON_KYLINMASK_LIB`, `LD_LIBRARY_PATH` or
  `DYLD_LIBRARY_PATH`; compiled consumers use an executable-relative loader path
  and Windows DLLs are co-located with the executable. Missing modules fail
  closed with the module name and expected bundle path.

### Changed (BREAKING — C-ABI v2)
- **Inputs are now UTF-8 + explicit byte length.** `kylinmask_create`,
  `kylinmask_mask_text`, `kylinmask_mask_json` and `kylinmask_mask_batch` take a
  `(data, len)` pair instead of NUL-terminated strings. NUL bytes inside the
  input are no longer treated as terminators (arch spec §2.2). `mask_batch`
  requires the `lens` array (byte length per element); a NULL `lens` with a
  non-zero count is rejected with `INVALID_ARG` — the legacy
  NUL-termination fallback was removed.
- **Structured `mask_json` no longer silently echoes input.** A NULL return now
  unambiguously means "unsupported (no structured config) or invalid JSON" — it
  is never the input passed through (arch spec §2.2, last-error contract).

### Changed (build system — single artifact root)
- **One artifact root.** Every build output now lands in `build/`; a repo-root
  `target/` is a forbidden second artifact root, so `/target/` was removed from
  `.gitignore` (deleted, not ignored). Cargo output is redirected with
  `CARGO_TARGET_DIR` — `build/<platform>` for the host, `build/wasm32` for the
  js-lite wasm build.
- **Delivery root moved** from `dist/packages/` to
  `build/<platform>/<config>/stage/`, with release assets staged in `build/dist/`.
- `scripts/build.py package --platform` now accepts a comma-separated list (one
  CI matrix row), and `package --lang` is validated against the binding
  languages that actually ship an asset.
- Generated wasm glue (`wrappers/js-lite/lib/wasm/`) is no longer committed: it
  is regenerated by `node scripts/build-wasm.mjs` before every `npm pack`.

### Added
- **Error codes + `kylinmask_last_error()`.** Every fallible function gained a
  nullable `int32_t* err` out-parameter carrying a `KylinMaskErrorCode`, and a
  thread-local last-error message is now retrievable via `kylinmask_last_error()`
  — wrappers surface detailed failure reasons instead of a bare NULL (arch spec
  §2.2). Every language wrapper was updated to the new signatures.
- `wrappers/python/README.md`: the Python wrapper had no README (unlike the
  other wrappers); it now documents install, bundle-relative core lookup and
  `mask_json`.
- **Go SDK**: `Engine.MaskJson()` — structured (key-based) JSON masking, bound to
  the `kylinmask_mask_json` FFI. Returns `(string, error)`; the error is non-nil
  when the engine has no structured config or the input is not valid JSON.
- **Node SDK**: `Engine.maskJson()` — same contract, surfaced through the NAPI
  addon and the TypeScript API; throws on the unsupported / invalid-JSON cases.

### Fixed
- **Python SDK**: `Engine.mask_json()` (structured, key-based JSON masking) was
  missing even though the feature was advertised for every language SDK. It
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

## Pre-release history (0.1.0-rc line, consolidated)

The project was developed under provisional `1.x` version numbers that were
**never tagged**. Before any consumer release the version line was reset to
`0.1.0` — the single source of truth is the `[workspace.package] version` in
`Cargo.toml`, and the repo's pre-release tags are `v0.1.0-rc1` … `v0.1.0-rc4`
(2026-09-24 → 2026-10-02). The dated notes below are the consolidated history
of that development line, kept under their provisional numbers for reference.

### 1.2.0-era — 2026-09-02

#### Added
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

#### Changed
- Consumers should pin the released version: language wrappers now carry
  matching `1.2.0` versions (Node `@kylinlab/kylinmask`, Python, Dart,
  JS-lite `@kylinlab/kylinmask-lite`); Go/Java/Swift/Kotlin report the core
  version via `kylinmask_version()`.

### 1.1.0-era — 2026-09-01

#### Changed
- **Repo structure realignment (path-level breaking):** `sdks/` renamed to
  `wrappers/` to match the KylinLab repo skeleton. Consumers pinning this repo
  via git dependencies or build scripts that reference `sdks/...` paths must
  update to `wrappers/...`.
- Added `dist/` as the single distribution root — `scripts/package.sh`
  (bash) / `scripts/package.ps1` (PowerShell) stage the shared/static libraries
  and the public C header into `dist/packages/{lib,include}`; no build
  artifacts in source dirs.

#### Added
- Centralized cross-language conformance suite under `test/`
  (`fixtures/cases.json` golden fixtures + per-language runners
  `runners/conformance.py` orchestrator, `runners/node_runner.mjs`), wired into
  the CI `bindings` job; `test/README.md` documents how to add a language.
- Runnable examples under `examples/`: `core_only_rust/` (path dependency on
  the core crate) and `cpp_with_core/` (links the prebuilt `dist/packages/`
  artifacts), each with build prerequisites and verified in CI.

### 1.0.0-era — 2026-09-01

#### Added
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
