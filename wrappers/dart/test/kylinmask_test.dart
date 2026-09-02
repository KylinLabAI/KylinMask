import 'dart:convert';
import 'dart:io';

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

void main() {
  group('FfiEngine (native)', () {
    if (!FfiEngine.isSupported) {
      print('libkylinmask not found — skipping native tests');
      return;
    }

    test('conformance fixtures are byte-identical', () {
      for (final c in fixtures()) {
        final configJson = c['config'] == null
            ? null
            : jsonEncode(c['config'] as Map<String, dynamic>);
        final eng = FfiEngine(configJson: configJson);
        expect(eng.mask(c['input'] as String), c['expected'],
            reason: 'case ${c['name']} diverged');
        eng.destroy();
      }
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

  group('FallbackEngine (pure Dart)', () {
    test('conformance fixtures are byte-identical', () {
      for (final c in fixtures()) {
        final configJson = c['config'] == null
            ? null
            : jsonEncode(c['config'] as Map<String, dynamic>);
        final eng = FallbackEngine(configJson: configJson);
        expect(eng.mask(c['input'] as String), c['expected'],
            reason: 'case ${c['name']} diverged');
      }
    });

    test('structured masking with logger-v1 profile', () {
      final cfg =
          File('$repoRoot/configs/profiles/logger-v1.json').readAsStringSync();
      final eng = FallbackEngine(configJson: cfg);
      expect(eng.maskJson('{"token":"abc"}'), '{"token":"***"}');
      expect(
          eng.maskJson(
              '{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}'),
          '{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}');
    });

    test('structured replaces entire value of denied containers', () {
      final cfg =
          File('$repoRoot/configs/profiles/logger-v1.json').readAsStringSync();
      final eng = FallbackEngine(configJson: cfg);
      expect(eng.maskJson('{"secret":{"inner":"data"},"n":3}'),
          '{"n":3,"secret":"***"}');
    });

    test('maskJson without structured config throws', () {
      final eng = FallbackEngine();
      expect(() => eng.maskJson('{"token":"abc"}'), throwsUnsupportedError);
    });

    test('case-insensitive deny-list and nesting', () {
      final cfg =
          File('$repoRoot/configs/profiles/logger-v1.json').readAsStringSync();
      final eng = FallbackEngine(configJson: cfg);
      expect(
          eng.maskJson(
              '{"user":{"name":"a","API_KEY":"k"},"list":[{"phone":"1"}],"plain":"x"}'),
          '{"list":[{"phone":"***"}],"plain":"x","user":{"API_KEY":"***","name":"a"}}');
    });

    test('maskBatch matches single calls', () {
      final eng = FallbackEngine();
      final inputs = ['a@b.com', '13812345678', 'no secrets here'];
      final batch = eng.maskBatch(inputs);
      expect(batch.length, inputs.length);
      for (var i = 0; i < inputs.length; i++) {
        expect(batch[i], eng.mask(inputs[i]));
      }
    });

    test('create() falls back when native lib is absent', () {
      final eng = MaskEngine.create();
      expect(eng.mask('13812345678'), '138****5678');
      // Whichever engine we got, output must be byte-identical.
      expect(eng.isNative, FfiEngine.isSupported);
    });
  });
}
