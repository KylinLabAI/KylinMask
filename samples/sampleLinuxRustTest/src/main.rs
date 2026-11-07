//! sampleLinuxRustTest — Linux consumer of the thin Rust façade.
//!
//! `wrappers/rust`'s build script finds the staged `libkylinmask` (rpath for the
//! shared object is set by cargo/e2e.py).
//!
//! The case suite is SHARED with the macOS reference sample (one source of
//! truth) so the two platform gates cannot drift apart.
include!("../../sampleMacRustTest/src/main.rs");
