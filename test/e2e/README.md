# test/e2e/ — Consumer-side E2E suite on published artifacts

This subtree is a **strict external consumer** of KylinMask: it resolves the
SDK only through the published KylinArtifacts bytes (declared in
[`kylinartifacts.json`](kylinartifacts.json), restored from the committed
[`kylinartifacts.lock`](kylinartifacts.lock) with `kyart install --frozen`).
It never imports `core/` source, the internal headers outside the published
`include/` slice, or the repo's `build/` tree, and it never commits vendor
bytes. Although colocated in the SDK repo, it exists to prove what a
downstream user gets — packaging, resolution, sha256 verification and native
load included.

Reference: `sdk-e2e-sample-app-matrix.md` §2–§8, §10, §11.

## Layout

```
test/e2e/
├── README.md                ← this file: matrix, how to run, justified omissions
├── kylinartifacts.json      ← dependency declaration (published SDK, version pinned)
├── kylinartifacts.lock      ← committed lock; restored with `kyart install --frozen`
├── cases/
│   ├── v1.json              ← shared case set (fixed reviewed goldens, ABI major 2)
│   └── README.md            ← case → public API mapping
├── golden/
│   └── v1.json              ← canonical expected results payload (byte-compared)
├── apps/                    ← the 11-app matrix; each app = independent consumer project
└── scripts/
    ├── run.py               ← build + run apps, collect result payloads (internal helper)
    └── compare.py           ← byte-identical conformance comparison (internal helper)
```

`scripts/build.py test --e2e` is the single entry that drives `run.py` +
`compare.py`; CI YAML only ever calls `scripts/build.py`.

## The 11-app matrix (6 platform-primary + 5 language-primary)

Architecture variants are repeated runs of the same app, never new apps
(macOS x64 + arm64 = two runs of `sampleMacNodeTest`; iOS device + simulator =
two runs of `sampleIOSSwiftTest`).

| Cell | App | Platform / arch | Language | Proves |
|---|---|---|---|---|
| P1 | [`apps/sampleWinGoTest`](apps/sampleWinGoTest) | windows-x64 | Go (cgo) | `.dll`/`.lib` resolution on Windows, cgo load path |
| P2 | [`apps/sampleMacNodeTest`](apps/sampleMacNodeTest) | darwin-x64 **and** darwin-arm64 | Node/TS (ts-any) | dual-arch `.dylib`, npm `node` condition |
| P3 | [`apps/sampleLinuxCppTest`](apps/sampleLinuxCppTest) | linux-x64 | C/C++ | public C header + `.so` linkage, C ABI contract |
| P4 | [`apps/sampleIOSSwiftTest`](apps/sampleIOSSwiftTest) | ios-arm64 device + simulator | Swift | XCFramework/static linking, SwiftPM |
| P5 | [`apps/sampleAndroidKotlinTest`](apps/sampleAndroidKotlinTest) | android-arm64 | Kotlin | `libs/arm64-v8a/*.so` inside APK, Gradle/JVM binding |
| P6 | [`apps/sampleOhosArkTSTest`](apps/sampleOhosArkTSTest) | ohos-arm64 | ArkTS | ohpm package + NAPI `.so`, ArkUI runtime |
| L1 | [`apps/sampleMacPythonTest`](apps/sampleMacPythonTest) | darwin (both arches) | Python | ctypes glue + loader resolution |
| L2 | [`apps/sampleMacRustTest`](apps/sampleMacRustTest) | darwin (both arches) | Rust | thin `-sys` crate links the published core slice |
| L3 | [`apps/sampleMacJavaTest`](apps/sampleMacJavaTest) | darwin-x64 | Java | JNA jar on a server JVM, independent of Android |
| L4 | [`apps/sampleAndroidDartTest`](apps/sampleAndroidDartTest) | android-arm64 | Dart | `dart:ffi` + `.so` packaging in a Flutter APK |
| L5 | [`apps/sampleMacWasmTest`](apps/sampleMacWasmTest) | darwin, headless browser | js-lite (WASM) | `browser` condition + `.wasm` loading; `platform=any`, host = runner |

Coverage: 11/11 public language entry points, 6/6 platforms.

## Every app, the same contract

- **Consumer-only**: its own ecosystem manifest; the SDK comes from the
  `kyart`-restored `test/e2e/vendor/kylinmask` link. No local wrapper sources,
  no staged build tree, no module-location environment variable pointing
  outside `vendor/`, no committed vendor bytes.
- **CLI-first, self-validating**: `--cases <cases/v1.json> --out <result.json>`
  plus `--negative-missing-lib` where an explicit library-path override exists.
  Exit `0` all pass, `1` functional/conformance failure, `2` environment/setup
  failure (SDK unresolved, native lib not loaded, device unavailable).
- **Canonical payload** (`results/` file, byte-compared by `compare.py`):
  `{"results":[{"case_id","ok","error_code","value"}...]}` — UTF-8, sorted
  keys, no timestamps, no absolute paths, no host names.
- **Environment report** (separate `reports/` file, never compared): product,
  pinned `sdk_version`, resolved version, platform, language, binding,
  `native_loaded` (asserted from the binding, never assumed), device, runner.
- **No reimplementation**: expected values are the fixed literals in
  [`cases/v1.json`](cases/v1.json); an app only dispatches to the public API
  and compares.
- **C08 no-fallback**: run in `--negative-missing-lib` mode; a hard load error
  is the expected outcome (`ok: true`); any fallback or silent success is a
  functional failure. Mobile apps (no path override) assert `native_loaded:
  true` in the report instead.

## How to run

```bash
# after a candidate publish (release activity), from the repo root:
python3 test/e2e/scripts/run.py --all                 # the full matrix (skips are explicit)
python3 test/e2e/scripts/run.py --app sampleMacRustTest
python3 test/e2e/scripts/run.py --platform darwin-x64 --strict
python3 test/e2e/scripts/compare.py --results build/e2e/results
```

`--strict` (mandatory in CI) turns a missing toolchain, emulator, device or
published slot into a hard cell failure — never a silently green matrix.

## Justified omissions & environment notes

- **C07 omitted** from the case set: the ABI does not yet declare handles
  `Send`/thread-safe; there is no ratified handle-threading contract to assert.
- **C09 omitted**: needs a second published version; only `v0.1.0-rc4` exists.
- **arkts wrapper slot**: not yet published to KylinArtifacts (no
  `arkts-ohos`/`arkts` slot in the current manifest), and the cell requires an
  OHOS device/DevEco runner. The app exists; the cell is an explicit skip until
  the slot ships and a runner is provisioned.
- **Mobile cells** (P4/P5/P6/L4) require iOS Simulator / arm64 Android
  Emulator / OHOS device runners — provisioning is environment work outside
  this suite (TODO scope); on a host without them the cells are counted skips.
- **Offline hosts**: `kyart install --frozen` needs KylinArtifacts access. A
  host whose machine store already carries the pinned slots restores them
  without the network; slots it cannot restore are reported per-cell, never
  silently skipped.
- The in-repo harness at `samples/` + `scripts/e2e.py` is **not** this suite:
  it links local wrapper sources and staged build output and serves as the
  *development/integration* harness (its case manifest lives at
  [`test/integration/e2e/cases.json`](../integration/e2e/cases.json)). It must
  never be cited as release evidence — published-byte proof comes from here.
