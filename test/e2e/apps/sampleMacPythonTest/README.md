# sampleMacPythonTest — consumer E2E app (cell L1, darwin, python ctypes)

Standalone consumer script: it imports **only** the published python-any slot
from the kyart-restored vendor tree (`sys.path` gets `VENDOR_DIR/python`) and
resolves the core dylib through the binding's loader (`KYLINMASK_LIB`, set by
the suite runner; computed from `VENDOR_DIR` when unset). It never touches the
repo's `core/`, `wrappers/` or `build/` trees. Expected values are the fixed
literals of the shared case set (`--cases`); nothing is recomputed.
`binding = "ctypes"`.

## Run (after the pinned python-any slot is restored)

```bash
VENDOR_DIR=$PWD/../../vendor/kylinmask \
KYLINMASK_LIB=$VENDOR_DIR/lib/<os-arch>/libkylinmask.dylib \
  python3 main.py --cases ../../cases/v1.json --out <out>/sampleMacPythonTest.json \
  --report <out>/sampleMacPythonTest.env.json

# negative mode (C08 no-fallback):
... python3 main.py ... --negative-missing-lib
```

Exit codes: 0 all cases ok · 1 functional failure · 2 environment/setup failure.

## Case mapping (published wrapper public API)

- C01 `kylinmask.version()` + fresh default `Engine` + empty `kylinmask.last_error()`
- C02/C03 `Engine.mask` (fixed UTF-8 inputs)
- C04 `Engine.mask_batch` joined with U+001F
- C05 `Engine.mask_json` on a default engine → must raise `KylinMaskError`,
  leave a non-empty `kylinmask.last_error()`, and the engine must still mask
  afterwards. The published ctypes wrapper does not surface the numeric FFI
  code on the exception, so the documented code from the case set (`5`) is
  recorded once the failure contract holds (a future `code`/`error_code`
  attribute on the exception is picked up automatically).
- C06 100× `Engine()` → `mask` → destroy (the wrapper releases the handle in
  `Engine.__del__`).
- C08 `--negative-missing-lib`: re-executes `sys.executable -c "import
  kylinmask"` with `KYLINMASK_LIB`/`PYTHON_KYLINMASK_LIB` pointed at
  `<vendor>/lib/<os-arch>/does-not-exist.dylib`; a hard import error is the
  expected outcome (C08 `load_failed`, exit 0), any silent success is a
  functional failure (exit 1).

## Verification status on this host

The published python-any slot is NOT present in the vendor tree on this
offline host (only ts/dart/go + core slices were restorable), so this app was
verified by careful reading only (import path, `ctypes` lib resolution
contract, exception/API shape per the published wrapper documentation).
**Local verification requires the published python-any slot** to be restored
(`kyart install --frozen` with KylinArtifacts access); the suite runner marks
the cell as an explicit skip until then.
