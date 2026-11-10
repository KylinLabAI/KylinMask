# sampleIOSSwiftTest — cell P4 (ios-arm64 device + simulator, Swift)

Consumer E2E sample app: a strict **external** consumer of the published
KylinMask SDK bytes, written in Swift over the public C ABI. The repo's
`core/`, `wrappers/` and `build/` trees are never referenced. The app declares
its own minimal C interop (bridging header → the published vendor header);
the Swift wrapper sources were only used to model the idioms, they are not a
dependency.

## Vendor slot requirements

Restored by `kyart install --frozen` from `test/e2e/kylinartifacts.lock`
(`v0.1.0-rc4`):

- `include/` — the published C header slice (**required at build time**;
  referenced in place by `BridgingHeader.h`).
- `lib/ios-arm64/libkylinmask.a` — the published static slice (**required**;
  linked via `LIBRARY_SEARCH_PATHS` + `-lkylinmask`).
- `swift-any` — the published Swift distribution slot this matrix cell tracks.
  It is **not restorable on offline hosts** today, so the cell is a counted
  skip (`run.py`) until the slot ships and a runner cell is provisioned; the
  skeleton above builds against the native slice + header alone.

## Build & run (Xcode runner cell)

```bash
xcodegen generate                                   # SampleIOSSwiftTest.xcodeproj
xcodebuild -project SampleIOSSwiftTest.xcodeproj -scheme SampleIOSSwiftTest \
    -destination 'platform=iOS Simulator,name=iPhone 15' build
xcodebuild ... run                                  # boots, installs, launches
```

The shared case set is referenced directly (`project.yml` →
`../../cases/v1.json`, resource build phase — bundle asset `v1.json`); it is a
build-time copy of the single source, never a committed duplicate.

## Instrumented-runner integration

Two supported paths, both producing the same canonical payloads:

1. **Manual**: launch the app, tap **"Run all cases"**. The result JSON and
   environment report are written to the app's Documents directory
   (`result.json`, `env-report.json`). Collect them with:

   ```bash
   # Simulator
   xcrun simctl get_app_container booted ai.kylinlab.e2e.SampleIOSSwiftTest data
   # Device
   xcrun devicectl device copy from --device <udid> \
       --domain-type appDataContainer --domain-identifier ai.kylinlab.e2e.SampleIOSSwiftTest
   ```

2. **XCUITest**: launch arguments override the defaults with the same flags as
   the desktop CLI contract — `--cases <path> --out <result.json> --report
   <env-report.json>` (`ProcessInfo.arguments`). A UI test can tap the button
   and the harness then pulls the written payloads from the container.

## Report semantics

`env-report.json` carries `native_loaded` **asserted from a real create+mask
probe** through the linked library (never assumed), `runner: "instrumented"`,
`device: null` (the harness enriches device identity separately). Mobile apps
have no library-path override, so there is **no `--negative-missing-lib`
run**: the no-fallback contract is asserted by `native_loaded: true` in the
report instead. Exit-code semantics map onto the runner cell: all cases ok →
pass; any case failing → functional failure; cases file unreadable / native
probe failed → environment failure.

## No local build here

This skeleton is syntax-careful but **not verified on this host** (no iOS
toolchain guarantee offline); the cell runs in the provisioned Xcode runner.
