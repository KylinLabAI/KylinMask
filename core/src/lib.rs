//! # KylinMask — high-performance cross-platform text masking SDK engine
//!
//! KylinMask is a native (Rust) text-masking kernel. All compute, performance
//! optimization, and rule management live here; every language binding is a
//! thin glue layer over the C-FFI surface exported by [`ffi`].
//!
//! ## Highlights
//! - SIMD-accelerated single-pass scanning via a combined regex prefilter.
//! - Precompiled rule pool — zero compile cost at runtime.
//! - Zero-copy, thread-local scratch buffers → lock-free concurrent masking.
//! - Chunked streaming for TB-scale payloads without full in-memory load.
//! - JSON-configurable rules with hot-reload (rebuild the engine, swap the Arc).
//! - Built-in rules: phone, id-card, email, bank-card, IP (+ opt-in
//!   name/address) and opt-in secret rules (github/gitlab tokens, OpenAI /
//!   Anthropic / AWS keys, SHA hex, URL credentials, api-key assignments).
//!
//! ## Example
//! ```
//! use kylinmask::Engine;
//! let eng = Engine::default();
//! let out = eng.mask_text("call 13812345678 or email me@a.com");
//! assert!(out.contains("138****5678"));
//! assert!(out.contains("m****@a.com"));
//! ```

pub mod buffer;
pub mod config;
pub mod engine;
pub mod error;
pub mod ffi;
pub mod masker;
pub mod rules;
pub mod stream;
pub mod structured;

pub use config::{builtin_rules, EngineConfig, MaskStrategyConfig, RuleConfig, StructuredConfig};
pub use engine::{Engine, HitStats};
pub use error::{MaskError, MaskErrorKind};
pub use masker::MaskStrategy;
pub use stream::StreamMasker;

/// Crate version (mirrors `CARGO_PKG_VERSION`).
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Convenience constructor for the default engine.
pub fn default_engine() -> Engine {
    Engine::default()
}
