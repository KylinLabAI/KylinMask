import 'ffi_engine.dart';

/// The masking engine contract implemented by the native (FFI) engine.
abstract class MaskEngine {
  /// Create a native FFI engine over `libkylinmask` (the Rust core).
  ///
  /// Throws [StateError] if the native library cannot be loaded — a missing core
  /// is a hard failure, not a silent pure-Dart fallback.
  static MaskEngine create({String? configJson}) {
    return FfiEngine(configJson: configJson);
  }

  /// Whether this engine wraps the native `libkylinmask` core.
  bool get isNative;

  /// Content-based masking of free text (PII rules).
  String mask(String text);

  /// Structured (key-based) masking of a JSON string. Requires an engine
  /// created with a structured config; throws [UnsupportedError] when the
  /// engine has no structured config and [FormatException] on invalid JSON.
  /// Keys are re-serialized in sorted order — the byte-identical contract
  /// shared by every KylinMask SDK.
  String maskJson(String json);

  /// Mask a batch of texts (one FFI round-trip on the native engine).
  List<String> maskBatch(List<String> texts);
}
