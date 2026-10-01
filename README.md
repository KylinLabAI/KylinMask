# KylinMask — High-Performance Cross-Platform Text Masking SDK Engine

> KylinMask‑SDK · Part of KylinLab · A high-performance native text-masking kernel component

KylinMask is a **high-performance, low-resource, high-throughput** general-purpose text-masking engine for fast redaction of sensitive fields such as phone numbers, ID cards, emails, bank cards, IPs, names, and addresses. The core is written in **Rust** and leverages SIMD byte scanning, a precompiled rule pool, buffer reuse, and chunked streaming parsing to handle very large text workloads at minimal resource cost.

- **Single compute layer**: All masking logic, performance optimizations, and rule management are pushed down into the Rust kernel.
- **Unified C‑FFI**: Exposes a standard C interface (`libkylinmask`); results are 100% consistent across all languages and platforms.
- **Lightweight multi-language SDKs**: Official thin wrappers for Rust / C++ / Go / Java / Python / Node‑TS — thin glue, zero compute overhead.
- **Three processing modes**: single text, batch array, and streaming chunks (TB-scale, memory-bounded).
- **JSON-configurable**: Built-in generic rules plus custom regex, custom masks, and hot config reload.

---

## Architecture

```
┌───────────────────────────────────────────────────────────┐
│ Multi-platform business access layer (server / desktop / mobile Android·iOS) │
├───────────────────────────────────────────────────────────┤
│ Lightweight multi-language SDK layer  Rust · C++ · Go · Java · Python · Node │  (pure glue, zero compute)
├───────────────────────────────────────────────────────────┤
│ FFI standard adaptation layer  kylinmask.h (C ABI: inputs/outputs/error codes/batch) │
├───────────────────────────────────────────────────────────┤
│ Core engine layer (Rust)  SIMD scan · precompiled pool · memory pool · streaming chunks │  (sole compute layer)
└──────────────────────────────────────────────────────────┘
```

**Core optimizations**
- **SIMD byte-level scanning**: The prefilter stage that combines regexes is accelerated by the regex engine's SIMD prefix accelerator, far outperforming character-by-character traversal.
- **Precompiled rule pool**: All rules are compiled once at startup into a single combined regex, so there is zero compile cost at runtime.
- **Memory pool + zero-copy**: Thread-local reusable buffers avoid frequent heap allocation and redundant copies.
- **Streaming chunk processing**: Very large text is processed in chunks; an overlap window retains the tail slice to hit sensitive strings across chunk boundaries, supporting TB-scale data.
- **Lock-free concurrency model**: `Arc<CompiledRules>` read-only sharing + thread-local buffers, with a zero-lock hot path.

---

## Prerequisites

- **Rust** ≥ 1.74 (`cargo` / `rustc`) — the core is written in Rust and requires the local toolchain to build `libkylinmask`.
- Multi-language SDKs as needed: Python 3.10+ / Node.js 20+ / Go 1.22+ / JDK 17+ / C++17 compiler.
- After the first clone, if you want to read the engineering docs, first clone the central doc repo `kylin_app` per `docs/references.md`.

## Project Structure

| Path | Purpose |
|------|---------|
| `core/` | Rust masking kernel crate `kylinmask`: rule compilation, engine, streaming, FFI, config |
| `wrappers/` | Thin multi-language wrappers: `cpp/` `python/` `node/` `go/` `java/` `swift/` `kotlin/` `dart/` `js-lite/` (pure glue, zero compute) |
| `test/` | Centralized cross-language consistency tests: `fixtures/cases.json` golden standard + `runners/` per-language runners |
| `examples/` | Minimal runnable examples: `core_only_rust/` (Rust path dependency), `cpp_with_core/` (links prebuilt libs from `build/<platform>/<config>/stage/`) |
| `configs/` | Default rule config `default.json` and samples |
| `build/` | The only artifact root: `scripts/package.py` stages libs and headers to `build/<platform>/<config>/stage/{lib,include}`, and `package` writes delivery tarballs to `build/dist/` (not committed) |
| `scripts/` | Engineering / packaging / release scripts (`build.py` is the entry point; `local.py` / `package.py` / `package_bindings.py` are internal helpers) |
| `docs/` | `references.md` pointer + `engineering` / `production` symlinks (to central repo `kylin_app`) |
| `.woodpecker/` | Woodpecker CI for the private-network fleet: `ci-{macos,windows,hub}.yaml` (pre-release) + `release-{verify,macos,windows,hub}.yaml` (public release), one workflow per file |
| `.github/workflows/` | `ci.yml` / `release.yml` / `cleanup.yml` (GitHub Actions CI/CD — the GitHub-mirror track) |

## Quick Start (Rust)

KylinMask is **not published to crates.io**; Rust consumers pull the prebuilt native lib (`libkylinmask`) from KylinArtifacts and call it through the stable C-ABI (see [Distribution](#distribution) below). This repo's `core/` crate is the **source build**, not a consumer dependency — do **not** `git`-depend on it.

```bash
# materialize vendor/libkylinmask + kylinmask.h for the current host platform
python3 scripts/pull-kylinmask.py
```

```rust
use libloading::{Library, Symbol};
use std::ffi::{CStr, CString};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    // host-suffix: vendor/libkylinmask.{dylib,so,dll}
    let lib = unsafe { Library::new("vendor/libkylinmask.dylib") }?;
    let create: Symbol<unsafe extern "C" fn(*const i8, usize, *mut i32) -> *mut ()> =
        unsafe { lib.get(b"kylinmask_create") }?;
    let destroy: Symbol<unsafe extern "C" fn(*mut ())> =
        unsafe { lib.get(b"kylinmask_destroy") }?;
    let mask: Symbol<unsafe extern "C" fn(*mut (), *const i8, usize, *mut i32) -> *mut i8> =
        unsafe { lib.get(b"kylinmask_mask_text") }?;
    let free: Symbol<unsafe extern "C" fn(*mut i8)> =
        unsafe { lib.get(b"kylinmask_free_string") }?;

    let input = CString::new("Contact 13812345678 or alice@a.com")?;
    let mut err = 0i32;
    let engine = unsafe { create(std::ptr::null(), 0, &mut err) };
    let out_ptr = unsafe { mask(engine, input.as_ptr(), input.as_bytes().len(), &mut err) };
    let out = unsafe { CStr::from_ptr(out_ptr) }.to_str()?.to_owned();
    unsafe { free(out_ptr); destroy(engine); }

    assert!(out.contains("138****5678"));
    assert!(out.contains("a****@a.com"));
    Ok(())
}
```

> The lib suffix (`vendor/libkylinmask.{dylib,so,dll}`) depends on the host OS. Pin the version in `kylinartifacts.json` (written by `pull-kylinmask.py`); never `git`-depend on this repo. See the `consume-kylin-sdk` skill for the canonical consumer pattern (env-based load, runtime `dlopen`, fail-open).

## Multi-Language SDKs

| Language | Directory | Status | Integration |
|----------|-----------|--------|-------------|
| Rust | `core/` (crate `kylinmask`) | ✅ Verified | Native zero-overhead API |
| C++ | `wrappers/cpp/` | ✅ Verified | Header + link `libkylinmask` |
| Python | `wrappers/python/` | ✅ Verified | Load dynamic lib via `ctypes` |
| Node‑TS | `wrappers/node/` | ✅ Verified | NAPI native plugin (`npm run build`) |
| Go | `wrappers/go/` | 📦 Source ready | `cgo` link `libkylinmask` |
| Java | `wrappers/java/` | 📦 Source ready | Load `libkylinmask` via JNA |
| Swift | `wrappers/swift/` | ✅ Verified | SPM package, C-FFI (`CKylinMask`) |
| Kotlin | `wrappers/kotlin/` | ✅ Verified | Kotlin facade + JNA (reuses Java SDK) |
| Dart | `wrappers/dart/` | ✅ Verified | `dart:ffi` over `libkylinmask`; native lib required (hard error if absent) |
| JS‑lite | `wrappers/js-lite/` | ✅ Verified | WebAssembly binding over the Rust core (browser / Electron / mini-program) — no JS fallback |

> ✅ Verified = passes this repo's CI and local smoke tests; 📦 Source ready = complete source with build instructions (corresponding toolchain required to run).

Per-language examples are in each directory's `README.md` / `test_*.{py,go,java,js}`; the cross-language byte-level consistent golden-standard cases and runners are in `test/README.md`; minimal integration examples are in `examples/`.

---

## Distribution

KylinMask is a **commercial closed-source SDK** distributed to only two destinations; it is **not published to any language registry** (crates.io / PyPI / npm / pub.dev / Maven Central / Go proxy are not targets).

| Destination | Audience | Contents | How to obtain |
|-------------|----------|----------|---------------|
| **KylinArtifacts** (product `kylinmask`) | **Kylin internal apps** (CeXia / JinJinXia / LianXia / KuXia / FaXia / RecXia …) | Native lib `libkylinmask` + header `kylinmask.h`, per `os-arch` platform | `python3 $KYLIN_OPC_DIR/KylinArtifacts/scripts/kyart.py pull --product kylinmask --version v1.2.0 --platform <os-arch> --out vendor` |
| **`KylinMask-SDK` repo Releases** | **External / authorized parties** | Cross-platform binary packages and per-language distribution artifacts | GitHub `KylinLabAI/KylinMask-SDK` Releases (Gitee `KylinLab/KylinMask-SDK` is a mirror) |

Rules:

- **Binaries are the default delivery form — for every language, including Rust**. No consumer (Rust included) `git`-depends on this repo's source; all consumers pull the prebuilt `libkylinmask` from KylinArtifacts and link it via the C-ABI (see [Quick Start (Rust)](#quick-start-rust)). The `core/` crate is the source build, not a published consumer dependency.
- **Binaries do not enter git**; they exist only as Release Assets; the release repo itself holds no source.
- The single source of truth for the version is the `[workspace.package] version` in `Cargo.toml`; the release tag is `v<ver>`, and each language wrapper version aligns with it.
- Release entry point (canonical): `python3 scripts/build.py publish` (the single build-script contract; it delegates build/test to `scripts/local.py`, packaging to `scripts/local.py package` / `scripts/package_bindings.py`, and the push to `kyart.py`). `build.py` is the ONLY accepted entry point for local dev and CI. `scripts/package.py` / `scripts/local.py` are internal implementation helpers, not a second, independent release path — and there is no other publish path at all: the private `scripts/publish.py` previewer was removed so the `--release-type` derivation exists in exactly one place. Preview an upload with the option **of the publish subcommand**: `python3 scripts/build.py publish --dry-run`.
- **CI**: two tracks, the same per-platform artifacts. `.woodpecker/*.yaml` runs on the private-network fleet — the authoritative path there, and it has **no forge webhook**, so a release run is started by a manual trigger carrying the version; `.github/workflows/release.yml` runs on GitHub, triggered by pushing a `v*` tag. Each track builds `kylinmask-<version>-<platform>.tar.gz` and then ships via the same two routes — **internal** KylinArtifacts (`publish-kylinartifacts`, via `kyart.py publish`) and **external** `publish-sdk-repo` + `mirror-gitee` (dual-platform Release for the `KylinMask-SDK` repo); on the Woodpecker track those three steps are the `publish-hub` step of `release-hub.yaml`. The source repo itself **does not create a Release**.

> KylinArtifacts is dual-hosted: code / `manifest.json` live in the Gitee primary repo; binary assets are on GitHub Releases only, with sha256 verification; `kylinmask` is a target artifact directory registered in its `design.md`.
> See `KylinLab.OPC/KylinAgents/knowledges/full-stack-software-engineer/ReleaseAndDistribution/unified-build-publish-engine.md` for the full release process.

---

## Built-in Masking Rules

| Rule | Default | Example input → output |
|------|---------|------------------------|
| Phone phone | ✅ | `13812345678` → `138****5678` |
| ID card idcard | ✅ | `11010519900307123X` → `110105********123X` |
| Email email | ✅ | `alice@a.com` → `a****@a.com` |
| Bank card bankcard | ✅ | `6217001234567890123` → `**************0123` |
| IP ip | ✅ | `192.168.1.100` → `***.***.*.***` |
| Name name | Optional | Must be enabled in config |
| Address address | Optional | Must be enabled in config |

---

## Configuration (JSON)

Default config (`configs/default.json`) enables all built-in rules:

```json
{ "include_builtin": true, "rules": [] }
```

Custom rule example (disable built-ins, mask only a keyword):

```json
{
  "include_builtin": false,
  "rules": [
    { "name": "word", "pattern": "SECRET",
      "strategy": { "keep_first": 0, "keep_last": 0, "mask_char": "#", "mask_len": 6 } }
  ]
}
```

`strategy` fields: `keep_first` / `keep_last` (preserve leading/trailing characters), `mask_char` (placeholder), `mask_len` (`0` = auto based on length), `mask_digits_only` (mask digits only, preserving separators), `preserve_from` (preserve verbatim from a character onward, e.g. the domain after `@` in emails).

---

## Build

```bash
# Core + C dynamic lib (.so/.dylib/.dll) + static lib (.a)
python3 scripts/build.py build
# Tests (Rust unit/integration + FFI + doctest)
python3 scripts/build.py test
# Benchmark
CARGO_TARGET_DIR=$PWD/build/<platform> cargo run --release --example bench
```

Artifacts are in `build/<platform>/release/` — `libkylinmask.{so,dylib,dll}`,
`libkylinmask.a`, `kylinmask.rlib`, with the install prefix
`build/<platform>/release/stage/{lib,include}`. `build/` is the only artifact
root; a repo-root `target/` is a forbidden second artifact root. Output outside
`build/` is limited to gitignored toolchain directories that `clean` removes:
npm-package artifacts (`wrappers/node/build/`, `wrappers/node/dist/`,
`wrappers/node/lib/`, `wrappers/node/include/`, `wrappers/js-lite/lib/wasm/`) and
tool metadata (`wrappers/java/{build,.gradle}`,
`wrappers/kotlin/{build,.gradle,.kotlin,bin}`, `wrappers/swift/.build`,
`wrappers/dart/{.dart_tool,pubspec.lock}`).

---

## Contributing

1. Cut a feature branch from `master`; Gitee is the daily-development `origin`, and `git push origin master` auto-mirrors to GitHub — where GitHub Actions covers the `v*-rc*` tag builds (and manual dispatch), not branch pushes. The private-network fleet runs the same pipelines through Woodpecker (`.woodpecker/*.yaml`).
2. Changes must be accompanied by tests: `python3 scripts/build.py test` and the corresponding language smoke tests must be fully green before commit.
3. For architecture / interface changes, first read `solution.md` / `core_module_design.md` in `docs/references.md`; do not change the C‑FFI contract arbitrarily.
4. Commit messages should explain "why" and stay surgical; after a PR is merged, `task-implementer` applies the `pr-reviewed` label.

## License

[Commercial License](./LICENSE) © 2026 KylinLab

## Local dev loop (`build.py dev`)

The build script exposes an **optional** `dev` subcommand - the local dev / hot-reload
loop, routed through the script so all toolchain output stays under `build/` (single
artifact root; ScriptContract section 2.6). Prefer it over a bare `npm run dev` /
`flutter run` / `cargo run`:

```bash
python3 scripts/build.py dev
```

Until a repo implements its real dev loop inside `scripts/build.py`'s `cmd_dev` /
`run_step` dev phase, `build.py dev` fails loudly (it is a placeholder) rather than
silently doing nothing.
