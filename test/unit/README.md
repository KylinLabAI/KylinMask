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

Justified omission: no test is physically located under `test/unit/` today.
If a future unit test is toolchain-portable (a standalone script over a pure
unit with no library load), put it here and register it in the suite map
(`test/README.md`).
