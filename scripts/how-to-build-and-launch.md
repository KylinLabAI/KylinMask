# How to Build and Launch KylinMask

This guide explains how to build, test and exercise the KylinMask SDK locally.

KylinMask is a **native SDK / library**, not an application: a Rust masking kernel in `core/` (`libkylinmask`), a stable C ABI header, nine thin language wrappers, golden conformance fixtures and two minimal examples. There is **no app or service to launch**, so `dev` uses the `sdk` form: it builds the core and ends at the staged-artifact banner; `DEV_PLAN.launch` is `None` by declaration. The examples under `examples/` remain available for manual runs (see below).

All commands are run from the repository root. The single entry point is `python3 scripts/build.py` (use `python scripts/build.py` where `python3` is not on PATH). `scripts/local.py`, `scripts/package.py` and `scripts/package_bindings.py` are internal helpers — do not use them as the primary build path.

---

## Prerequisites

| Component | Requirement |
|-----------|-------------|
| Native core | Rust ≥ 1.74 (`cargo` / `rustc`), `rustup` for cross targets |
| Build entry point | Python 3 |
| Optional wrappers | Python 3.10+, Node.js 20+, Go 1.22+, JDK 17+ / Gradle (JVM wrappers), a C++17 compiler + `cmake`, Swift toolchain, Dart SDK |

Missing toolchains print `skip [lang]` locally; under `--strict` they are fatal. `--lang` defaults to `all`; `--config` is a **top-level** option and must precede the subcommand (`scripts/local.py` pins `CONFIG="release"`, so only `--config release` is accepted).

---

## 1. Build the core (most common)

```bash
python3 scripts/build.py build                    # host-native, all languages, release config
python3 scripts/build.py build --lang rust --strict
```

The `rust` step compiles the core crate (`core/Cargo.toml`, crate `kylinmask`) as `cdylib` + `staticlib`, then `scripts/package.py` stages the libraries and public headers to:

```
build/<platform>/release/stage/lib/      # libkylinmask.<ext>, libkylinmask.a / .lib
build/<platform>/release/stage/include/  # kylinmask.h, kylinmask.hpp
```

`build/` is the only artifact root (`build/<platform>/<config>/{gen,obj,lib,bin,stage,test,pkg}`); a repo-root `target/` is forbidden. Cross builds add the Rust triple layer (`build/<platform>/<triple>/release/`) and need `--allow-cross`.

Wrapper build mechanisms: `cpp` is header-only, `python` is ctypes source, `go` runs `go build ./...`, `swift` uses SPM, `dart` runs `dart pub get` + analyze, `node` runs `npm ci && npm run build`, `js-lite` is the WASM binding over the core (not a JS port), and `java` / `kotlin` each build in their own Gradle module.

Optional local scope: copy `configs/build.local.example.json` to the gitignored `configs/build.local.json` and list the platforms for your host; `build` then uses that list when `--platform` is omitted (cross targets implied).

---

## 2. Test / conformance

```bash
python3 scripts/build.py test                 # per-language smoke + cross-language conformance
python3 scripts/build.py test --dry-run       # cheap daily check: prints commands, executes nothing
python3 scripts/build.py test --lang rust,python,node --strict
```

The contract is **same input → byte-identical output** across the Rust core and every wrapper, checked against `test/fixtures/cases.json`.

Run the fixture orchestrator directly (it resolves the staged core from the app-owned bundle; no module-location variable is required):

```bash
python3 test/tools/conformance.py --lang python
python3 test/tools/conformance.py --lang python --lang node
```

The Node runner needs its addon built first (`cd wrappers/node && npm install && npm run build`). Swift/Go/Kotlin/C++/Dart run the fixture cases inside their own test suites (`scripts/build.py test` drives them).

---

## 3. Run the examples

**Rust core path** (path dependency on `../../core`, no shared library):

```bash
cd examples/core_only_rust
CARGO_TARGET_DIR=../../build/host cargo run
```

Expected output: masked phone / email / bank-card lines followed by `core_only_rust demo PASSED`.

**Prebuilt-library / C ABI path** (this is what every wrapper does; POSIX shell form shown — Windows/MSVC form is in **Platform notes**):

```bash
python3 scripts/package.py          # stage libs + headers under build/<platform>/release/stage/
cd examples/cpp_with_core
mkdir -p ../../build/<platform>/release/test
g++ main.cpp -o ../../build/<platform>/release/test/cpp_with_core \
  -I../../build/<platform>/release/stage/include \
  -L../../build/<platform>/release/stage/lib -lkylinmask \
  -Wl,-rpath,'$ORIGIN/lib'
```

Copy `libkylinmask.so` (or the macOS/Windows equivalent) into the binary's sibling `lib/` directory (or beside the `.exe` on Windows). The loader path is baked into the binary; no loader-path environment variable is needed.

**Benchmark** (from the repo root; the example lives in `core/examples/bench.rs`):

```bash
CARGO_TARGET_DIR=build/<platform> cargo run --release --example bench
```

---

## 4. Package and publish

```bash
python3 scripts/build.py package --platform <platform> --version v0.1.0
python3 scripts/build.py publish --version v0.1.0-rc2 --strict              # network step
python3 scripts/build.py publish --version v0.1.0-rc2 --strict --dry-run    # preview only
python3 scripts/build.py clean[:artifact|:obj|:cache|:all]
```

`package` collects the native tarball (`build/dist/kylinmask-<version>-<platform>.tar.gz`) and, when `--lang` is explicit, per-binding assets (`python`, `dart`, `node`, `js-lite`/`wasm`, `java`, `kotlin`, `go`, `swift`). `cpp` has no store slot (the `+` is illegal in the asset grammar), so the C++ wrapper ships inside the native tarball. Publish needs the KylinArtifacts CLI, resolved from `KYLINARTIFACTS_DIR` or `KYLIN_OPC_DIR/KylinArtifacts`; the release note comes from the annotated tag of `<version>`.

---

## Platform notes

- **Native library names**: `libkylinmask.dylib` (macOS), `libkylinmask.so` (Linux), `kylinmask.dll` with its import library `kylinmask.lib` (Windows); the static library is `libkylinmask.a` on macOS/Linux and `kylinmask.lib` on Windows.
- **C++ run path (Linux)**: link with `-Wl,-rpath,'$ORIGIN/lib'` and place `libkylinmask.so` in the binary's sibling `lib/` directory.
- **C++ run path (macOS)**: link with `-Wl,-rpath,@loader_path/lib` and place `libkylinmask.dylib` in the binary's sibling `lib/` directory.
- **C++ build/run (Windows/MSVC)**: compile with `cl /I..\..\build\<platform>\release\stage\include main.cpp`, link `/LIBPATH:..\..\build\<platform>\release\stage\lib kylinmask.lib`, and copy `kylinmask.dll` beside the resulting `.exe` (app-local DLL search).
- **JVM wrappers** need Gradle on `PATH` (the repo ships no `gradlew`); CI builds both jars on the macOS agent.
- **Dart mirror**: `PUB_HOSTED_URL` must match the mirror the lockfile was resolved with.

---

## Key notes

- **Distribution** is KylinArtifacts (internal consumers) and the `KylinMask-SDK` releases repo (external). The SDK is never published to crates.io / PyPI / npm / pub.dev / Maven / the Go proxy; `core/` is the source build, not a consumer dependency.
- **No ports, no server, no services.** Runtime configuration is the engine JSON: `configs/default.json` (`{"include_builtin": true, "rules": []}`) or a custom file with `include_builtin`, `rules[].name/pattern/strategy` (`keep_first`, `keep_last`, `mask_char`, `mask_len`, `mask_digits_only`, `preserve_from`). The library is loaded in-process.
- **Environment variables**: `KYLINARTIFACTS_DIR` / `KYLIN_OPC_DIR` (publish CLI), `OHOS_SDK_ROOT` (OHOS cross builds). Native modules are resolved from app-owned bundles; no module-location variable is used. No config-file path is fixed by the repo beyond `configs/default.json`.
- **No in-repo consumer pull script.** The consumer bootstrap is the KylinArtifacts CLI (`kyart pull` / `kyart add` + `kyart install`) documented in README's Distribution section and Quick Start (Rust); `scripts/` only carries the SDK's own build tooling (`build.py`, `local.py`, `package.py`, `package_bindings.py`). (The README once pointed at a nonexistent `scripts/pull-kylinmask.py`; that dead reference was removed with TODO-014.)
- **Example expected output**: `examples/cpp_with_core/README.md` shows the demo printing the workspace version (`version: kylinmask/<version>` from `Cargo.toml` `[workspace.package] version` — currently `0.1.0`). Treat the printed version and the demo's `PASSED`/exit-code result as authoritative.
