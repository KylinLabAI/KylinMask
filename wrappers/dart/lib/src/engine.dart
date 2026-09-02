import 'fallback_engine.dart';
import 'ffi_engine.dart';

/// The masking engine contract shared by the native (FFI) and pure-Dart
/// fallback engines.
abstract class MaskEngine {
  /// Create an engine from an optional JSON config (e.g. a profile such as
  /// `configs/profiles/logger-v1.json`). Tries the native FFI engine first;
  /// if `libkylinmask` cannot be loaded, uses the pure-Dart fallback engine.
  static MaskEngine create({String? configJson}) {
    try {
      return FfiEngine(configJson: configJson);
    } catch (_) {
      return FallbackEngine(configJson: configJson);
    }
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
