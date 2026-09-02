import 'dart:ffi';
import 'dart:io';

import 'package:ffi/ffi.dart';

import 'engine.dart';

/// Native (FFI) engine: `dart:ffi` binding over `libkylinmask`, the Rust
/// C-FFI core. Pure glue — no masking logic lives here.
///
/// Batch masking is implemented as a `mask` loop to avoid by-value struct ABI
/// variance across platforms; stream/stats are not part of the Dart API.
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
        .lookup<NativeFunction<Pointer<Void> Function(Pointer<Utf8>)>>(
            'kylinmask_create')
        .asFunction<Pointer<Void> Function(Pointer<Utf8>)>();
    _destroyFn = lib
        .lookup<NativeFunction<Void Function(Pointer<Void>)>>('kylinmask_destroy')
        .asFunction<void Function(Pointer<Void>)>();
    _maskTextFn = lib
        .lookup<NativeFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>)>>(
            'kylinmask_mask_text')
        .asFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>)>();
    _maskJsonFn = lib
        .lookup<NativeFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>)>>(
            'kylinmask_mask_json')
        .asFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>)>();
    _freeStringFn = lib
        .lookup<NativeFunction<Void Function(Pointer<Utf8>)>>('kylinmask_free_string')
        .asFunction<void Function(Pointer<Utf8>)>();

    _handle = _createFn((configJson ?? '').toNativeUtf8());
    if (_handle == nullptr) {
      throw ArgumentError('invalid KylinMask config');
    }
  }

  late final Pointer<Void> Function(Pointer<Utf8>) _createFn;
  late final void Function(Pointer<Void>) _destroyFn;
  late final Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>) _maskTextFn;
  late final Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>) _maskJsonFn;
  late final void Function(Pointer<Utf8>) _freeStringFn;

  Pointer<Void>? _handle;

  String _takeAndFree(Pointer<Utf8> p) {
    try {
      return p.toDartString();
    } finally {
      _freeStringFn(p);
    }
  }

  @override
  String mask(String text) {
    final h = _handle!;
    return _withInput(text, (t) => _takeAndFree(_maskTextFn(h, t)));
  }

  @override
  String maskJson(String json) {
    final h = _handle!;
    return _withInput(json, (j) {
      final out = _maskJsonFn(h, j);
      if (out == nullptr) {
        throw UnsupportedError(
            'engine has no structured config or input is invalid JSON');
      }
      return _takeAndFree(out);
    });
  }

  @override
  List<String> maskBatch(List<String> texts) => [for (final t in texts) mask(t)];

  R _withInput<R>(String s, R Function(Pointer<Utf8>) body) {
    final p = s.toNativeUtf8();
    try {
      return body(p);
    } finally {
      malloc.free(p);
    }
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

/// Library version string, e.g. "kylinmask/1.1.0" (null when unavailable).
String? nativeVersion() {
  final lib = FfiEngine._lib;
  if (lib == null) return null;
  final fn = lib
      .lookup<NativeFunction<Pointer<Utf8> Function()>>('kylinmask_version')
      .asFunction<Pointer<Utf8> Function()>();
  return fn().toDartString();
}
