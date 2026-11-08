import 'dart:convert';

import 'package:flutter/services.dart' show rootBundle;
import 'package:kylinmask/kylinmask.dart';

/// One manifest case result (id + pass/fail + detail).
class CaseResult {
  CaseResult(this.id, this.ok, [this.detail = 'ok', this.skipped = false]);

  final String id;
  final bool ok;
  final String detail;
  final bool skipped;
}

/// Cases the Dart SDK can observe: mask / maskJson / maskBatch.
/// Version, stats, streaming and numeric error codes are not part of the Dart
/// [MaskEngine] contract, so those manifest ids are reported as skipped.
class E2ECases {
  static const allIds = <String>[
    'E2E-01', 'E2E-02', 'E2E-03', 'E2E-04', 'E2E-05', 'E2E-06', 'E2E-07',
    'E2E-08', 'E2E-09', 'E2E-10', 'E2E-11', 'E2E-12', 'E2E-13', 'E2E-14',
    'E2E-15', 'E2E-16', 'E2E-17', 'E2E-18', 'E2E-19', 'E2E-20', 'E2E-21',
    'E2E-22', 'E2E-23', 'E2E-24', 'E2E-25', 'E2E-26', 'E2E-27', 'E2E-28',
    'E2E-29', 'E2E-30', 'E2E-31', 'E2E-32', 'E2E-33', 'E2E-34', 'E2E-35',
    'E2E-36',
  ];

  static const nightlyIds = <String>{'E2E-23', 'E2E-32', 'E2E-33'};

  E2ECases(this._profiles);

  /// Load the two profile JSONs from the Flutter asset bundle (copied from
  /// configs/profiles by `scripts/e2e.py --platform android-arm64`).
  static Future<E2ECases> fromBundle() async => E2ECases({
        'lite': await rootBundle.loadString('assets/lite.json'),
        'logger-v1': await rootBundle.loadString('assets/logger-v1.json'),
      });

  final Map<String, String> _profiles;

  String _profile(String name) => _profiles[name] ?? (throw StateError('missing profile $name'));

  List<CaseResult> runAll({bool nightly = false}) =>
      allIds.map((id) => run(id, nightly: nightly)).toList();

  CaseResult run(String id, {bool nightly = false}) {
    if (nightlyIds.contains(id) && !nightly) {
      return CaseResult(id, true, 'nightly case', true);
    }
    if (!_supported.contains(id)) {
      return CaseResult(id, true, 'not observable through the Dart SDK contract', true);
    }
    try {
      switch (id) {
        case 'E2E-04':
          return _text(id, '联系 13812345678 或 13900001111', '联系 138****5678 或 139****1111');
        case 'E2E-05':
          return _text(id, '身份证 11010519900307123X 已验证', '身份证 110105********123X 已验证');
        case 'E2E-06':
          return _text(id, '邮箱 alice.bob@example.com 收到', '邮箱 a****@example.com 收到');
        case 'E2E-07':
          return _text(id, '卡号 6217001234567890123 支付', '卡号 621700********90123 支付');
        case 'E2E-08':
          return _text(id, '来自 192.168.1.100 的请求', '来自 ***.***.*.*** 的请求');
        case 'E2E-09':
          return _text(id, '电话13812345678 邮箱a@b.com', '电话138****5678 邮箱a****@b.com');
        case 'E2E-10':
          return _text(id, 'hello world', 'hello world');
        case 'E2E-11':
          return _text(id, '前缀🙂 联系13812345678 后缀', '前缀🙂 联系138****5678 后缀');
        case 'E2E-12':
          return _text(id, '电话13812345678 邮箱a@b.com 来自192.168.1.100',
              '电话138****5678 邮箱a****@b.com 来自192.168.1.100', profile: 'lite');
        case 'E2E-13':
          return _text(id, 'this is SECRET data', 'this is ###### data',
              config: jsonEncode({
                'include_builtin': false,
                'rules': [
                  {
                    'name': 'word',
                    'pattern': 'SECRET',
                    'strategy': {'keep_first': 0, 'keep_last': 0, 'mask_char': '#', 'mask_len': 6},
                  }
                ],
              }));
        case 'E2E-16':
          final pii = MaskEngine.create().mask('联系 13812345678');
          final logger = MaskEngine.create(configJson: _profile('logger-v1'));
          final text = logger.mask('联系 13812345678');
          final json = logger.maskJson('{"token":"abc"}');
          return _eq(id, 'pii=联系 138****5678;logger_text=联系 13812345678;logger_json={"token":"***"}',
              'pii=$pii;logger_text=$text;logger_json=$json');
        case 'E2E-17':
          final out = MaskEngine.create().maskBatch(['13812345678', 'a@b.com', 'hello']);
          return _eq(id, '138****5678\u001fa****@b.com\u001fhello', out.join('\u001f'));
        case 'E2E-18':
          final out = MaskEngine.create().maskBatch([]);
          return _eq(id, '', out.join('\u001f'));
        case 'E2E-19':
          final out = MaskEngine.create().maskBatch(List.filled(1000, '13812345678'));
          final distinct = out.every((e) => e == out.first) ? '1' : 'many';
          return _eq(id, 'count=1000;distinct=1;first=138****5678',
              'count=${out.length};distinct=$distinct;first=${out.first}');
        case 'E2E-24':
          final out = MaskEngine.create(configJson: _profile('logger-v1'))
              .maskJson('{"user":"alice","token":"abc","n":1}');
          return _eq(id, '{"n":1,"token":"***","user":"alice"}', out);
        case 'E2E-25':
          final out = MaskEngine.create(configJson: _profile('logger-v1'))
              .maskJson('{"a":{"password":"p"},"l":[{"api_key":"k"}],"API_KEY":"z"}');
          return _eq(id, '{"API_KEY":"***","a":{"password":"***"},"l":[{"api_key":"***"}]}', out);
        case 'E2E-26':
          final cfg = _profile('logger-v1').replaceAll('"max_depth": 64', '"max_depth": 1');
          final out = MaskEngine.create(configJson: cfg)
              .maskJson('{"token":"t","a":{"b":{"token":"t"}}}');
          return _eq(id, '{"a":{"b":{"token":"t"}},"token":"***"}', out);
        default:
          return CaseResult(id, true, 'not observable through the Dart SDK contract', true);
      }
    } catch (e) {
      return CaseResult(id, false, '$e');
    }
  }

  CaseResult _text(String id, String input, String expected,
      {String? profile, String? config}) {
    final engine = MaskEngine.create(
        configJson: config ?? (profile == null ? null : _profile(profile)));
    return _eq(id, expected, engine.mask(input));
  }

  CaseResult _eq(String id, String expected, String actual) =>
      actual == expected ? CaseResult(id, true) : CaseResult(id, false, 'expected <$expected> got <$actual>');

  static const _supported = {
    'E2E-04', 'E2E-05', 'E2E-06', 'E2E-07', 'E2E-08', 'E2E-09', 'E2E-10',
    'E2E-11', 'E2E-12', 'E2E-13', 'E2E-16', 'E2E-17', 'E2E-18', 'E2E-19',
    'E2E-24', 'E2E-25', 'E2E-26',
  };
}
