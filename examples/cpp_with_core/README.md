# examples/cpp_with_core

Demo for the **prebuilt-library path**: compile and link against the
`libkylinmask` artifacts staged in `build/<platform>/<config>/stage/` by `scripts/package.py`,
calling the stable C ABI directly — the same path every language wrapper
(C++, Go, Java/JNA, Python/ctypes, Node/NAPI) builds on.

## Prerequisites

- Stage the packaged artifacts first (requires a Rust toolchain):

  ```bash
  python3 ../../scripts/package.py
  ```

  This creates `build/<platform>/<config>/stage/lib/` (shared/static libs) and
  `build/<platform>/<config>/stage/include/kylinmask.h`.
- A C++ compiler (`g++` or MSVC `cl`).

## Build & run (Linux / macOS)

```bash
cd examples/cpp_with_core
# The binary goes into build/ too — never leave it in the source tree.
mkdir -p ../../build/<platform>/<config>/test
g++ main.cpp -o ../../build/<platform>/<config>/test/cpp_with_core \
  -I../../build/<platform>/<config>/stage/include \
  -L../../build/<platform>/<config>/stage/lib -lkylinmask \
  -Wl,-rpath,'$ORIGIN/lib'
mkdir -p ../../build/<platform>/<config>/test/lib
cp ../../build/<platform>/<config>/stage/lib/libkylinmask.so \
   ../../build/<platform>/<config>/test/lib/            # Linux
../../build/<platform>/<config>/test/cpp_with_core
```

Use `-Wl,-rpath,@loader_path/lib` on macOS and copy `libkylinmask.dylib` into the
sibling `lib/` directory. The executable-relative loader path is baked at link
time; no loader-path environment variable is used.

## Build & run (Windows / MSVC)

```powershell
cd examples\cpp_with_core
if not exist ..\..\build\<platform>\<config>\test mkdir ..\..\build\<platform>\<config>\test
cl /nologo /W4 /I..\..\build\<platform>\<config>\stage\include main.cpp ^
   /Fe:..\..\build\<platform>\<config>\test\cpp_with_core.exe ^
   /link /LIBPATH:..\..\build\<platform>\<config>\stage\lib kylinmask.lib
..\..\build\<platform>\<config>\test\cpp_with_core.exe
```

(`kylinmask.lib` staged by `scripts/package.py` is the static library, so this
`.exe` needs no DLL. A dynamically linked consumer copies `kylinmask.dll` beside
the executable instead of adding a directory to `PATH`.)

## Expected output

```
version: kylinmask/0.1.0
联系 13812345678 或 13900001111
邮箱 a****@c.com
卡号 621700********90123
cpp_with_core demo PASSED
```

The demo exits `0` on success and `1` on any engine/contract error.

## API

Signatures for every exported symbol are documented in
[core/include/kylinmask.h](../../core/include/kylinmask.h).
