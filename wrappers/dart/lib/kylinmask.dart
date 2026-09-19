/// KylinMask — Dart SDK.
///
/// [FfiEngine] is a `dart:ffi` binding over `libkylinmask` (the Rust core).
/// Byte-identical output with every other language SDK. The native library must
/// be available at runtime (see [FfiEngine] for the lookup order); there is no
/// pure-Dart fallback.
library;

export 'src/engine.dart';
export 'src/ffi_engine.dart';
