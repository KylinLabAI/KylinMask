# sampleMacCppTest — C++17 consumer of the KylinMask SDK

Minimal out-of-tree consumer. It contains **no masking logic**; every case
forwards raw input to the core through the header-only C++ façade
(`wrappers/cpp/include/kylinmask.hpp`).

## Build & run (macOS)

```bash
g++ -std=c++17 -O2 \
  -I wrappers/cpp/include -I build/darwin-arm64/release/stage/include \
  samples/sampleMacCppTest/main.cpp \
  -L build/darwin-arm64/release/stage/lib -lkylinmask \
  -Wl,-rpath,$(pwd)/build/darwin-arm64/release/stage/lib \
  -o build/e2e/darwin-arm64/sample
./build/e2e/darwin-arm64/sample --all
```

Or through the harness (recommended, also works on Windows/Linux):

```bash
python3 scripts/e2e.py --lang cpp --nightly
python3 scripts/e2e.py --lang cpp --case E2E-04
```

`--lib <path>` is accepted for CLI parity but this sample links at build time,
so the runtime-loader-only cases (E2E-03, E2E-34) are reported as skipped.

Output is one NDJSON object per case (`case`, `ok`, `expected`, `actual`, `err`,
`lib`, `version`); `scripts/e2e.py` diffs it against
[`test/e2e/cases.json`](../../test/e2e/cases.json). Exit codes: 0 pass, 1
assertion mismatch, 2 native load/ABI failure, 3 misuse.
