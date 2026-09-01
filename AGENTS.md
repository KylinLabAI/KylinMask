# AGENTS.md — KylinMask SDK

Behavioral guidelines and repo instructions for AI agents working in this repo.

## BLOCKING REQUIREMENT — READ THIS FIRST

Before doing any work, your FIRST action MUST be to read [README.md](README.md)
and [docs/references.md](docs/references.md). The engineering & production docs
are symlinked from the centralized `kylin_app` doc repo
(`kylin_app/draft/KylinMask/docs/{engineering,production}`); edit those
canonical files, not copies. Do not skip this step.

## Behavioral Guidelines

> Adapted from Karpathy's CLAUDE.md template (Think / Simplicity / Surgical / Goal-Driven).

### 1. Think Before Coding
- State assumptions explicitly; if uncertain, ask. Surface tradeoffs — don't pick silently.
- If a simpler approach exists, say so. Stop and name what's confusing when unclear.

### 2. Simplicity First
- Minimum code that solves the problem. No speculative features or abstractions.
- If 200 lines could be 50, rewrite it.

### 3. Surgical Changes
- Touch only what the request requires. Match existing Rust style.
- Remove only imports/code your change made unused.

### 4. Goal-Driven Execution
- Define verifiable success criteria; loop until tests are green.

## Core Modules

The SDK is a single Rust core (`kylinmask` crate) + a flat set of language
wrappers. Module ownership (see `core_module_design.md` for contracts):

- `core/src/rules.rs` — rule model + combined-regex compilation (`CompiledRules`).
- `core/src/engine.rs` — `Engine` / `Masker`: single + batch masking.
- `core/src/stream.rs` — `StreamMasker`: chunked streaming with overlap window.
- `core/src/mask.rs` — `MaskStrategy` execution (keep_first/last, mask_char, …).
- `core/src/ffi.rs` — C-ABI surface (`libkylinmask`): `kylinmask_*` functions, error codes.
- `core/src/config.rs` — JSON `Config` load + hot-reload.
- `wrappers/<lang>/` — thin glue only; **no compute** in any wrapper.

## Skeleton Rules

- **One compute layer.** All masking logic lives in `core/`. Wrappers are glue.
- **Stable C-FFI.** The C ABI in `core/src/ffi.rs` is the contract; wrapper output must be byte-identical across languages for the same input — enforced by the centralized conformance suite in `test/` (`fixtures/cases.json` + `runners/`).
- **No network, no telemetry.** The core never calls out; no PII leaves the process.
- **No hardcoded secrets.** Config/keys are never embedded.
- **Tests are a gate.** Every acceptance criterion has a test. `cargo test` (unit + integration + FFI + doctest) and per-SDK smoke tests must be green.
- **Docs are canonical in `kylin_app`.** `docs/engineering` and `docs/production` are symlinks — do not commit resolved copies.
- **Keep the brief's scope.** SDK only; no GUI, no productized compliance reporting in this repo.

## Editing Rules

- Match existing Rust style; surgical changes only.
- Update canonical docs in `kylin_app/draft/KylinMask/docs/` when behavior changes.
- Do not modify generated `wrappers/node/build/` artifacts by hand.

## Quality Bar

- `cargo test --release` green (unit + integration + FFI + doctest).
- Per-SDK smoke tests green: `python3 wrappers/python/test_kylinmask.py`, `go test ./wrappers/go/kylinmask`, `node wrappers/node/test/kylinmask.test.js` (after `npm run build`).
- Cross-language conformance green: `python3 test/runners/conformance.py --lang python --lang node` (see `test/README.md`).
- `cargo clippy` clean; `cargo fmt --check` passes.
- No compute leaks into a wrapper; FFI output byte-identical across languages.

## Runtime & Temp Files (MANDATORY)

All runtime-generated artifacts (debug logs, screenshots, Playwright profiles,
cloned working copies, build scratch) MUST go to the system temp folder, never
into the repo tree:

- macOS/Linux: `$TMPDIR` (fallback `/tmp`); Windows: `$TEMP`.
- Prefer a repo-scoped subdir, e.g. `$TMPDIR/KylinMask/<purpose>/`.
- Never `git add` these. (A prior incident left debug `.png` files committed under `scripts/` because this convention was absent.)

## Common Commands

```bash
cargo build --release          # core + libkylinmask (.so/.dylib/.dll/.a/.rlib)
cargo test --release           # unit + integration + FFI + doctest
cargo run --release --example bench
# Per-SDK smoke (see each wrappers/<lang>/README.md)
python3 wrappers/python/test_kylinmask.py
go test ./wrappers/go/kylinmask
node wrappers/node/test/kylinmask.test.js   # after npm run build
# Cross-language conformance (byte-identical golden fixtures)
python3 test/runners/conformance.py --lang python --lang node
# Stage distributable libs + headers into dist/packages/{lib,include}
bash scripts/package.sh        # (Windows: pwsh scripts/package.ps1)
```
