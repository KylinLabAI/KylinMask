# KylinMask — ArkTS (OpenHarmony) wrapper

Thin ArkTS facade over the KylinMask core for OpenHarmony / HarmonyOS (Stage
model). All masking happens in the Rust core: this package only marshals
arguments and owns the native handles.

```
libkylinmask_napi.so  ←  native/kylinmask_napi.c  ←  core C ABI (kylinmask.h)
        ↑
src/main/ets/KylinMask.ets   (facade: MaskEngine / MaskStream)
```

## Layout

| Path | What it is |
| --- | --- |
| `src/main/ets/KylinMask.ets` | The facade (`MaskEngine`, `MaskStream`, `EngineStats`) |
| `src/main/ets/index.ets` | Package entry (re-exports the facade) |
| `native/kylinmask_napi.c` | NAPI bridge over the C ABI (compiled per ABI) |
| `oh-package.json5` | HAR manifest (`@kylinlab/kylinmask`) |
| `src/main/module.json5` | HAR module declaration |
| `libs/<abi>/libkylinmask_napi.so` | Bridge binary, added by the packager (not in git) |

## Building

The core is built first (the bridge links it statically — the core has no
SONAME, so a shared link would embed a build-time path in `DT_NEEDED`):

```bash
python scripts/build.py build --platform ohos-arm64 --lang rust --allow-cross
python scripts/build.py build --platform ohos-arm64 --lang arkts --allow-cross
```

`--lang arkts` compiles `native/kylinmask_napi.c` for `aarch64-linux-ohos` with
the OHOS SDK's clang and stages the result at
`build/ohos-arm64/release/pkg/arkts/arm64-v8a/libkylinmask_napi.so`. The SDK is
located by `scripts/package.py` (`OHOS_SDK_ROOT`, `~/dev-tools/ohos-sdk`, or a
DevEco Studio install). A host without it SKIPS the step — the module only runs
on a device, so that is a deferred verification, never a masked defect.

The `.ets` facade is source: hvigor compiles it when a project depends on this
HAR, so there is nothing to build here for it.

## Packaging

```bash
python scripts/package_bindings.py --lang arkts
# -> build/dist/kylinmask-<version>-arkts-ohos-arm64.tgz
```

The archive is a HAR: `oh-package.json5` (release version injected),
`src/main/module.json5`, `src/main/ets/*.ets`, `hvigorfile.ts`,
`build-profile.json5`, `native/` (bridge source) and
`libs/arm64-v8a/libkylinmask_napi.so`.

## Usage

```ts
import { MaskEngine } from '@kylinlab/kylinmask';

const engine = new MaskEngine();                      // builtin PII rules
const masked = engine.mask('联系 13812345678');        // 联系 138****5678
const stats = engine.stats();                         // { total, rules: [...] }
engine.destroy();

const stream = engine.stream();                       // incremental masking
```

`MaskEngine(configJson?)` takes the same profile JSON as every other wrapper;
`version()`, `defaultConfig()`, `mask`, `maskJson`, `maskBatch`, `stats`,
`stream` and `destroy` mirror the C ABI one-to-one.

## Notes

* Handles cross the language boundary as `bigint` (the C ABI's opaque pointer),
  so nothing in ArkTS reinterprets native memory. `destroy()` is idempotent; any
  use after it throws.
* The HAR deliberately **carries** `libs/<abi>/libkylinmask_napi.so` (like the
  Android AAR): a HAP loads native code only from its own package, so the core
  is linked into the bridge. Every other wrapper ships thin source.
* The on-device proof is `samples/sampleOhosArkTsTest` (hypium suite, one test
  per manifest case) driven by
  `python scripts/build.py test --platform ohos-arm64 --lang arkts`.
