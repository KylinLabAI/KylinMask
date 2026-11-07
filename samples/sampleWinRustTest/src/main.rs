//! sampleWinRustTest — Windows consumer of the thin Rust façade.
//!
//! `wrappers/rust`'s build script finds the staged import library
//! (`kylinmask.dll.lib`, renamed for rustc), and `kylinmask.dll` resolves
//! through PATH at run time — scripts/e2e.py prepends the stage lib directory.
//!
//! The case suite is SHARED with the macOS reference sample (one source of
//! truth) so the two platform gates cannot drift apart.
include!("../../sampleMacRustTest/src/main.rs");
