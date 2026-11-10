# sampleOhosArkTSTest — consumer E2E app, cell P6 (ohos-arm64, ArkTS)

Minimal DevEco/hvigor project that consumes the published KylinMask bytes as a
**strict external consumer** and runs the shared case set `C01–C06` from
[`../../cases/v1.json`](../../cases/v1.json) (fixed golden literals — this app
never recomputes an expected value). No masking logic lives here:
`entry/src/main/ets/cases/E2ECases.ets` only dispatches to the SDK and compares.

## Vendor slot requirements (IMPORTANT — unpublished)

- The ArkTS wrapper slot is **not yet published** to KylinArtifacts: there is
  currently no `arkts` slot in `test/e2e/kylinartifacts.json`, and
  `../../vendor/kylinmask/` carries no `arkts/` directory today. The entry
  module therefore declares `"@kylinlab/kylinmask": "file:../../../vendor/kylinmask/arkts"`
  in `entry/oh-package.json5` — the path the published slot will occupy after
  `kyart install --frozen`. Until that slot ships, `ohpm install` fails and the
  cell is an **explicit skip** (matrix note in `../../README.md`), never a
  silent green.
- The published arkts slot is a HAR that **carries**
  `libs/arm64-v8a/libkylinmask_napi.so` — the NAPI bridge with the ohos-arm64
  core linked in statically (a HAP loads native code only from its own
  package). The core slice itself follows the
  `../../vendor/kylinmask/lib/ohos-arm64/` convention once that platform slot
  is restored by `kyart install --frozen`.
- API idioms mirror the (unpublished) wrapper's facade
  (`wrappers/arkts/src/main/ets/KylinMask.ets`): `MaskEngine.version()`,
  `new MaskEngine()`, `mask`, `maskJson`, `maskBatch`, `destroy`. Errors
  surface as thrown `Error` objects carrying `kylinmask_last_error()` — the
  documented numeric ABI code (5 = `KYLINMASK_ERR_UNSUPPORTED` for C05) is
  asserted case-side.

## Layout

```
sampleOhosArkTSTest/
├── AppScope/                       # app.json5, app icon
├── build-profile.json5             # products + entry targets (default, ohosTest)
├── oh-package.json5                # hypium devDependency
├── hvigorfile.ts / hvigor/         # hvigor build wiring
└── entry/
    ├── oh-package.json5            # file dep on the (unpublished) vendor arkts slot
    └── src/main/ets/
        │   cases/E2ECases.ets      # C01–C06 engine + canonical payload/report builders
        │   entryability/EntryAbility.ets
        │   pages/Index.ets         # "Run all" button + result list (viewer)
    └── src/ohosTest/ets/
            test/Ability.test.ets   # hypium suite: one test per case + payload write
            testability/… testrunner/…
```

## Build & run

On a host with DevEco Studio (hvigor + `ohpm` + `hdc`) and an **arm64** OHOS
device/emulator — after `kyart install --frozen` has restored the arkts slot:

```bash
ohpm install --all                       # resolves @kylinlab/kylinmask + @ohos/hypium
hvigorw assembleHap                      # targets: entry@default, entry@ohosTest
hdc install -r entry/build/default/outputs/default/*.hap
hdc install -r entry/build/default/outputs/*/entry-ohosTest-signed.hap
hdc shell aa test -b ai.kylinlab.kylinmask.e2e -m entry_test \
    -s unittest OpenHarmonyTestRunner
```

No signing config ships in `build-profile.json5`: add the host's own signing
material (DevEco: *Project Structure → Signing Configs*) — a host-setup step,
not an app defect. There is **no local build possible** on a non-OHOS host; the
ArkTS sources are written to be hvigor-compiled and were not compiled here.

## Result payload & collection

- `entry/src/ohosTest/ets/test/Ability.test.ets` runs `E2ECases.runAll()` once
  and writes into the app files dir:
  - `<filesDir>/kylinmask_e2e_results.json` — the canonical payload
    `{"results":[{"case_id","ok","error_code","value"}...]}` (UTF-8, sorted
    keys, compact), byte-compared against `../../golden/v1.json` by
    `compare.py`;
  - `<filesDir>/kylinmask_e2e_report.json` — environment report
    (`product`, `sdk_version: v0.1.0-rc4`, `resolved_version`, `platform:
    ohos-arm64`, `language: arkts`, `binding: napi`, `native_loaded` **asserted**
    from the C02 outcome, `device: <productModel>`, `runner: instrumented`).
- The same bytes are printed to the `aa test` log between
  `E2E_RESULTS_BEGIN/END` and `E2E_REPORT_BEGIN/END` markers.
- Exit/pass semantics: every hypium test green = pass; any case mismatch fails
  its named test (`case C05` etc.) = functional/conformance failure.
- Mobile cell: no `--negative-missing-lib` mode (no library-path override on
  OHOS) — `native_loaded: true` is asserted in the report instead.

## Cases (golden literals from cases/v1.json)

| id | dispatch | expected value |
|---|---|---|
| C01 | `version()` after a clean create/destroy | `kylinmask/0.1.0` |
| C02 | `mask("联系 13812345678 或 13900001111")` | `联系 138****5678 或 139****1111` |
| C03 | `mask("电话 13812345678・邮箱 a.b@c.com café ☕")` | `电话 138****5678・邮箱 a****@c.com café ☕` |
| C04 | `maskBatch([...])` joined with U+001F | `138****5678␟␟a␟xxx…(308)…␟联系 139****1111` |
| C05 | `maskJson('{"a":1}')` on a default engine → error | `5` (code 5, non-empty message, engine still usable) |
| C06 | 100× create → mask → destroy | `100` |
