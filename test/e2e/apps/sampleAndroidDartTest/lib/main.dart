// main.dart — consumer E2E case engine (cells C01–C06 of test/e2e/cases/v1.json)
// for the KylinMask Dart SDK on android-arm64, plus a minimal Flutter shell
// that renders the outcomes.
//
// Consumer-only: the SDK comes exclusively from the published dart-any slot at
// ../../vendor/kylinmask/dart (see pubspec.yaml). No masking logic lives here —
// every expected value is the fixed golden literal from cases/v1.json; this
// file only dispatches to the public API (`MaskEngine` / `FfiEngine` /
// `nativeVersion`) and compares.
//
// Error-code mapping: the Dart wrapper surfaces ABI failures as typed
// exceptions, not numeric codes — a failed `maskJson` on a default engine
// throws [UnsupportedError]. The documented ABI code for that failure is 5
// (KYLINMASK_ERR_UNSUPPORTED in kylinmask.h), so C05 asserts that mapping
// case-side.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:kylinmask/kylinmask.dart';

const String sdkPin = 'v0.1.0-rc4';
const String versionGolden = 'kylinmask/0.1.0';
const String batchSeparator = '\u001F'; // U+001F unit separator, cases/v1.json
final String x308 = 'x' * 308; // C04 boundary-length literal (cases/v1.json)

/// The abstract [MaskEngine] contract does not declare `destroy()`; the
/// concrete [FfiEngine] from the published slot does. Type through the
/// concrete engine so the C01/C06 destroy steps are available while keeping
/// `MaskEngine.create()` (the documented entry) as the factory.
FfiEngine newEngine() => MaskEngine.create() as FfiEngine;

/// One case outcome; `detail` is diagnostic only — never enters the payload.
class CaseOutcome {
  CaseOutcome(this.caseId, this.ok, this.errorCode, this.value, this.detail);

  final String caseId;
  final bool ok;
  final int errorCode;
  final String value;
  final String detail;

  /// Canonical JSON object (keys sorted: case_id, error_code, ok, value) so
  /// `jsonEncode` emits the bytes compare.py canonicalizes against.
  Map<String, Object?> toJson() => <String, Object?>{
        'case_id': caseId,
        'error_code': errorCode,
        'ok': ok,
        'value': value,
      };
}

const List<String> caseIds = <String>['C01', 'C02', 'C03', 'C04', 'C05', 'C06'];

/// Canonical result payload:
/// `{"results":[{"case_id","error_code","ok","value"}...]}` — UTF-8 JSON,
/// sorted keys, compact separators, one object per case.
String canonicalResultsJson(List<CaseOutcome> outcomes) => jsonEncode(<String, Object?>{
      'results': <Map<String, Object?>>[
        for (final CaseOutcome o in outcomes) o.toJson(),
      ],
    });

/// Environment report (never byte-compared). Mobile cells have no library
/// path override, so instead of a --negative-missing-lib run they ASSERT
/// [nativeLoaded] from a real API call succeeding (the C02 outcome here).
String reportJson(List<CaseOutcome> outcomes, {String? device}) {
  final bool nativeLoaded = outcomes
      .where((CaseOutcome o) => o.caseId == 'C02' && o.ok)
      .isNotEmpty;
  return jsonEncode(<String, Object?>{
    'binding': 'dart-ffi',
    'device': device,
    'language': 'dart',
    'native_loaded': nativeLoaded,
    'platform': 'android-arm64',
    'product': 'kylinmask',
    'resolved_version': nativeVersion(),
    'runner': 'instrumented',
    'sdk_version': sdkPin,
  });
}

/// Runs the full C01–C06 case set; every expected value is a fixed literal.
List<CaseOutcome> runAllCases() => <CaseOutcome>[
      for (final String id in caseIds) runCase(id),
    ];

CaseOutcome runCase(String id) {
  try {
    switch (id) {
      case 'C01':
        return _c01();
      case 'C02':
        return _c02();
      case 'C03':
        return _c03();
      case 'C04':
        return _c04();
      case 'C05':
        return _c05();
      case 'C06':
        return _c06();
      default:
        return _fail(id, 0, '', 'unknown case id $id');
    }
  } catch (e) {
    return _fail(id, 0, '', '$e');
  }
}

/// C01: create the default engine; read the library version; destroy.
/// The binding maps "last error empty" to "clean create/destroy without a
/// thrown exception" (there is no last-error surface at this level).
CaseOutcome _c01() {
  final FfiEngine engine = newEngine();
  final String? version = nativeVersion();
  engine.destroy();
  if (version == null || version != versionGolden) {
    return _fail('C01', 0, version ?? '', 'expected <$versionGolden>');
  }
  return CaseOutcome('C01', true, 0, version, 'ok');
}

CaseOutcome _c02() {
  final FfiEngine engine = newEngine();
  try {
    final String masked = engine.mask('联系 13812345678 或 13900001111');
    return _eq('C02', 0, '联系 138****5678 或 139****1111', masked);
  } finally {
    engine.destroy();
  }
}

CaseOutcome _c03() {
  final FfiEngine engine = newEngine();
  try {
    final String masked = engine.mask('电话 13812345678・邮箱 a.b@c.com café ☕');
    return _eq('C03', 0, '电话 138****5678・邮箱 a****@c.com café ☕', masked);
  } finally {
    engine.destroy();
  }
}

CaseOutcome _c04() {
  final List<String> inputs = <String>[
    '13812345678',
    '',
    'a',
    x308,
    '联系 13900001111',
  ];
  final String expected = <String>[
    '138****5678',
    '',
    'a',
    x308,
    '联系 139****1111',
  ].join(batchSeparator);
  final FfiEngine engine = newEngine();
  try {
    final List<String> out = engine.maskBatch(inputs);
    return _eq('C04', 0, expected, out.join(batchSeparator));
  } finally {
    engine.destroy();
  }
}

/// C05: structured mask (mask_json) on a DEFAULT (non-structured) engine must
/// fail with the documented error code 5 + non-empty message, and the engine
/// must stay usable afterwards (one follow-up mask_text still succeeds).
CaseOutcome _c05() {
  final FfiEngine engine = newEngine();
  try {
    try {
      final String out = engine.maskJson('{"a":1}');
      return _fail('C05', 0, '',
          'maskJson unexpectedly succeeded on a default engine: <$out>');
    } on UnsupportedError catch (e) {
      if (e.message == null || e.message!.isEmpty) {
        return _fail('C05', 5, '5', 'empty error message');
      }
      final String followUp = engine.mask('13812345678');
      if (followUp != '138****5678') {
        return _fail('C05', 5, '5',
            'engine unusable after the failed call: <$followUp>');
      }
      return CaseOutcome('C05', true, 5, '5', 'ok (${e.message})');
    }
  } finally {
    engine.destroy();
  }
}

/// C06: 100× create → mask → destroy; every iteration must succeed.
CaseOutcome _c06() {
  const int iterations = 100;
  int okCount = 0;
  for (int i = 0; i < iterations; i++) {
    final FfiEngine engine = newEngine();
    try {
      if (engine.mask('13812345678') == '138****5678') {
        okCount++;
      }
    } finally {
      engine.destroy();
    }
  }
  if (okCount != iterations) {
    return _fail('C06', 0, '$okCount',
        'only $okCount/$iterations create->mask->destroy cycles succeeded');
  }
  return CaseOutcome('C06', true, 0, '$okCount', 'ok');
}

CaseOutcome _eq(String id, int errorCode, String expected, String actual) =>
    actual == expected
        ? CaseOutcome(id, true, errorCode, actual, 'ok')
        : _fail(id, errorCode, actual, 'expected <$expected> got <$actual>');

CaseOutcome _fail(String id, int errorCode, String value, String detail) =>
    CaseOutcome(id, false, errorCode, value, detail);

/// Minimal Flutter shell: runs the same case engine the integration test uses
/// and renders PASS/FAIL per case id.
void main() {
  runApp(const SampleApp());
}

class SampleApp extends StatefulWidget {
  const SampleApp({super.key});

  @override
  State<SampleApp> createState() => _SampleAppState();
}

class _SampleAppState extends State<SampleApp> {
  List<CaseOutcome> _rows = const <CaseOutcome>[];
  bool _running = false;

  Future<void> _run() async {
    setState(() => _running = true);
    final List<CaseOutcome> outcomes = runAllCases();
    setState(() {
      _rows = outcomes;
      _running = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'KylinMask consumer E2E (L4)',
      home: Scaffold(
        appBar: AppBar(title: const Text('KylinMask E2E — android-arm64 Dart')),
        body: Column(
          children: <Widget>[
            Padding(
              padding: const EdgeInsets.all(16),
              child: ElevatedButton(
                onPressed: _running ? null : _run,
                child: Text(_running ? 'Running…' : 'Run all'),
              ),
            ),
            Expanded(
              child: ListView.builder(
                itemCount: _rows.length,
                itemBuilder: (BuildContext context, int i) {
                  final CaseOutcome row = _rows[i];
                  return ListTile(
                    dense: true,
                    leading: Text(row.caseId),
                    title: Text(row.ok ? 'PASS' : 'FAIL'),
                    subtitle: Text('${row.value} — ${row.detail}'),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}
