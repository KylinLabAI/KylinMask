import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:ffi/ffi.dart';

import 'engine.dart';

/// Join path segments with the platform separator (avoids a `path` dependency).
String _join(String a, String b, [String? c]) {
  final sep = Platform.pathSeparator;
  var out = a.endsWith(sep) ? a.substring(0, a.length - 1) : a;
  out = '$out$sep$b';
  if (c != null) out = '$out$sep$c';
  return out;
}

/// The `<os>-<arch>` slug for THIS runtime target (e.g. `linux-x64`,
/// `darwin-arm64`, `windows-x64`, `android-arm64`).
String _slug() {
  final arch = _arch();
  if (Platform.isMacOS) return 'darwin-$arch';
  if (Platform.isWindows) return 'windows-$arch';
  if (Platform.isLinux) return 'linux-$arch';
  if (Platform.isAndroid) return 'android-$arch';
  if (Platform.isIOS) return 'ios-$arch';
  return 'linux-$arch';
}

String _arch() {
  final v = Platform.version;
  if (v.contains('arm64') || v.contains('aarch64')) return 'arm64';
  return 'x64';
}

/// Best-effort package root: walk up from the current script to `pubspec.yaml`,
/// then from the working directory — `dart test` runs the suite from a kernel
/// file under the system temp dir, so the script path is not inside the package
/// and the script walk alone finds nothing. The working directory is only
/// trusted when it *is* this package, so an unrelated project's cwd cannot
/// inject a foreign `native/` copy.
/// Returns null when it cannot be located (e.g. a compiled/snapshot app, where
/// the native lib is bundled by the Flutter build instead).
String? _packageRoot() {
  final scriptRoot = _walkToRoot(_rootSearchStarts());
  return scriptRoot ?? _ownPackageRootIn(Directory.current);
}

/// Anchors for the script walk (a normal `dart run`).
List<Directory> _rootSearchStarts() {
  try {
    return [File(Platform.script.toFilePath()).parent];
  } catch (_) {
    // Non-file script URI (compiled/snapshot) — the script anchor is unusable.
    return const [];
  }
}

/// Walk each anchor up to a `pubspec.yaml` (max 8 levels).
String? _walkToRoot(List<Directory> starts) {
  for (final start in starts) {
    var dir = start;
    for (var i = 0; i < 8; i++) {
      if (File(_join(dir.path, 'pubspec.yaml')).existsSync()) return dir.path;
      final parent = dir.parent;
      if (parent.path == dir.path) break;
      dir = parent;
    }
  }
  return null;
}

/// The cwd anchor, accepted only when the cwd's package *is* `kylinmask` — the
/// dev/test layout (`dart test` from `wrappers/dart`). Any other package keeps
/// the load fail-closed instead of picking up a foreign `native/` slice.
String? _ownPackageRootIn(Directory start) {
  final root = _walkToRoot([start]);
  if (root == null) return null;
  try {
    final pubspec = File(_join(root, 'pubspec.yaml')).readAsLinesSync();
    for (final line in pubspec) {
      if (RegExp(r'^name:\s*kylinmask\s*$').hasMatch(line)) return root;
    }
  } catch (_) {
    // Unreadable pubspec — treat as not this package.
  }
  return null;
}

/// Native (FFI) engine: `dart:ffi` binding over `libkylinmask`, the Rust
/// C-FFI core. Pure glue — no masking logic lives here.
///
/// `kylinmask_stats` / streaming are not part of the Dart [MaskEngine]
/// contract, so this engine implements only `mask` / `maskJson` / `maskBatch`.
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
    // App-owned bundle locations only. scripts/module_contract.py stages the
    // core into the wrapper package's native/ directory for dev/test; the
    // published SDK assembles it at ../lib/<slug>/ from the package root.
    final root = _packageRoot();
    if (root != null) {
      for (final n in names) {
        final staged = File(_join(root, 'native', n));
        if (staged.existsSync()) candidates.add(staged.path);
      }
      final assembled = Directory(_join(Directory(root).parent.path, 'lib', _slug()));
      if (assembled.existsSync()) {
        for (final n in names) {
          final f = File(_join(assembled.path, n));
          if (f.existsSync()) candidates.add(f.path);
        }
      }
      // Package-provided native path used by mobile embeddings.
      final bundled = Directory(_join(root, 'native', _slug()));
      if (bundled.existsSync()) {
        for (final n in names) {
          final f = File(_join(bundled.path, n));
          if (f.existsSync()) candidates.add(f.path);
        }
      }
    }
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

  /// The loaded native library handle (null when unsupported). Exposed for
  /// conformance tooling that must reach the raw C-ABI — e.g. the `err`
  /// out-param of `kylinmask_create` / `kylinmask_mask_json`, which the
  /// [MaskEngine] surface does not surface.
  static DynamicLibrary? get nativeLib => _lib;

  FfiEngine({String? configJson}) {
    final lib = _lib;
    if (lib == null) {
      throw StateError(
          'kylinmask_unavailable: libkylinmask not found under the app bundle '
          'at native/ or ../lib/<platform>/; run `python3 scripts/build.py build`');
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
    // `lens` is REQUIRED by the C-ABI (byte lengths; the NUL-terminated
    // fallback was removed with TODO-013). size_t is 64-bit on every
    // supported dart:ffi target (android-arm64 / darwin / windows / linux).
    final lens = calloc<Uint64>(texts.length);
    for (var i = 0; i < texts.length; i++) {
      final s = texts[i].toNativeUtf8();
      ptrs[i] = s;
      lens[i] = s.length;
    }
    final arr = _maskBatchFn(h, ptrs, lens, texts.length, nullptr);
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
    calloc.free(lens);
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
final class KylinMaskStringArray extends Struct {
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
