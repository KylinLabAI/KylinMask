# examples/core_only_rust

Minimal demo for the **Rust core path**: depend on the `kylinmask` crate
directly (path dependency on `../../core`) and call the safe Rust API — no
wrapper, no C ABI, no shared library.

## Prerequisites

- A Rust toolchain (stable, edition 2021).

## Build & run

```bash
cd examples/core_only_rust
CARGO_TARGET_DIR=$(pwd)/../../build/host cargo run   # keep cargo output inside build/
```

The crate is standalone (empty `[workspace]` table) so the repo's root
workspace never builds it — build it explicitly from this directory.

## Expected output

```
联系 13812345678 或 13900001111  ->  联系 138****5678 或 139****1111
邮箱 alice.bob@example.com 收到  ->  邮箱 a****@example.com 收到
卡号 6217001234567890123 支付  ->  卡号 621700********90123 支付
core_only_rust demo PASSED
```

## API

Signatures for the safe Rust API are documented in the crate itself
(`core/src/lib.rs`); the C ABI equivalents live in
[core/include/kylinmask.h](../../core/include/kylinmask.h).
