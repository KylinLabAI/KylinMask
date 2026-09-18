import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:ffi/ffi.dart';

import 'engine.dart';

/// Native (FFI) engine: `dart:ffi` binding over `libkylinmask`, the Rust
/// C-FFI core. Pure glue — no masking logic lives here.
///
/// `kylinmask_stats` / streaming are not part of the Dart [MaskEngine]
/// contract (the pure-Dart fallback and the abstract do not expose them), so
/// this engine implements only `mask` / `maskJson` / `maskBatch`.
final class FfiEngine implements MaskEngine {
  @override
  bool get isNative => true;

  static final DynamicLibrary? _lib = _load();

  static DynamicLibrary? _load() {
    // Rust cdylib naming: `kylinmask.dll` on Windows, `libkylinmask.so`
    // on Linux/Android, `libkylinmask.dylib` on macOS.
    const names = <String>[
      'libkylinmask.dll', // Windows (custom builds sometimes keep the prefix)
      'kylinmask.dll', // Windows default cdylib name
      'libkylinmask.so', // Linux / Android
      'libkylinmask.dylib', // macOS
    ];
    final candidates = <String>[];
    final env = Platform.environment['KYLINMASK_LIB'];
    if (env != null && env.isNotEmpty) candidates.add(env);
    for (final sub in const [
      '../../target/release',
      '../../target/debug',
      '../../../target/release',
      '../../../target/debug',
    ]) {
      for (final name in names) {
        candidates.add('$sub/$name');
      }
    }
    candidates.addAll(names);
    for (final c in candidates) {
      try {
        return DynamicLibrary.open(c);
      } catch (_) {
        continue;
      }
    }
    // iOS-style statically linked builds.
    try {
      final l = DynamicLibrary.process();
      l.lookup<NativeFunction<Void Function()>>('kylinmask_version');
      return l;
    } catch (_) {}
    return null;
  }

  /// Whether the native library is loadable on this platform.
  static bool get isSupported => _lib != null;

  FfiEngine({String? configJson}) {
    final lib = _lib;
    if (lib == null) {
      throw StateError(
          'libkylinmask not found; set KYLINMASK_LIB or build with `cargo build --release`');
    }
    _createFn = lib
        .lookup<NativeFunction<Pointer<Void> Function(Pointer<Utf8>, Uint64, Pointer<Int32>)>>(
            'kylinmask_create')
        .asFunction<Pointer<Void> Function(Pointer<Utf8>, int, Pointer<Int32>)>();
    _destroyFn = lib
        .lookup<NativeFunction<Void Function(Pointer<Void>)>>('kylinmask_destroy')
        .asFunction<void Function(Pointer<Void>)>();
    _maskTextFn = lib
        .lookup<NativeFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>, Uint64, Pointer<Int32>)>>(
            'kylinmask_mask_text')
        .asFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>, int, Pointer<Int32>)>();
    _maskJsonFn = lib
        .lookup<NativeFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>, Uint64, Pointer<Int32>)>>(
            'kylinmask_mask_json')
        .asFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>, int, Pointer<Int32>)>();
    _freeStringFn = lib
        .lookup<NativeFunction<Void Function(Pointer<Utf8>)>>('kylinmask_free_string')
        .asFunction<void Function(Pointer<Utf8>)>();
    _maskBatchFn = lib
        .lookup<NativeFunction<KylinMaskStringArray Function(
            Pointer<Void>, Pointer<Pointer<Utf8>>, Pointer<Uint64>, Uint64, Pointer<Int32>)>>(
            'kylinmask_mask_batch')
        .asFunction<KylinMaskStringArray Function(
            Pointer<Void>, Pointer<Pointer<Utf8>>, Pointer<Uint64>, int, Pointer<Int32>)>();
    _freeStringArrayFn = lib
        .lookup<NativeFunction<Void Function(Pointer<KylinMaskStringArray>)>>(
            'kylinmask_free_string_array')
        .asFunction<void Function(Pointer<KylinMaskStringArray>)>();

    final cfg = configJson ?? '';
    final cjson = cfg.toNativeUtf8();
    _handle = _createFn(cjson, utf8.encode(cfg).length, nullptr);
    malloc.free(cjson);
    if (_handle == nullptr) {
      throw ArgumentError('invalid KylinMask config');
    }
  }

  late final Pointer<Void> Function(Pointer<Utf8>, int, Pointer<Int32>) _createFn;
  late final void Function(Pointer<Void>) _destroyFn;
  late final Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>, int, Pointer<Int32>) _maskTextFn;
  late final Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>, int, Pointer<Int32>) _maskJsonFn;
  late final void Function(Pointer<Utf8>) _freeStringFn;
  late final KylinMaskStringArray Function(Pointer<Void>, Pointer<Pointer<Utf8>>, Pointer<Uint64>, int, Pointer<Int32>)
      _maskBatchFn;
  late final void Function(Pointer<KylinMaskStringArray>) _freeStringArrayFn;

  Pointer<Void>? _handle;

  String _takeAndFree(Pointer<Utf8> p) {
    if (p == nullptr) return '';
    final s = p.toDartString();
    _freeStringFn(p);
    return s;
  }

  R _withInput<R>(String s, R Function(Pointer<Utf8>, int) body) {
    final p = s.toNativeUtf8();
    final len = utf8.encode(s).length;
    try {
      return body(p, len);
    } finally {
      malloc.free(p);
    }
  }

  @override
  String mask(String text) {
    final h = _handle!;
    return _withInput(text, (t, len) {
      final out = _maskTextFn(h, t, len, nullptr);
      if (out == nullptr) {
        throw UnsupportedError('KylinMask: mask failed (internal error)');
      }
      return _takeAndFree(out);
    });
  }

  @override
  String maskJson(String json) {
    final h = _handle!;
    return _withInput(json, (j, len) {
      final out = _maskJsonFn(h, j, len, nullptr);
      if (out == nullptr) {
        throw UnsupportedError(
            'KylinMask: engine has no structured config or input is invalid JSON');
      }
      return _takeAndFree(out);
    });
  }

  @override
  List<String> maskBatch(List<String> texts) {
    final h = _handle!;
    final ptrs = calloc<Pointer<Utf8>>(texts.length);
    for (var i = 0; i < texts.length; i++) {
      ptrs[i] = texts[i].toNativeUtf8();
    }
    final arr = _maskBatchFn(h, ptrs, nullptr, texts.length, nullptr);
    final out = <String>[];
    for (var i = 0; i < arr.len; i++) {
      final p = arr.data[i];
      out.add(p == nullptr ? '' : p.toDartString());
    }
    // The struct is returned by value; hand a pointer to it to the free call.
    final toFree = calloc<KylinMaskStringArray>();
    toFree.ref.data = arr.data;
    toFree.ref.len = arr.len;
    _freeStringArrayFn(toFree);
    calloc.free(toFree);
    for (var i = 0; i < texts.length; i++) {
      malloc.free(ptrs[i]);
    }
    calloc.free(ptrs);
    return out;
  }

  /// Release the native engine (idempotent).
  void destroy() {
    final h = _handle;
    if (h != null) {
      _destroyFn(h);
      _handle = null;
    }
  }
}

/// C-ABI `KylinMaskStringArray`: { data: char**, len: size_t }.
class KylinMaskStringArray extends Struct {
  external Pointer<Pointer<Utf8>> data;
  @Uint64()
  external int len;
}

/// Library version string, e.g. "kylinmask/1.2.0" (null when unavailable).
String? nativeVersion() {
  final lib = FfiEngine._lib;
  if (lib == null) return null;
  final fn = lib
      .lookup<NativeFunction<Pointer<Utf8> Function()>>('kylinmask_version')
      .asFunction<Pointer<Utf8> Function()>();
  return fn().toDartString();
}
