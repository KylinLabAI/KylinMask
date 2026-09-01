# Changelog

All notable changes to KylinMask are documented here. This project follows
semantic versioning (`MAJOR.MINOR.PATCH`).

## [1.0.0] — 2026-09-01

### Added
- Initial production release of the KylinMask text-masking SDK engine.
- Rust core engine with SIMD-accelerated single-pass scanning, precompiled
  rule pool, thread-local buffer pool (lock-free hot path), and chunked
  streaming masker with overlap-carry for cross-chunk matches.
- Stable C-FFI surface (`libkylinmask`) exporting 14 functions covering
  create/destroy, single & batch masking, streaming, and hit statistics.
- Built-in rules: phone, id-card, email, bank-card, IP (enabled) plus
  name/address (opt-in). JSON-configurable custom rules with hot-reload.
- Official multi-language SDKs: Rust (native), C++ (RAII header), Python
  (ctypes), Node-TS (NAPI addon) — all verified by smoke tests; Go (cgo) and
  Java (JNA) source-complete with build instructions.
- CI pipeline (`ci.yml`): fmt/clippy gate, 3-OS test matrix, shared-lib build
  and language-binding smoke tests. Release pipeline (`release.yml`): tag `v*`
  → cross-platform lib build → GitHub Release with artifacts → optional Gitee
  mirror. `cleanup.yml` removes stale prereleases after a publish.
