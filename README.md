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
| `wrappers/` | Thin multi-language wrappers: `cpp/` `python/` `node/` `go/` `java/` `swift/` `kotlin/` `dart/` `js-lite/` `rust/` `arkts/` (pure glue, zero compute) |
| `test/` | Centralized cross-language consistency tests: `fixtures/cases.json` golden standard + `tools/` per-language runners |
| `examples/` | Minimal runnable examples: `core_only_rust/` (Rust path dependency), `cpp_with_core/` (links prebuilt libs from `build/<platform>/<config>/stage/`) |
| `configs/` | Default rule config `default.json` and samples |
| `build/` | The only artifact root: `scripts/package.py` stages libs and headers to `build/<platform>/<config>/stage/{lib,include}`, and `package` writes delivery tarballs to `build/dist/` (not committed) |
| `scripts/` | Engineering / packaging / release scripts (`build.py` is the entry point; `local.py` / `package.py` / `package_bindings.py` are internal helpers) |
| `docs/` | `references.md` pointer + `engineering` / `production` symlinks (to central repo `kylin_app`) |
| `.woodpecker/` | Woodpecker CI for the private-network fleet: `ci-{macos,windows,hub}.yaml` (pre-release) + `release-{verify,macos,windows,hub}.yaml` (public release), one workflow per file |
| `.github/workflows/` | `ci.yml` / `release.yml` / `cleanup.yml` (GitHub Actions CI/CD — the GitHub-mirror track) |

## Quick Start (Rust)

KylinMask is **not published to crates.io**. Rust consumers get the SDK from KylinArtifacts through the standard artifact tooling — the declared-language, tool-resolved-platform flow described in [Distribution](#distribution). Nothing `git`-depends on this repo; the `core/` crate is the **source build**, not a consumer dependency. Two delivery forms, both linking the prebuilt core through the stable C-ABI:

- **Thin Rust crate (`rust-any`, recommended)** — the `kylinmask` facade crate source (zero masking logic, see `wrappers/rust/`).
- **Raw C-ABI** — the core slice (`libkylinmask` + `kylinmask.h`) consumed directly via `libloading` / `dlopen`.

```bash
# 1. Pull the two assets (download + sha256 fail-closed verify into --out);
#    the command is the Distribution table's, with the platform of THIS host
#    (the native slice) and `any` (the platform-independent thin crate).
python3 $KYLIN_OPC_DIR/KylinArtifacts/scripts/kyart.py pull \
    --product kylinmask --version v0.1.0 --platform any --out vendor
python3 $KYLIN_OPC_DIR/KylinArtifacts/scripts/kyart.py pull \
    --product kylinmask --version v0.1.0 --platform <os-arch> --out vendor

# 2. Unpack: the thin crate (Cargo.toml / build.rs / src/ at the archive root)
#    and the core slice (lib/<os-arch>/libkylinmask.* + include/kylinmask.h).
tar -xzf vendor/kylinmask-0.1.0-rust-any.tar.gz -C vendor/kylinmask-crate
tar -xzf vendor/kylinmask-0.1.0-<os-arch>.tar.gz   -C vendor/kylinmask-core

# 3. Stage the extracted core into the thin crate's app-owned native/ bundle,
#    then build. The crate resolves package-relative paths; no module-location
#    environment variable is required.
cp vendor/kylinmask-core/lib/<os-arch>/<native-file> vendor/kylinmask-crate/native/
cargo build --manifest-path vendor/kylinmask-crate/Cargo.toml
```

Upgrading = change the version in the pull command (or in the committed `kylinartifacts.json` + `kylinartifacts.lock` when using `kyart add` / `kyart install`) and re-pull; there is no other drift point. The committed manifest **never** pins `platform: "auto"` — omit the field and let the tool resolve the host, or pin an explicit `<os-arch>` target; if you co-develop SDK and app on one host via the `-dev` link loop, exit that loop (publish `-rcN`, re-declare, `kyart install`) before any release.

```rust
use libloading::{Library, Symbol};
use std::ffi::{CStr, CString};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    // host-suffix: vendor/kylinmask-core/lib/<os-arch>/libkylinmask.{dylib,so,dll}
    let lib = unsafe { Library::new("vendor/kylinmask-core/lib/darwin-arm64/libkylinmask.dylib") }?;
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

> The lib suffix depends on the host OS. Pin the version in `kylinartifacts.json` (written by `kyart add`); never `git`-depend on this repo. Wrappers locate the binary from app-owned bundle paths — the package's `native/` directory or the assembled `<version>/lib/<platform>/` slice — and **fail hard** with the module name and expected path when the core is missing: there is no environment lookup, system-library fallback, or pure-language substitute. See the `consume-kylin-sdk` skill for the canonical consumer pattern.

## Multi-Language SDKs

| Language | Directory | Status | Integration |
|----------|-----------|--------|-------------|
| Rust | `core/` (crate `kylinmask`) + `wrappers/rust/` (thin FFI crate, ships as `rust-any`) | ✅ Verified | Native zero-overhead API; thin crate links the prebuilt core |
| C++ | `wrappers/cpp/` | ✅ Verified | Header + link `libkylinmask` |
| Python | `wrappers/python/` | ✅ Verified | Load dynamic lib via `ctypes` |
| Node‑TS | `wrappers/node/` | ✅ Verified | NAPI native plugin (`npm run build`) |
| Go | `wrappers/go/` | ✅ Verified | `cgo` link `libkylinmask` |
| Java | `wrappers/java/` | ✅ Verified | Load `libkylinmask` via JNA |
| Swift | `wrappers/swift/` | ✅ Verified | SPM package, C-FFI (`CKylinMask`) |
| Kotlin | `wrappers/kotlin/` | ✅ Verified | Kotlin facade + JNA (reuses Java SDK); Android AAR with embedded core |
| Dart | `wrappers/dart/` | ✅ Verified | `dart:ffi` over `libkylinmask`; native lib required (hard error if absent) |
| JS‑lite | `wrappers/js-lite/` | ✅ Verified | WebAssembly binding over the Rust core (browser / Electron / mini-program) — no JS fallback |
| ArkTS | `wrappers/arkts/` | ✅ Verified | NAPI bridge (`kylinmask_napi.so`) over the C-ABI, packaged as an OpenHarmony HAR (`arkts-ohos-arm64`) |

> ✅ Verified = passes this repo's CI and local smoke tests; 📦 Source ready = complete source with build instructions (corresponding toolchain required to run).

Per-language examples are in each directory's `README.md` / `test_*.{py,go,java,js}`; the cross-language byte-level consistent golden-standard cases and runners are in `test/README.md`; minimal integration examples are in `examples/`.

---

## Distribution

KylinMask is a **commercial closed-source SDK** distributed to only two destinations; it is **not published to any language registry** (crates.io / PyPI / npm / pub.dev / Maven Central / Go proxy are not targets).

| Destination | Audience | Contents | How to obtain |
|-------------|----------|----------|---------------|
| **KylinArtifacts** (product `kylinmask`) | **Kylin internal apps** (CeXia / JinJinXia / LianXia / KuXia / FaXia / RecXia …) | Native lib `libkylinmask` + header `kylinmask.h`, per `os-arch` platform | `python3 $KYLIN_OPC_DIR/KylinArtifacts/scripts/kyart.py pull --product kylinmask --version v0.1.0 --platform <os-arch> --out vendor` |
| **`KylinMask-SDK` repo Releases** | **External / authorized parties** | Cross-platform binary packages and per-language distribution artifacts | GitHub `KylinLabAI/KylinMask-SDK` Releases (Gitee `KylinLab/KylinMask-SDK` is a mirror) |

Rules:

- **Binaries are the default delivery form — for every language, including Rust**. No consumer (Rust included) `git`-depends on this repo's source; all consumers pull the prebuilt `libkylinmask` from KylinArtifacts and link it via the C-ABI (see [Quick Start (Rust)](#quick-start-rust)). The `core/` crate is the source build, not a published consumer dependency.
- **Consumer flow** (`kylin-sdk-architecture.md` §8; `.unify_artifact_consumption.md` §1): the consumer declares the **language** (`kyart add` / the `languages` field of `kylinartifacts.json`) and the tool **resolves the platform** — a committed manifest **never** pins `platform: "auto"` (omit it, or pin an explicit `<os-arch>` target for cross builds). The binary path reaches the wrapper through the agreed convention — the assembled app-owned bundle (`<version>/lib/<platform>/` or the wrapper's `native/` directory) — never a hardcoded absolute path. **Upgrading = change the version and re-pull** (`kyart update`, or edit `kylinartifacts.json` + `kyart install`); there is no other drift point. Same-host SDK↔App co-development uses the unpublished `-dev` link loop, which **must be exited** (publish `-rcN`, re-declare, `kyart install`) before any release — never ship from a `-dev` link (`.unify_artifact_consumption.md` §5.1).
- **Binaries do not enter git**; they exist only as Release Assets; the release repo itself holds no source.
- The single source of truth for the version is the `[workspace.package] version` in `Cargo.toml`; the **source** release tag is the version itself — bare `v<ver>` (annotated, no product prefix). The `<product>-v<ver>` tag (`kylinmask-v<ver>`) is the KylinArtifacts store tag, created automatically by `kyart publish`; each language wrapper version aligns with the same version.
- Release entry point (canonical): `python3 scripts/build.py publish` (the single build-script contract; it delegates build/test to `scripts/local.py`, packaging to `scripts/local.py package` / `scripts/package_bindings.py`, and the push to `kyart.py`). `build.py` is the ONLY accepted entry point for local dev and CI. `scripts/package.py` / `scripts/local.py` are internal implementation helpers, not a second, independent release path — and there is no other publish path at all: the private `scripts/publish.py` previewer was removed so the `--release-type` derivation exists in exactly one place. Preview without side effects: `python3 scripts/build.py publish --dry-run` (prints the would-be flow and exits 0 — no build, no packaging, no upload).
- **CI**: two tracks, the same per-platform artifacts. `.woodpecker/*.yaml` runs on the private-network fleet — the authoritative path there, and it has **no forge webhook**, so a release run is started by a manual trigger carrying the version; `.github/workflows/release.yml` runs on GitHub from a dispatched bare `v*` source tag. Each track builds `kylinmask-<version>-<platform>.tar.gz` and then ships via the same two routes — **internal** KylinArtifacts (`publish-kylinartifacts`, via `kyart.py publish`) and **external** `publish-sdk-repo` + `mirror-gitee` (dual-platform Release for the `KylinMask-SDK` repo); on the Woodpecker track those three steps are the `publish-hub` step of `release-hub.yaml`. The source repo itself **does not create a Release**.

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

KylinMask is a multi-language binding/SDK repo, so `dev` uses the `sdk` form: it
builds the Rust core (debug) and ends at the staged-artifact banner. No runnable
example is shipped in-repo, so `DEV_PLAN.launch` is `None` by declaration (legal
for the `sdk` form). `python3 scripts/build.py dev --dry-run` prints the plan and
executes nothing; a cheap daily check remains
`python3 scripts/build.py test --dry-run` (zero side effects).
