# sampleOhosArkTsTest — OpenHarmony ArkTS app-level E2E sample

Stage-model HAP plus an `ohosTest` hypium suite consuming the published ArkTS
SDK (`wrappers/arkts`, packaged as `kylinmask-<v>-arkts-ohos-arm64.tgz`). The
HAR carries `libs/arm64-v8a/libkylinmask_napi.so` — the NAPI bridge with the
`ohos-arm64` core linked in statically. A HAP loads native code only from its
own package, so this is the same delivery-form exception as the Android AAR.

No masking logic lives here — `E2ECases.ets` only drives `MaskEngine`.

## Layout

```
samples/sampleOhosArkTsTest/
├── AppScope/                  # app.json5, icon, app-level rawfile (profiles)
├── build-profile.json5        # products + the entry module's two targets
├── oh-package.json5           # hypium devDependency
├── entry/src/main/            # EntryAbility, ArkUI page, E2ECases, rawfile
├── entry/src/ohosTest/        # TestAbility, OpenHarmonyTestRunner, hypium tests
└── entry/oh-package.json5     # depends on file:../../../wrappers/arkts
```

## Run

On a host with DevEco Studio (hvigor + `hdc`) and an **arm64** OHOS
device/emulator:

```bash
python scripts/build.py build --platform ohos-arm64 --lang rust --allow-cross
python scripts/build.py build --platform ohos-arm64 --lang arkts --allow-cross
python scripts/build.py test  --platform ohos-arm64 --lang arkts --strict
# nightly: KYLINMASK_E2E_ARGS="--nightly" python scripts/build.py test ...
```

The runner copies the staged bridge into `entry/libs/arm64-v8a/` and the
`lite`/`logger-v1` profiles into both rawfile roots (AppScope for the suite's
app context, entry for the ArkUI page), then:

1. `ohpm install --all` (fetches `@ohos/hypium`; skipped when `ohpm` is absent),
2. `hvigorw assembleHap` for `entry@default` and `entry@ohosTest`,
3. `hdc install -r` both HAPs,
4. `hdc shell aa test -b ai.kylinlab.kylinmask.sample -m entry_test -s unittest
   OpenHarmonyTestRunner`,

and maps the failing case ids back to `test/e2e/cases.json`.

The hypium suite always runs the full manifest set (nightly cases included) —
the harness decides what to report, so `aa test` needs no extra parameters.

## Signing

`build-profile.json5` ships no signing config: a device install needs either the
host's own signing material added to `signingConfigs` (DevEco: *Project
Structure → Signing Configs → Automatically generate signature*) or a
permissive device image. That is a host-setup step, not a sample defect.

## Deferred on non-OHOS hosts

No `hdc` target means no arm64 runtime, and without the OHOS SDK the bridge
cannot be linked at all. The runner records the measured `hdc list targets`
count (or the missing DevEco tool) as the skip reason in non-strict mode and
fails `--strict`; the deferred evidence is listed in the plan.
