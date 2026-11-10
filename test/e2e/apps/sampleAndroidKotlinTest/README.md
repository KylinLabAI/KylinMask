# sampleAndroidKotlinTest — cell P5 (android-arm64, Kotlin over the published binding)

Consumer E2E sample app: a strict **external** consumer of the published
KylinMask SDK bytes. The repo's `core/`, `wrappers/` and `build/` trees are
never referenced; the SDK comes exclusively from the `kyart`-restored vendor
slots (see `kylinartifacts.json` / `kylinartifacts.lock`, pinned
`v0.1.0-rc4`). The public surface is the published Kotlin binding
(`ai.kylinlab.kylinmask`: the `MaskEngine` facade plus the public `KylinMask.Lib`
C-ABI interface used where the numeric error code of a failing call must be
observed, e.g. C05).

## Vendor slot requirements

Restored by `kyart install --frozen`; prepared into the module by the runner
cell (both paths are gitignored — binaries never enter git):

- `app/libs/kylinmask.jar` ← the **kotlin** slot (`../../vendor/kylinmask/kotlin/`,
  `implementation(files("libs/kylinmask.jar"))`). Not restorable on offline
  hosts today — the cell is a counted skip (`run.py`) until the slot ships and
  an arm64 runner is provisioned.
- `app/src/main/jniLibs/arm64-v8a/libkylinmask.so` ←
  `../../vendor/kylinmask/lib/android-arm64/libkylinmask.so` (packaged inside
  the APK under `lib/arm64-v8a/`).
- `net.java.dev.jna:jna:5.14.0@aar` from Maven supplies `libjnidispatch.so`
  for the device ABI — the binding's documented Android dependency
  (`wrappers/kotlin/android`).

## Build & run (arm64 emulator/device runner cell)

```bash
gradle :app:assembleDebug
gradle :app:connectedDebugAndroidTest      # runs CasesInstrumentedTest
```

The repo ships no `gradlew` (CI provides `gradle` on PATH; Gradle 8.9+ /
AGP 8.6.1 / Kotlin 2.0.20 to match the wrapper module). The shared case set is
referenced directly (`assets.srcDir("../../cases")` in `app/build.gradle.kts`)
so `cases/v1.json` is bundled as the asset `v1.json` — a build-time copy of
the single source, never a committed duplicate.

## Case execution

`E2eRunner` (main source set, shared by both entry points) runs the
default-mode cases C01–C06 with the fixed literals of the case file (never
recomputed) and produces the two canonical payloads. C08
(`--negative-missing-lib`) does **not** run on mobile: there is no
library-path override; the no-fallback contract is asserted by
`native_loaded: true` in the report instead — asserted from a real create+mask
probe through the binding, never assumed.

## Result collection

1. **Instrumented test** (`CasesInstrumentedTest`) writes `result.json` +
   `env-report.json` to the app's external files dir and asserts the outcome:

   ```bash
   adb pull /sdcard/Android/data/ai.kylinlab.e2e.sampleandroidkotlintest/files/.
   ```

2. **Manual**: launch the app, tap **"Run all cases"** — same writer, same
   location (shown on screen).

## Report semantics

`env-report.json` carries `native_loaded` (asserted via a real engine probe),
`runner: "instrumented"`, `device: null` (the harness enriches device identity
via adb separately), `platform: "android-arm64"`, `binding: "jna (vendor
kotlin slot)"`.

## No local build here

This skeleton is not verifiable on this offline host (no kotlin vendor slot,
no Android SDK/emulator guarantee); the cell runs in the provisioned arm64
runner and is a counted skip until then.
