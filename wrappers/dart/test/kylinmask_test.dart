import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:ffi/ffi.dart';
import 'package:test/test.dart';

import 'package:kylinmask/kylinmask.dart';

final repoRoot = () {
  var dir = Directory.current.absolute.path;
  for (var i = 0; i < 4; i++) {
    if (File('$dir/test/fixtures/cases.json').existsSync()) return dir;
    dir = File('$dir/..').path;
  }
  throw StateError('repo root not found (run from wrappers/dart)');
}();

List<Map<String, dynamic>> fixtures() {
  final doc =
      jsonDecode(File('$repoRoot/test/fixtures/cases.json').readAsStringSync())
          as Map<String, dynamic>;
  return (doc['cases'] as List).cast<Map<String, dynamic>>();
}

/// Raw C-ABI `err` code for an `error` kind case: "code=<N>". The typed
/// [FfiEngine] API raises without a numeric code, so read the out-param
/// directly through the native library (same linkage as
/// tool/conformance_runner.dart).
String _rawErrorCode(Map<String, dynamic> c) {
  final lib = FfiEngine.nativeLib;
  if (lib == null) throw StateError('libkylinmask not loaded');
  final createFn = lib
      .lookup<NativeFunction<
          Pointer<Void> Function(Pointer<Utf8>, Uint64, Pointer<Int32>)>>(
          'kylinmask_create')
      .asFunction<Pointer<Void> Function(Pointer<Utf8>, int, Pointer<Int32>)>();
  final destroyFn = lib
      .lookup<NativeFunction<Void Function(Pointer<Void>)>>('kylinmask_destroy')
      .asFunction<void Function(Pointer<Void>)>();
  final maskJsonFn = lib
      .lookup<NativeFunction<
          Pointer<Utf8> Function(
              Pointer<Void>, Pointer<Utf8>, Uint64, Pointer<Int32>)>>(
          'kylinmask_mask_json')
      .asFunction<
          Pointer<Utf8> Function(
              Pointer<Void>, Pointer<Utf8>, int, Pointer<Int32>)>();
  final freeStrFn = lib
      .lookup<NativeFunction<Void Function(Pointer<Utf8>)>>(
          'kylinmask_free_string')
      .asFunction<void Function(Pointer<Utf8>)>();

  final err = calloc<Int32>();
  err.value = -1;
  Pointer<Void>? handle;
  Pointer<Utf8>? payload;
  var payloadLen = 0;
  try {
    if (c['op'] == 'create') {
      final raw = c['config_raw'] as String? ??
          (c['config'] != null ? jsonEncode(c['config']) : null);
      if (raw != null) {
        payload = raw.toNativeUtf8();
        payloadLen = utf8.encode(raw).length;
      }
      handle = createFn(payload ?? nullptr, payloadLen, err);
    } else {
      // mask_json on a fresh engine, created WITH the case's structured
      // config when it has one (otherwise default — no structured section).
      final cfg = c['config'] != null ? jsonEncode(c['config']) : null;
      Pointer<Utf8>? cfgPtr;
      var cfgLen = 0;
      if (cfg != null) {
        cfgPtr = cfg.toNativeUtf8();
        cfgLen = utf8.encode(cfg).length;
      }
      handle = createFn(cfgPtr ?? nullptr, cfgLen, err);
      if (cfgPtr != null) malloc.free(cfgPtr);
      final input = c['input'] as String;
      final p = input.toNativeUtf8();
      final out = maskJsonFn(handle, p, utf8.encode(input).length, err);
      if (out != nullptr) freeStrFn(out);
      malloc.free(p);
    }
    final code = err.value;
    if (code < 0) {
      throw StateError('the C-ABI did not set the err out-param');
    }
    return 'code=$code';
  } finally {
    if (payload != null) malloc.free(payload);
    final h = handle;
    if (h != null) destroyFn(h);
    calloc.free(err);
  }
}

void main() {
  group('FfiEngine (native)', () {
    if (!FfiEngine.isSupported) {
      print('libkylinmask not found — skipping native tests');
      return;
    }

    test('conformance fixtures are byte-identical', () {
      var skipped = 0;
      for (final c in fixtures()) {
        final name = c['name'] as String;
        final kind = c['kind'] as String? ?? 'mask';
        final configJson = c['config'] == null
            ? null
            : jsonEncode(c['config'] as Map<String, dynamic>);
        switch (kind) {
          case 'mask':
          case 'json':
            final eng = FfiEngine(configJson: configJson);
            expect(
                kind == 'mask'
                    ? eng.mask(c['input'] as String)
                    : eng.maskJson(c['input'] as String),
                c['expected'],
                reason: 'case $name diverged');
            eng.destroy();
            break;
          case 'batch':
            final eng = FfiEngine(configJson: configJson);
            expect(eng.maskBatch((c['inputs'] as List).cast<String>()),
                c['expected'],
                reason: 'case $name diverged');
            eng.destroy();
            break;
          case 'stream':
          case 'stats':
            // Not part of the FfiEngine surface (mask/maskJson/maskBatch
            // only) — asserted by the Go/C++/python conformance runners.
            skipped++;
            print('skip $name ($kind not on the FfiEngine surface)');
            break;
          case 'error':
            expect(_rawErrorCode(c), c['expected'],
                reason: 'case $name diverged');
            break;
          default:
            fail('unknown case kind: $kind');
        }
      }
      if (skipped > 0) print('conformance: $skipped fixture case(s) skipped');
    });

    test('masks phone and email', () {
      final eng = FfiEngine();
      expect(eng.mask('联系 13812345678 或 13900001111'),
          '联系 138****5678 或 139****1111');
      expect(eng.mask('邮箱 alice.bob@example.com 收到'),
          '邮箱 a****@example.com 收到');
      eng.destroy();
    });

    test('structured masking with logger-v1 profile', () {
      final cfg =
          File('$repoRoot/configs/profiles/logger-v1.json').readAsStringSync();
      final eng = FfiEngine(configJson: cfg);
      expect(eng.maskJson('{"token":"abc"}'), '{"token":"***"}');
      // Structured mode replaces deny-listed key values only and re-serializes
      // keys in sorted order — the byte-identical contract every SDK shares.
      expect(
          eng.maskJson(
              '{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}'),
          '{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}');
      eng.destroy();
    });

    test('structured rejects invalid JSON', () {
      final cfg =
          File('$repoRoot/configs/profiles/logger-v1.json').readAsStringSync();
      final eng = FfiEngine(configJson: cfg);
      expect(() => eng.maskJson('{not-json'), throwsUnsupportedError);
      eng.destroy();
    });

    test('version is reported', () {
      expect(nativeVersion(), startsWith('kylinmask/'));
    });
  });

  group('MaskEngine.create (native)', () {
    test('create() returns the native engine', () {
      final eng = MaskEngine.create();
      expect(eng.isNative, isTrue);
      expect(eng.mask('13812345678'), '138****5678');
    });
  });
}
