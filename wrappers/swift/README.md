# KylinMask — Swift SDK

Thin Swift wrapper over the KylinMask C-FFI core (`libkylinmask`). No masking
logic lives here — this layer only translates the stable C ABI into a safe,
idiomatic Swift API (RAII handles, `String`, thrown errors).

## Layout

```
wrappers/swift/
├── Package.swift                      # SPM manifest (swift-tools 5.9)
├── Sources/CKylinMask/                # system library target: C header + modulemap
│   ├── module.modulemap
│   └── include/kylinmask.h            # byte-identical copy of core/include/kylinmask.h
├── Sources/KylinMask/KylinMask.swift  # Swift API (Engine, Stream, MaskStats)
└── Tests/KylinMaskTests/              # XCTest incl. cross-language conformance
```

`Sources/CKylinMask/include/kylinmask.h` is a **byte-identical copy** of
`core/include/kylinmask.h` (SPM cannot reference files outside the package
root). `scripts/local.py` auto-syncs it (`sync_swift_header` — byte-compared,
copied on drift); re-copy manually only outside local.py.

## Build & test

Build the native library first, then make it discoverable for the linker:

```bash
python3 scripts/build.py build                                  # repo root
export LIBRARY_PATH="$PWD/build/<platform>/release/stage/lib"   # macOS: ld finds libkylinmask.dylib

cd wrappers/swift
swift test
```

## Linking model (per platform)

The module map carries **no** `link "kylinmask"` autolink. The library link is
declared on the `KylinMask` target instead (Package.swift `linkerSettings`):

- **macOS** — `.linkedLibrary("kylinmask", .when(platforms: [.macOS]))`: the
  dynamic link exactly as before; point `LIBRARY_PATH` at the staged
  `libkylinmask.dylib` (commands above).
- **iOS (and every other platform)** — no dynamic link is declared. iOS has no
  embeddable dylib: the app supplies the C symbols from the **static**
  `KylinMask.xcframework` (Xcode *Link Binary With Libraries* or the app's own
  SPM binary target), and SwiftPM resolves no library at all.

## iOS

The published `ios-arm64` slice is a **`KylinMask.xcframework`** built from the
device (`aarch64-apple-ios`) and simulator (`aarch64-apple-ios-sim`,
`x86_64-apple-ios`) static archives, produced by
`scripts/local.py package --platform ios-arm64` on a macOS builder:

```bash
python3 scripts/build.py build --platform ios-arm64 ios-sim-arm64 ios-sim-x64
python3 scripts/build.py package --platform ios-arm64
# -> build/ios-arm64/release/stage/lib/KylinMask.xcframework
```

An app (or Xcode project) adds that XCFramework to *Link Binary With
Libraries* and compiles the Swift wrapper sources — since the package declares
no dynamic link for iOS, the static archive in the selected device/simulator
slice provides the `kylinmask_*` symbols. See `samples/sampleIosSwiftTest`
for the complete app + XCTest wiring (it consumes the packaged XCFramework
directly, with no staged dynamic library).

## Quick start

```swift
import KylinMask

// Content-based PII masking
let engine = try Engine()
try engine.mask("call 13812345678 or me@a.com")
// -> "call 138****5678 or m****@a.com"

// Structured (key-based) log redaction — logger-v1 profile
let cfg = try String(contentsOfFile: "configs/profiles/logger-v1.json", encoding: .utf8)
let logger = try Engine(configJSON: cfg)
try logger.maskJSON(#"{"user":"alice","token":"abc"}"#)
// -> {"token":"***","user":"alice"}
```

Notes on `maskJSON` output: deny-listed keys are replaced with the configured
mask, other values pass through unchanged, and keys are re-serialized in
sorted order — this is the byte-identical contract shared by every KylinMask
SDK (see `test/fixtures/cases.json` and `test/README.md`).

## Conformance

`Tests/KylinMaskTests` runs the canonical fixture set
(`test/fixtures/cases.json`) and asserts byte-identical output, the same
guarantee enforced for the other language SDKs.
