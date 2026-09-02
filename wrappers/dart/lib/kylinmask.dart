/// KylinMask — Dart SDK.
///
/// Two engines implement [MaskEngine]:
///
/// * [FfiEngine] — `dart:ffi` binding over `libkylinmask` (the Rust core).
///   Byte-identical output with every other language SDK.
/// * [FallbackEngine] — pure-Dart fallback for platforms without the native
///   library (no `dart:ffi`, e.g. some web/mobile embedders). Covers
///   structured key-denylist masking and the builtin PII content subset;
///   output is byte-identical for the canonical fixture set.
///
/// [MaskEngine.create] tries the native engine first and falls back
/// automatically. Set `KYLINMASK_LIB` to force a specific library path.
library;

export 'src/engine.dart';
export 'src/fallback_engine.dart';
export 'src/ffi_engine.dart';
