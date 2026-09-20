# KylinMask — Java SDK (server integration)

Pure-Java JNA binding over the C-ABI core (`KylinMask.java`). This is the
**server-side** JVM package — no Kotlin, no Android specifics. The
**Android-oriented** Kotlin package lives in [`../kotlin`](../kotlin) and ships
`kylinmask-<v>-kotlin-any.tar.gz`; this module ships `kylinmask-<v>-java-any.tar.gz`.

## Layout

```
wrappers/java/
├── build.gradle.kts        # standalone Java (JNA) module
├── settings.gradle.kts
└── src/
    └── main/java/ai/kylinlab/kylinmask/KylinMask.java   # JNA binding
```

## Build & test

```bash
python3 scripts/build.py build        # repo root -> build/<platform>/release/stage/lib
cd wrappers/java
gradle test -PkylinmaskLibDir=../../build/<platform>/release/stage/lib
```

## Packaging

`scripts/package_bindings.py --lang java` builds this module and emits
`kylinmask-<v>-java-any.tar.gz`, which bundles the core lib for every platform
under `lib/<platform>/` next to the jar. The jar auto-discovers the right core
lib for the current runtime target (see `KylinMask.java`'s static initializer),
so a server on any supported OS/arch just needs this one package.

## Quick start

```java
import ai.kylinlab.kylinmask.KylinMask;

KylinMask.Engine engine = new KylinMask.Engine(null);   // default config
String masked = engine.mask("电话 13812345678");          // -> "电话 138****5678"
```

`maskJson`, `maskBatch`, `stream`, and `stats` are also available on `Engine`.
