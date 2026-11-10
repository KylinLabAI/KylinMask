# sampleLinuxCppTest — cell P3 (linux-x64, C/C++ over the C ABI)

Consumer E2E sample app: a strict **external** consumer of the published
KylinMask SDK bytes. The only SDK surfaces used are the `kyart`-restored
vendor slice:

- `../../vendor/kylinmask/include/kylinmask.h` (compile-time `-I`)
- `../../vendor/kylinmask/lib/linux-x64/libkylinmask.so` (`-L` + rpath
  `$ORIGIN/../../vendor/kylinmask/lib/linux-x64`)

The repo's `core/`, `wrappers/` and `build/` trees are never referenced. The
public surface is exactly the C ABI declared by the vendor header ("Contract
(v2)").

## Build & run (linux-x64 runner cell)

```bash
./build.sh
./sample --cases ../../cases/v1.json --out result.json --report env-report.json
# negative (no-fallback) mode:
./sample --cases ../../cases/v1.json --out result.negative.json --report env-report.negative.json --negative-missing-lib
```

`test/e2e/scripts/run.py` executes `./sample` with the app dir as cwd and
`VENDOR_DIR=<abs vendor path>` in the environment (both are honored here); its
build step is currently a no-op for this cell, so run `./build.sh` first
(TODO-010 wires build.sh into the harness).

Expected values come from the shared case set (`cases/v1.json` fixed goldens —
single source); the app never recomputes them. It reads the cases file with a
minimal built-in JSON parser (no external JSON library) and writes the
canonical payload by hand (UTF-8, sorted keys, compact separators, control
characters escaped).

Exit codes: `0` all pass · `1` functional/conformance failure · `2`
environment/setup failure.

## C08 no-fallback negative

`--negative-missing-lib` dlopens
`$VENDOR_DIR/lib/<host-platform>/does-not-exist.so` (on the linux cell:
`lib/linux-x64/does-not-exist.so`). A hard load error (`dlopen == NULL`) is
the expected outcome → `{"case_id":"C08","ok":true,"error_code":0,"value":"load_failed"}`
and exit 0. Any fallback/silent success records `ok:false` and exits 1.

## macOS host-smoke (verification only)

The committed `build.sh` defaults to linux-x64; on a macOS host the same
portable source is smoke-verified against the **published darwin-x64 bytes**:

```bash
LIBDIR="$PWD/../../vendor/kylinmask/lib/darwin-x64" CXX=clang++ ./build.sh
./sample --cases ../../cases/v1.json --out /tmp/cpp.json --report /tmp/cpp.env.json
./sample --cases ../../cases/v1.json --out /tmp/cpp.neg.json --report /tmp/cpp.neg.env.json --negative-missing-lib
```

`build.sh` rewrites the published dylib's CI-build-machine install name to
`@rpath/libkylinmask.dylib` on the client (`install_name_tool`) and re-signs
ad hoc, so the vendor-relative rpath resolves. This is a host-smoke of the
portable code, never a substitute for the linux-x64 matrix cell.

## Vendor slot requirements

Restored by `kyart install --frozen` from `test/e2e/kylinartifacts.lock`
(`v0.1.0-rc4`): the `include/` slice and the `linux-x64` native slice
(`libkylinmask.so`). No language wrapper slot is required — the app speaks the
C ABI directly.
