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
root). CI verifies this with `cmp` — if the core header changes, re-copy it.

## Build & test

Build the native library first, then make it discoverable for the linker:

```bash
python3 scripts/build.py build                                  # repo root
export LIBRARY_PATH="$PWD/build/<platform>/release/stage/lib"   # ld finds libkylinmask.dylib/.so

cd wrappers/swift
swift test
```

For apps, ship `libkylinmask` as an XCFramework and link it into the app
bundle; the `link "kylinmask"` directive in the modulemap resolves against the
loaded library.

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
