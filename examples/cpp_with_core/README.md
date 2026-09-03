# examples/cpp_with_core

Demo for the **prebuilt-library path**: compile and link against the
`libkylinmask` artifacts staged in `dist/packages/` by `scripts/package.py`,
calling the stable C ABI directly — the same path every language wrapper
(C++, Go, Java/JNA, Python/ctypes, Node/NAPI) builds on.

## Prerequisites

- Stage the packaged artifacts first (requires a Rust toolchain):

  ```bash
  python3 ../../scripts/package.py
  ```

  This creates `dist/packages/lib/` (shared/static libs) and
  `dist/packages/include/kylinmask.h`.
- A C++ compiler (`g++` or MSVC `cl`).

## Build & run (Linux / macOS)

```bash
cd examples/cpp_with_core
g++ main.cpp -o cpp_with_core \
  -I../../dist/packages/include \
  -L../../dist/packages/lib -lkylinmask
LD_LIBRARY_PATH=../../dist/packages/lib ./cpp_with_core   # Linux
```

Add `-Wl,-rpath,$PWD/../../dist/packages/lib` at link time if the shared lib
is not in the dynamic linker search path at runtime (macOS uses
`DYLD_LIBRARY_PATH` or `install_name_tool` instead).

## Build & run (Windows / MSVC)

```powershell
cd examples\cpp_with_core
cl /nologo /W4 /I..\..\dist\packages\include main.cpp ^
   /link /LIBPATH:..\..\dist\packages\lib kylinmask.lib
.\cpp_with_core.exe
```

(`kylinmask.lib` staged by `scripts/package.py` is the static library, so the
`.exe` runs without the DLL on `PATH`. With MinGW g++, link `-lkylinmask`
against `dist/packages/lib` and put the directory containing `kylinmask.dll`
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
