# sampleAndroidKotlinTest — Android Kotlin app-level E2E sample

Minimal Compose app + `connectedAndroidTest` bundle consuming the published
Kotlin SDK (`wrappers/kotlin/android`, packaged as
`kylinmask-<v>-kotlin-android-arm64.aar`). The AAR carries
`jni/arm64-v8a/libkylinmask.so`; JNA's Android artifact supplies
`libjnidispatch.so` (declared as `net.java.dev.jna:jna:5.14.0@aar`).

No masking logic lives here — `E2ECases.kt` only drives `MaskEngine`.

## Layout

```
samples/sampleAndroidKotlinTest/
├── settings.gradle.kts        # includes :app and :kylinmask (= ../../wrappers/kotlin/android)
├── build.gradle.kts           # plugin versions only
├── app/src/main/              # Compose screen + E2ECases + manifest
├── app/src/androidTest/       # instrumented driver
└── app/src/main/assets/       # lite/logger profiles (copied at run time, gitignored)
```

## Run

On a host with Android SDK (platform 35, build-tools), Gradle 8.10+, and an
**arm64** device/emulator:

```bash
python3 scripts/build.py build --platform android-arm64 --allow-cross
python3 scripts/build.py test --platform android-arm64 --lang kotlin --strict
# nightly: KYLINMASK_E2E_ARGS="--nightly" python3 scripts/build.py test ...
```

The runner copies the staged `.so` into `app/src/main/jniLibs/arm64-v8a/` and
the profiles into `app/src/main/assets/`, then runs
`gradle :app:connectedAndroidTest` and maps the XML results back to
`test/e2e/cases.json`.

## Deferred on non-Android hosts

An x86_64 emulator cannot load the arm64 core (`ro.product.cpu.abi=x86_64`), and
a missing `adb`/Gradle is equally disqualifying. The runner records the measured
ABI as the skip reason (non-strict) or fails `--strict`; the deferred evidence
is listed in the plan.
