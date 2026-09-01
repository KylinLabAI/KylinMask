//! examples/core_only_rust — minimal KylinMask usage via the Rust core.
//!
//! Demonstrates the zero-FFI path: depend on the `kylinmask` crate directly
//! (path dependency on ../../core) and call the safe Rust API — no wrapper,
//! no C ABI, no shared library.
//!
//! Build & run (see README.md):
//!   cd examples/core_only_rust
//!   cargo run

use kylinmask::Engine;

fn main() {
    let eng = Engine::default();

    let samples = [
        "联系 13812345678 或 13900001111",
        "邮箱 alice.bob@example.com 收到",
        "卡号 6217001234567890123 支付",
    ];

    for s in samples {
        println!("{s}  ->  {}", eng.mask_text(s));
    }

    // Sanity-check one golden output so the demo fails loudly if the core
    // contract ever drifts.
    assert_eq!(eng.mask_text(samples[0]), "联系 138****5678 或 139****1111");
    println!("core_only_rust demo PASSED");
}
