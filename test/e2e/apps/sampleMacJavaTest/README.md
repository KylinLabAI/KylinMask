# sampleMacJavaTest — matrix cell L3 (darwin-x64, Java / JNA)

Consumer E2E app: a single-file JVM client (`Main.java`, no package, no build
system) that acts as a strict **external** consumer of the published KylinMask
bytes. It proves the `java-any` slot on a server JVM: JNA binding + native
`libkylinmask.dylib` resolution (darwin-x64 core slice assembled next to the
jar), fully independent of Android/Kotlin.

## Vendor slot (must be restored before the cell runs)

```
test/e2e/vendor/kylinmask/
├── java/kylinmask-java-*.jar      ← java-any slot: JVM jar built from wrappers/java
└── lib/darwin-x64/libkylinmask.*  ← core slice; the binding auto-discovers it
                                    (jna.library.path) relative to the jar
```

- Restore with `kyart install --frozen` from `test/e2e/` (offline hosts report
  the cell as an explicit skip — the jar is not in this machine store).
- The binding's declared JNA dependency is `net.java.dev.jna:jna:5.14.0`; the
  consumer puts that jar on the classpath itself (the slot carries no JNA).

## How to run

```bash
cd test/e2e/apps/sampleMacJavaTest

# standalone (adapt the JNA jar path to where you have jna-5.14.0.jar):
java -cp .:$HOME/.m2/repository/net/java/dev/jna/jna/5.14.0/jna-5.14.0.jar:'../../vendor/kylinmask/java/*' \
  Main.java --cases ../../cases/v1.json \
            --out /tmp/kylinmask-e2e/java-out.json \
            --report /tmp/kylinmask-e2e/java-report.json

# via the suite harness (`python3 test/e2e/scripts/run.py --app sampleMacJavaTest`):
# run.py invokes `java Main.java --cases ... --out ... --report ...` with
# VENDOR_DIR set; it inherits the environment, so export the classpath first:
export CLASSPATH=.:$HOME/.m2/repository/net/java/dev/jna/jna/5.14.0/jna-5.14.0.jar
```

JNA must resolve `com.sun.jna.*` at compile time (source-file mode compiles
`Main.java` in memory), so the classpath is mandatory — without it the JVM
exits with compile errors, which the cell counts as a failure, not a skip.

## CLI & exit codes

```
--cases <path-to-test/e2e/cases/v1.json>   required
--out   <result.json>                      required — canonical payload (compared)
--report <env-report.json>                 required — environment report (never compared)
--negative-missing-lib                     C08 no-fallback run
```

- Exit `0` — every case of the current mode passed.
- Exit `1` — functional/conformance failure (a case `ok:false`).
- Exit `2` — environment/setup failure (bad CLI, unreadable cases, vendor
  slot missing, native lib did not load in default mode).

Default mode runs the `default` cases (C01–C06); `--negative-missing-lib`
runs only the `negative-missing-lib` case (C08) and its payload contains only
that row. In negative mode the app points JNA's `Native.load` at a nonexistent
`libkylinmask` path under the vendor dir: `UnsatisfiedLinkError` is the
expected outcome (`ok:true`, value `load_failed`); any fallback or silent
success is `ok:false` / exit `1`. The negative report records
`native_loaded:false` (this run deliberately never loads the real lib), and
the `native_loaded:false → exit 2` rule applies to default mode only.

## Public API surface used

From the published jar (`ai.kylinlab.kylinmask.KylinMask`, JNA over the C-ABI):

- `KylinMask.version()` — C01 resolved version.
- `KylinMask.Lib.INSTANCE.kylinmask_last_error()` — C01 guard (empty after a
  clean create); `Lib` is the binding's public JNA interface.
- `new KylinMask.Engine(null)` — default (built-in rules) engine;
  `mask(String)`, `maskBatch(List<String>)`, `destroy()`.
- `maskJson(String)` throws `KylinMaskError` on a non-structured engine — C05
  maps that documented failure to error code `5` and re-masks once to prove
  the engine stays usable.
- `com.sun.jna.Native.load(path, KylinMask.Lib.class)` — C08 negative load.
