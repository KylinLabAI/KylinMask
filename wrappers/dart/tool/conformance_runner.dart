// conformance_runner.dart — conformance runner for the Dart wrapper.
//
// Usage:
//   cd wrappers/dart && dart run tool/conformance_runner.dart <cases.json>
// Prints a JSON array of masked outputs (one per case, same order) on stdout.
// Uses the FFI engine (FfiEngine) over libkylinmask. A missing native library
// is a hard failure (there is no pure-Dart fallback) — output must be
// byte-identical to the fixtures.
import 'dart:convert';
import 'dart:io';

import 'package:kylinmask/kylinmask.dart';

void main(List<String> args) {
  if (args.isEmpty) {
    stderr.writeln('usage: dart run tool/conformance_runner.dart <cases.json>');
    exitCode = 2;
    return;
  }
  final fixture =
      jsonDecode(File(args[0]).readAsStringSync()) as Map<String, dynamic>;
  final outputs = <String>[];
  for (final c in (fixture['cases'] as List).cast<Map<String, dynamic>>()) {
    final configJson = c['config'] == null
        ? null
        : jsonEncode(c['config'] as Map<String, dynamic>);
    final eng = MaskEngine.create(configJson: configJson);
    outputs.add(eng.mask(c['input'] as String));
    if (eng is FfiEngine) eng.destroy();
  }
  stdout.write(jsonEncode(outputs));
}
