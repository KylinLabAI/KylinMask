# sampleMacRustTest — consumer E2E app (cell L2, darwin, Rust thin -sys)

Standalone consumer crate: it links **only** the published kylinmask slice
restored by `kyart` into `test/e2e/vendor/kylinmask` (selected by
`KYLINMASK_VENDOR` + `KYLINMASK_PLATFORM`). It never touches the repo's
`core/`, `wrappers/` or `build/` trees. Expected values are the fixed literals
of the shared case set (`--cases`); nothing is recomputed.

## Binding

`src/main.rs` hand-declares the public C ABI of `vendor/include/kylinmask.h`
(Contract v2) and drives every case through it: `kylinmask_version`,
`kylinmask_create/destroy`, `kylinmask_mask_text` (UTF-8 + explicit byte
length), `kylinmask_mask_json`, `kylinmask_mask_batch` (pointer array +
`KylinMaskStringArray`), `kylinmask_last_error`, `kylinmask_free_string`,
`kylinmask_free_string_array`. `binding = "rust-sys"`.

## Deviation forced by an upstream packaging defect

The published `lib/darwin-x64/libkylinmask.dylib` carries the CI build host's
absolute path as its install name (verified: `otool -D`; dyld then reports
`Library not loaded` on any other host, and neither `ld -change` nor
`-dylib_file` can rewrite it at link time). A load-time
`cargo:rustc-link-lib=dylib=kylinmask` therefore cannot produce a runnable
consumer binary. Instead:

- `build.rs` still resolves the slice via `KYLINMASK_VENDOR` +
  `KYLINMASK_PLATFORM`, emits `cargo:rustc-link-search=native=…` and fails the
  build (panic) if the pinned dylib is missing;
- the binding loads the published dylib at runtime via `dlopen` from the
  vendor path (explicit `KYLINMASK_LIB` override supported, no fallback —
  which is exactly what case C08 asserts).

This must be revisited once upstream publishes `@rpath`-relative install names.

## Build & run

```bash
CARGO_TARGET_DIR=$PWD/../../../../../build/e2e/rust \
KYLINMASK_VENDOR=$PWD/../../vendor/kylinmask \
KYLINMASK_PLATFORM=darwin-x64 \
cargo build --release --offline

KYLINMASK_VENDOR=$PWD/../../vendor/kylinmask KYLINMASK_PLATFORM=darwin-x64 \
  ../../../../../build/e2e/rust/release/sample-mac-rust-test \
  --cases ../../cases/v1.json --out <out>/sampleMacRustTest.json \
  --report <out>/sampleMacRustTest.env.json

# negative mode (C08 no-fallback):
... sample-mac-rust-test ... --negative-missing-lib   # → C08 "load_failed", exit 0
```

Exit codes: 0 all cases ok · 1 functional failure · 2 environment/setup failure.
