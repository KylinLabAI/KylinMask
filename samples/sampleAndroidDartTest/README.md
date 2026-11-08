# sampleAndroidDartTest — Android Flutter/Dart app-level E2E sample

Minimum Flutter app + `integration_test` suite consuming the published Dart SDK
(`wrappers/dart`, a `dart:ffi` binding over `libkylinmask.so`). The core is
packaged the way a real Flutter app consumes it: the staged
`lib/arm64-v8a/libkylinmask.so` is copied into `android/app/src/main/jniLibs/`
at run time.

No masking logic lives here — `lib/e2e_cases.dart` only drives `MaskEngine`.

## Layout

```
samples/sampleAndroidDartTest/
├── pubspec.yaml               # app + integration_test, path dep on ../../wrappers/dart
├── lib/e2e_cases.dart         # 36 manifest ids, nightly set, expected values
├── lib/main.dart              # Flutter screen (same runner, tap to execute)
├── integration_test/e2e_test.dart
└── android/                   # Flutter v2 embedding host (no gradlew committed)
```

## Run

An **arm64** device/emulator plus Flutter stable are required:

```bash
python3 scripts/build.py build --platform android-arm64 --allow-cross
python3 scripts/build.py test --platform android-arm64 --lang dart --strict
# nightly: KYLINMASK_E2E_ARGS="--nightly" python3 scripts/build.py test ...
```

The runner copies the staged `.so` into `android/app/src/main/jniLibs/arm64-v8a/`
and the profiles into `assets/`, then runs
`flutter test integration_test/e2e_test.dart -d <serial>` and maps failures back
to `test/e2e/cases.json`.

## Gradle note

Flutter 3.4x refuses a project Gradle **below 8.14.0** ("lower than Flutter's
minimum supported version") while the wrapper it generates for AGP 8.6 is 8.7,
so a fresh checkout would trip its own dependency check. The sample therefore
tracks exactly one wrapper file — `android/gradle/wrapper/gradle-wrapper.properties`
pinned to Gradle 8.14.3 — and lets Flutter generate `gradlew`/`gradlew.bat`/the
wrapper jar on first build (all untracked; the repo ships no `gradlew`). CI also
provisions Gradle 8.14.3 so a PATH-based invocation resolves the same version.

## Deferred on non-Android hosts

An x86_64 emulator cannot load the arm64 core (`ro.product.cpu.abi=x86_64`), and
a missing `adb`/Flutter is equally disqualifying. The runner records the
measured ABI as the skip reason (non-strict) or fails `--strict`; the deferred
evidence is listed in the plan.
