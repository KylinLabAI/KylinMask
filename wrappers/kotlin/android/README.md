# KylinMask — Android library (AAR)

Android packaging of the Kotlin SDK. Same Kotlin facade (`MaskEngine`) and
Java/JNA binding as the JVM module, plus per-ABI native cores under `jniLibs`.

## Consume

```kotlin
dependencies {
    implementation(project(":kylinmask"))                  // local module
    // or the published asset:
    // implementation("ai.kylinlab:kylinmask-android:<v>@aar")
}
```

`net.java.dev.jna:jna:5.14.0@aar` is an `api` dependency: it carries
`libjnidispatch.so` for the device ABIs. This module ships only
`libkylinmask.so`.

The published `.aar` is a bare archive (no POM), so when consuming the asset
rather than the Gradle module, declare JNA yourself:
`implementation("net.java.dev.jna:jna:5.14.0@aar")`.

## Build

```bash
python3 scripts/build.py build --platform android-arm64 --allow-cross
mkdir -p wrappers/kotlin/android/src/main/jniLibs/arm64-v8a
cp build/android-arm64/release/stage/lib/libkylinmask.so \
   wrappers/kotlin/android/src/main/jniLibs/arm64-v8a/
gradle :kylinmask:assembleRelease      # with the Android SDK + AGP 8.6
```

`scripts/package_bindings.py --lang kotlin` assembles the published artifact
without a compiler:

```
kylinmask-<v>-kotlin-android-arm64.aar
├── AndroidManifest.xml
├── classes.jar                 # compiled Kotlin + Java binding
└── jni/arm64-v8a/libkylinmask.so
```

One ABI per asset today (`android-arm64`). A `jni/` entry for another ABI
appears only when that platform slug is built and published.

## Consumer sample

`samples/sampleAndroidKotlinTest` builds this module as `:kylinmask` and runs
`connectedAndroidTest` against it.
