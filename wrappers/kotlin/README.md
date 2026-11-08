# KylinMask — Kotlin SDK

Thin Kotlin facade over the Java/JNA binding (`wrappers/java`). No masking
logic lives here. Adds Kotlin-idiomatic ergonomics (`use`, nullable default
config) plus direct access to structured (key-based) JSON masking.

## Layout

```
wrappers/kotlin/
├── build.gradle.kts          # compiles wrappers/java sources into this module
├── settings.gradle.kts
└── src/
    ├── main/kotlin/ai/kylinlab/kylinmask/MaskEngine.kt   # Kotlin facade
    └── test/kotlin/ai/kylinlab/kylinmask/MaskEngineTest.kt
```

## Build & test

```bash
python3 scripts/build.py build        # repo root -> build/<platform>/release/stage/lib
cd wrappers/kotlin
gradle test -PkylinmaskLibDir=../../build/<platform>/release/stage/lib
```

## Android integration

Use the dedicated Android library module `android/` — it compiles this facade +
the Java binding and publishes an AAR with the core under `jniLibs`:

```bash
python3 scripts/package_bindings.py --lang kotlin
# -> build/dist/kylinmask-<v>-kotlin-android-arm64.aar
```

See `android/README.md`. For a manual integration, ship the per-ABI
`libkylinmask.so` in your app's `jniLibs/` — JNA extracts and loads them
automatically:

```
app/src/main/jniLibs/
├── arm64-v8a/libkylinmask.so
├── armeabi-v7a/libkylinmask.so
└── x86_64/libkylinmask.so
```

Build the `.so` files with the Android NDK toolchain:

```bash
cd <repo-root>                                     # $PWD below must be the repo root
export CARGO_TARGET_DIR=$PWD/build/android-arm64    # cargo appends <triple>/<config>
for target in aarch64-linux-android armv7-linux-androideabi x86_64-linux-android; do
  cargo build --release --target "$target" --manifest-path core/Cargo.toml
done
```

(or via `cargo-ndk`). Add the JNA dependency (`net.java.dev.jna:jna:5.14.0` —
or `jna@aar` for Android) to your app, then depend on this module or copy
`MaskEngine.kt` + the Java binding into your project.

## Quick start

```kotlin
import ai.kylinlab.kylinmask.MaskEngine

// Content-based PII masking
MaskEngine().use { eng ->
    println(eng.mask("电话 13812345678"))   // -> "电话 138****5678"
}

// Log-sink redaction with the logger-v1 profile
val cfg = File("configs/profiles/logger-v1.json").readText()
MaskEngine(cfg).use { eng ->
    println(eng.maskJson("""{"user":"alice","token":"abc"}"""))
    // -> {"token":"***","user":"alice"}
}
```

Notes on `maskJson` output: deny-listed keys are replaced with the configured
mask, other values pass through unchanged, and keys are re-serialized in
sorted order — the byte-identical contract shared by every KylinMask SDK
(see `test/fixtures/cases.json` and `test/README.md`).

## Conformance

`MaskEngineTest` runs the canonical fixture set (`test/fixtures/cases.json`)
and asserts byte-identical output, the same guarantee enforced for the other
language SDKs.
