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
  -L../../build/<platform>/<config>/stage/lib -lkylinmask
LD_LIBRARY_PATH=../../build/<platform>/<config>/stage/lib \
  ../../build/<platform>/<config>/test/cpp_with_core   # Linux
```

Add `-Wl,-rpath,$PWD/../../build/<platform>/<config>/stage/lib` at link time if the shared lib
is not in the dynamic linker search path at runtime (macOS uses
`DYLD_LIBRARY_PATH` or `install_name_tool` instead).

## Build & run (Windows / MSVC)

```powershell
cd examples\cpp_with_core
if not exist ..\..\build\<platform>\<config>\test mkdir ..\..\build\<platform>\<config>\test
cl /nologo /W4 /I..\..\build\<platform>\<config>\stage\include main.cpp ^
   /Fe:..\..\build\<platform>\<config>\test\cpp_with_core.exe ^
   /link /LIBPATH:..\..\build\<platform>\<config>\stage\lib kylinmask.lib
..\..\build\<platform>\<config>\test\cpp_with_core.exe
```

(`kylinmask.lib` staged by `scripts/package.py` is the static library, so the
`.exe` runs without the DLL on `PATH`. With MinGW g++, link `-lkylinmask`
against `build/<platform>/<config>/stage/lib` and put the directory containing `kylinmask.dll`
on `PATH`.)

## Expected output

```
version: kylinmask/1.1.0
联系 13812345678 或 13900001111
邮箱 a****@c.com
卡号 621700********90123
cpp_with_core demo PASSED
```

The demo exits `0` on success and `1` on any engine/contract error.

## API

Signatures for every exported symbol are documented in
[core/include/kylinmask.h](../../core/include/kylinmask.h).
