# sampleIosSwiftTest — iOS app-level E2E sample

Minimal SwiftUI app + XCTest bundle consuming the **published** Swift SDK
(`wrappers/swift`) linked against the packaged `KylinMask.xcframework`.
It proves the iOS delivery form works end to end: static archive slices
(device `arm64` + simulator), Swift wrapper, and the same case set as every
other language (`test/e2e/cases.json`).

No masking logic lives here — `E2ECases.swift` only drives the public Swift API.

## Layout

```
samples/sampleIosSwiftTest/
├── project.yml                     # XcodeGen spec (the project is generated, never committed)
├── Sources/App/                    # SwiftUI app: version label + "Run self-test" screen
│   ├── E2ECases.swift              # case engine shared by app and tests
│   └── ...
├── Tests/E2ECasesTests.swift       # XCTest driver (fast profile + nightly)
├── Support/CKylinMask/             # modulemap; kylinmask.h is copied in at run time
├── Resources/                      # lite/logger profiles, copied from configs/profiles at run time
└── Frameworks/                     # KylinMask.xcframework, copied from the packaged slice
```

`Frameworks/`, `Resources/*.json` and `Support/CKylinMask/kylinmask.h` are
**generated** (gitignored). They are single-source copies of
`build/ios-arm64/release/stage/lib/KylinMask.xcframework`,
`configs/profiles/`, and `wrappers/swift/Sources/CKylinMask/include/kylinmask.h`.

## Run

On a macOS host with Xcode 15+, Swift, and XcodeGen (`brew install xcodegen`):

```bash
python3 scripts/build.py build --platform ios-arm64 ios-sim-arm64 ios-sim-x64
python3 scripts/build.py package --platform ios-arm64   # builds KylinMask.xcframework
python3 scripts/build.py test --platform ios-arm64 --lang swift --strict
# nightly: KYLINMASK_E2E_ARGS="--nightly" python3 scripts/build.py test ...
```

The runner copies the XCFramework/header/profiles, renders the project into the
system temp folder, and runs `xcodebuild test` on an iOS Simulator
(`KYLINMASK_IOS_DESTINATION` overrides the default `platform=iOS Simulator,name=iPhone 15`).

## Deferred on non-macOS hosts

`scripts/e2e.py --platform ios-arm64` skips (non-strict) or fails (strict) when
the XCFramework or the Apple toolchain is absent; the reason is recorded in the
run output and the plan's deferred-verification section. The static halves —
manifest/ID consistency, `project.yml` schema, plist parse, XCFramework command
construction — are checked on any host.
