# test/unit/ — Unit Suite

Fast, isolated tests of one unit (a Rust module, a wrapper class) with no
library staging, no FFI boundary and no fixtures. This folder is the unit
suite's manifest: the tests themselves stay in their language-idiomatic
toolchain homes, because moving any of them would break the toolchain
(cargo/go/gradle/SPM/npm/dart all require test adjacency). The build entry
`scripts/build.py test --lang <l>` runs each language's unit suite.

| Language | Unit tests live in | Why not here |
|---|---|---|
| Rust (core) | `core/src` `#[cfg(test)]` modules; doc tests | `#[cfg(test)]` needs private-item access; cargo owns the layout |
| Rust (wrapper) | `wrappers/rust` crate tests | cargo crate adjacency |
| Go | `wrappers/go/kylinmask/*_test.go` | go module layout (tests must sit in-package) |
| Java / Kotlin | `wrappers/{java,kotlin}/src/test` | gradle source sets |
| Swift | `wrappers/swift/Tests` | SPM layout |
| Node / js-lite / Dart | package test dirs (`wrappers/{node,js-lite,dart}/test`) | npm/dart toolchains |
| C++ | `test/integration/cpp/test.cpp` | standalone script — placed under `test/integration/` (it exercises the compiled library) |
| Python | `test/integration/python/test_kylinmask.py` | standalone script — exercises the compiled library |

Toolchain-portable tests — standalone scripts over a pure unit with no library
load — live in this folder directly:

| Script | What it pins | Run |
|---|---|---|
| `test/unit/test_module_contract.py` | the single consumer-side module contract (TODO-015) | `python3 test/unit/test_module_contract.py` |
| `test/unit/test_e2e_dependency_gate.py` | the consumer E2E dependency readiness gate and the `kyart install --frozen` environment (TODO-017) | `python3 test/unit/test_e2e_dependency_gate.py` |
| `test/unit/test_e2e_sample_bundle.py` | the source-only sample native bundle of `scripts/e2e.py` (TODO-016): staging into `<sample>/native/` and the E2E-03 hide/restore | `python3 test/unit/test_e2e_sample_bundle.py` |
| `test/unit/test_build_env.py` | the build env `scripts/local.py` hands its children: the Swift link-time `LIBRARY_PATH` (TODO-016) and — since pipeline #103 — that `stage_module_bundle` stages each target from **its own** slice (host from `lib_path()`, cross from `build/<slug>/release/stage/lib`), never the host core | `python3 test/unit/test_build_env.py` |
| `test/unit/test_build_script_contract.py` | the generated `scripts/build.py` contract stamp (`app-release-build-script-creator/2`), command surface, published asset set and repo-owned mobile signing gate (TODO-021) | `python3 test/unit/test_build_script_contract.py` |

A new script placed here must be added to that table and to the suite map
(`test/README.md`).
