# KylinMask — Python SDK

Zero-dependency `ctypes` binding over the C-FFI core (`libkylinmask`). Pure glue:
no masking logic lives here — the Rust core in `core/` is the only compute layer,
so output is byte-identical to every other language SDK.

## Install

The binding is source-only (nothing to compile). Build the core once, then put
this directory on the import path:

```bash
python3 scripts/build.py build # -> build/<platform>/release/
                               #    libkylinmask.so (Linux) / libkylinmask.dylib (macOS)
                               #    kylinmask.dll (Windows — no `lib` prefix)
export PYTHONPATH=wrappers/python
```

The loader resolves the core in this order: `PYTHON_KYLINMASK_LIB` (explicit
path), the assembled version root (`../lib/<platform>/` next to the package),
then the system loader path. There is NO bundled fallback — the package is
thin and never embeds the core, so a missing core binary is a hard import
error.
`scripts/local.py test --lang python` sets `PYTHON_KYLINMASK_LIB` to
`build/<platform>/release/<lib>` automatically — `build/` is the repo's only
artifact root, there is no `target/`. You can also point it directly:

```bash
export KYLINMASK_LIB=/path/to/libkylinmask.so      # Linux
export KYLINMASK_LIB=/path/to/libkylinmask.dylib   # macOS
```

```powershell
$env:PYTHON_KYLINMASK_LIB = "build\windows-x64\release\kylinmask.dll"   # Windows
```

## Usage

```python
from kylinmask import Engine

eng = Engine()                                   # built-in default rules
eng.mask("电话 13812345678 或 a.b@c.com")
# -> '电话 138****5678 或 a****@c.com'

eng.mask_batch(["13812345678", "13900001111"])   # -> ['138****5678', '139****1111']

st = eng.stream()                                # chunked streaming
st.push("A" * 200 + "138")
st.push("12345678尾")
st.finish()

eng.stats()                                      # -> {'total': 5, 'rules': {...}}
```

Content rules can be replaced with a custom config:

```python
cfg = '{"include_builtin":false,"rules":[{"name":"word","pattern":"SECRET",' \
      '"strategy":{"keep_first":0,"keep_last":0,"mask_char":"#","mask_len":6}}]}'
Engine(cfg).mask("this is SECRET data")          # -> 'this is ###### data'
```

## Structured (key-based) JSON masking

`mask_json()` walks a JSON document recursively and replaces the whole value of
every key matching a case-insensitive deny-list. It requires an engine created
with a `structured` config, e.g. the bundled `logger-v1` profile:

```python
with open("configs/profiles/logger-v1.json", encoding="utf-8") as f:
    log = Engine(f.read())

log.mask_json('{"token":"abc"}')
# -> '{"token":"***"}'
log.mask_json('{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}')
# -> '{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}'
```

Notes:

- **Output keys are re-serialized in sorted order**, so the result is
  byte-identical to every SDK that exposes structured masking (Python, C++,
  Swift, Java, Kotlin, Dart, js-lite, Go and Node).
- `RuntimeError` is raised when the engine has **no structured config** or when
  the input is **not valid JSON**. The FFI reports both cases as `NULL`, so the
  input is never echoed back unmasked.
- `logger-v1` sets `"include_builtin": false`, so `log.mask()` applies no
  content rules — only key-based masking is active for that engine.

## Tests

```bash
python3 scripts/build.py build
python test/integration/python/test_kylinmask.py
# or: python scripts/local.py test --lang python
```

`scripts/local.py test` also runs the cross-language conformance fixtures
(`test/tools/conformance.py --lang python`).
