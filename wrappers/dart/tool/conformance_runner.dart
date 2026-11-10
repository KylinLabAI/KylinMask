// conformance_runner.dart — conformance runner for the Dart wrapper.
//
// Usage:
//   cd wrappers/dart && dart run tool/conformance_runner.dart <cases.json>
// Prints a JSON array of per-case results (one per case, same order) on
// stdout: string for mask/json, list for batch, "code=<N>" for error, or null
// when the Dart [MaskEngine] surface cannot perform the case — streaming and
// stats are not part of that surface (see lib/src/ffi_engine.dart), so those
// kinds yield null and the orchestrator prints the justification.
// Error codes are read through the raw C-ABI `err` out-param via dart:ffi
// (FfiEngine.nativeLib) — the [MaskEngine] API raises without a numeric code.
// Uses the FFI engine (FfiEngine) over libkylinmask. A missing native library
// is a hard failure (there is no pure-Dart fallback) — output must be
// byte-identical to the fixtures.
import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:ffi/ffi.dart';
import 'package:kylinmask/kylinmask.dart';

void main(List<String> args) {
  if (args.isEmpty) {
    stderr.writeln('usage: dart run tool/conformance_runner.dart <cases.json>');
    exitCode = 2;
    return;
  }
  final fixture =
      jsonDecode(File(args[0]).readAsStringSync()) as Map<String, dynamic>;
  final outputs = <Object?>[];
  for (final c in (fixture['cases'] as List).cast<Map<String, dynamic>>()) {
    final kind = c['kind'] as String? ?? 'mask';
    final configJson = c['config'] == null
        ? null
        : jsonEncode(c['config'] as Map<String, dynamic>);
    switch (kind) {
      case 'mask':
      case 'json':
        final eng = MaskEngine.create(configJson: configJson);
        outputs.add(kind == 'mask'
            ? eng.mask(c['input'] as String)
            : eng.maskJson(c['input'] as String));
        if (eng is FfiEngine) eng.destroy();
        break;
      case 'batch':
        final eng = MaskEngine.create(configJson: configJson);
        outputs.add(eng.maskBatch((c['inputs'] as List).cast<String>()));
        if (eng is FfiEngine) eng.destroy();
        break;
      case 'error':
        outputs.add(_errorCode(c));
        break;
      default:
        // stream / stats — not part of the Dart MaskEngine surface.
        outputs.add(null);
    }
  }
  stdout.write(jsonEncode(outputs));
}

/// Raw C-ABI `err` code for an `error` kind case: "code=<N>".
String _errorCode(Map<String, dynamic> c) {
  final lib = FfiEngine.nativeLib;
  if (lib == null) {
    throw StateError('libkylinmask not loaded');
  }
  final createFn = lib
      .lookup<NativeFunction<Pointer<Void> Function(Pointer<Utf8>, Uint64, Pointer<Int32>)>>(
          'kylinmask_create')
      .asFunction<Pointer<Void> Function(Pointer<Utf8>, int, Pointer<Int32>)>();
  final destroyFn = lib
      .lookup<NativeFunction<Void Function(Pointer<Void>)>>('kylinmask_destroy')
      .asFunction<void Function(Pointer<Void>)>();
  final maskJsonFn = lib
      .lookup<NativeFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>, Uint64, Pointer<Int32>)>>(
          'kylinmask_mask_json')
      .asFunction<Pointer<Utf8> Function(Pointer<Void>, Pointer<Utf8>, int, Pointer<Int32>)>();
  final freeStrFn = lib
      .lookup<NativeFunction<Void Function(Pointer<Utf8>)>>('kylinmask_free_string')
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
