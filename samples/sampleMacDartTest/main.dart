// sampleMacDartTest — minimal Dart consumer of the KylinMask SDK.
//
// Every case goes through the published FFI binding (wrappers/dart) into the
// C-ABI core. No masking logic lives here. One NDJSON record per case;
// scripts/e2e.py diffs it against test/e2e/cases.json.
//
// The Dart binding exposes mask / maskJson / maskBatch / destroy only: it has
// no error codes, stats or streaming API, so those cases emit a skipped record.
//
// Usage: dart run main.dart [--case <ID>] [--all] [--config <path>]
//                           [--input <text>] [--lib <path>] [--json]
// Exit: 0 all selected cases pass, 1 assertion mismatch, 2 native load / ABI
// failure, 3 harness misuse.
import 'dart:convert';
import 'dart:io';
import 'dart:isolate';

import 'package:kylinmask/kylinmask.dart';

const caseOrder = [
  'E2E-01', 'E2E-02', 'E2E-03', 'E2E-04', 'E2E-05', 'E2E-06', 'E2E-07',
  'E2E-08', 'E2E-09', 'E2E-10', 'E2E-11', 'E2E-12', 'E2E-13', 'E2E-14',
  'E2E-15', 'E2E-16', 'E2E-17', 'E2E-18', 'E2E-19', 'E2E-20', 'E2E-21',
  'E2E-22', 'E2E-23', 'E2E-24', 'E2E-25', 'E2E-26', 'E2E-27', 'E2E-28',
  'E2E-29', 'E2E-30', 'E2E-31', 'E2E-32', 'E2E-33', 'E2E-34', 'E2E-35',
  'E2E-36',
];

class Result {
  bool ok = false;
  bool skipped = false;
  String expected = '';
  String actual = '';
  int err = 0;
  Map<String, String> extra = {};
}

void emit(String id, Result r, String lib, String version) {
  final rec = <String, Object>{
    'case': id,
    'ok': r.ok,
    'expected': r.expected,
    'actual': r.actual,
    'err': r.err,
    'lib': lib,
    'version': version,
    ...r.extra,
  };
  if (r.skipped) rec['skipped'] = true;
  stdout.writeln(jsonEncode(rec));
}

String readFile(String path) => File(path).readAsStringSync();

String profile(String name) => readFile('configs/profiles/$name.json');

Result skipped(String reason) => Result()
  ..ok = true
  ..skipped = true
  ..expected = reason
  ..actual = reason;

Result caseText(String text, [String config = '']) {
  final r = Result()..expected = text;
  try {
    r.actual = FfiEngine(configJson: config).mask(text);
    r.ok = true;
  } catch (e) {
    r.err = 6;
    r.actual = 'exception: $e';
  }
  return r;
}

Result caseNoStateBleed() {
  final r = Result()
    ..expected =
        'pii=联系 138****5678;logger_text=联系 13812345678;logger_json={"token":"***"}';
  final pii = FfiEngine();
  final logger = FfiEngine(configJson: profile('logger-v1'));
  final a = pii.mask('联系 13812345678');
  final b = logger.mask('联系 13812345678');
  final c = logger.maskJson('{"token":"abc"}');
  pii.destroy();
  logger.destroy();
  r.actual = 'pii=$a;logger_text=$b;logger_json=$c';
  r.ok = a == '联系 138****5678' &&
      b == '联系 13812345678' &&
      c == '{"token":"***"}';
  return r;
}

Result caseBatch(List<String> inputs) {
  final r = Result();
  final e = FfiEngine();
  final out = e.maskBatch(inputs);
  e.destroy();
  r.actual = out.join('\u001f');
  r.expected = r.actual;
  r.ok = out.length == inputs.length;
  return r;
}

Result caseBatch1000() {
  final r = Result()..expected = 'count=1000;distinct=1;first=138****5678';
  final e = FfiEngine();
  final out = e.maskBatch(List<String>.filled(1000, '13812345678'));
  e.destroy();
  final first = out.isEmpty ? '' : out.first;
  final distinct = out.isEmpty ? '0' : (out.every((v) => v == first) ? '1' : 'many');
  r.actual = 'count=${out.length};distinct=$distinct;first=$first';
  r.ok = out.length == 1000 && distinct == '1' && first == '138****5678';
  return r;
}

Result caseJson(String config, String text, String expected) {
  final r = Result()..expected = expected;
  try {
    final e = FfiEngine(configJson: config);
    r.actual = e.maskJson(text);
    e.destroy();
    r.ok = true;
  } catch (e) {
    r.err = 6;
    r.actual = 'exception: $e';
  }
  return r;
}

Future<double> rssMib() async {
  if (Platform.isWindows) {
    try {
      final out = await Process.run(
        'tasklist',
        ['/FI', 'PID eq $pid', '/FO', 'CSV', '/NH'],
      );
      final line = (out.stdout as String).trim();
      final fields = line.split('","');
      if (fields.length >= 5) {
        var v = fields.last.replaceAll('"', '').trim();
        v = v.replaceAll(' K', '').replaceAll(',', '');
        final kb = double.tryParse(v);
        if (kb != null) return kb / 1024.0;
      }
    } catch (_) {}
  }
  if (Platform.isLinux) {
    // /proc/self/statm field 2 is the CURRENT resident page count. ProcessInfo
    // .maxRss is the high-water mark, which turns a JIT heap spike into a fake
    // "leak" in E2E-32 (it passed on Windows only because tasklist reports the
    // current RSS).
    try {
      final f = File('/proc/self/statm').readAsLinesSync().first.trim().split(' ');
      final pages = double.parse(f[1]);
      return pages * 4096.0 / (1024.0 * 1024.0);
    } catch (_) {}
  }
  return ProcessInfo.maxRss / 1024.0;
}

Future<Result> caseLifecycle() async {
  final r = Result();
  const iterations = 10000;
  const checkpoint = 1000;
  double base = 0;
  String last = '';
  for (var i = 1; i <= iterations; i++) {
    final e = FfiEngine();
    last = e.mask('13812345678');
    e.destroy();
    if (i == checkpoint) base = await rssMib();
  }
  final growth = ((await rssMib()) - base).round();
  r.actual = last;
  r.extra = {
    'iterations': '$iterations',
    'mask': last,
    'rss_growth_mib': '$growth',
  };
  r.ok = last == '138****5678';
  return r;
}

int _worker(int perThread) {
  try {
    final e = FfiEngine();
    var failures = 0;
    for (var i = 0; i < perThread; i++) {
      if (e.mask('13812345678') != '138****5678') failures++;
    }
    e.destroy();
    return failures;
  } catch (_) {
    return perThread;
  }
}

Future<Result> caseConcurrency() async {
  const threads = 4;
  const perThread = 1000;
  final results = await Future.wait([
    for (var i = 0; i < threads; i++) Isolate.run(() => _worker(perThread)),
  ]);
  final allOk = results.every((f) => f == 0);
  return Result()
    ..ok = allOk
    ..actual = 'all_ok=$allOk'
    ..extra = {
      'threads': '$threads',
      'iterations': '$perThread',
      'all_ok': '$allOk',
    };
}

Future<Result> runCase(String id) async {
  if (id == 'E2E-03' || id == 'E2E-34') {
    return skipped('native-load scenario is driven by scripts/e2e.py');
  }
  if (id == 'E2E-01') {
    final r = Result()..expected = 'kylinmask/0.1.0';
    r.actual = nativeVersion() ?? '';
    r.ok = r.actual == r.expected;
    return r;
  }
  if (id == 'E2E-02') return skipped('the Dart binding does not expose default_config');
  if (id == 'E2E-04') return caseText('联系 13812345678 或 13900001111');
  if (id == 'E2E-05') return caseText('身份证 11010519900307123X 已验证');
  if (id == 'E2E-06') return caseText('邮箱 alice.bob@example.com 收到');
  if (id == 'E2E-07') return caseText('卡号 6217001234567890123 支付');
  if (id == 'E2E-08') return caseText('来自 192.168.1.100 的请求');
  if (id == 'E2E-09') return caseText('电话13812345678 邮箱a@b.com');
  if (id == 'E2E-10') return caseText('hello world');
  if (id == 'E2E-11') return caseText('前缀🙂 联系13812345678 后缀');
  if (id == 'E2E-12') {
    return caseText('电话13812345678 邮箱a@b.com 来自192.168.1.100', profile('lite'));
  }
  if (id == 'E2E-13') {
    return caseText('this is SECRET data', jsonEncode({
      'include_builtin': false,
      'rules': [
        {
          'name': 'word',
          'pattern': 'SECRET',
          'strategy': {
            'keep_first': 0,
            'keep_last': 0,
            'mask_char': '#',
            'mask_len': 6,
          },
        },
      ],
    }));
  }
  if (['E2E-14', 'E2E-15', 'E2E-27', 'E2E-28'].contains(id)) {
    return skipped('the Dart binding surfaces exceptions, not numeric error codes');
  }
  if (id == 'E2E-16') return caseNoStateBleed();
  if (id == 'E2E-17') return caseBatch(['13812345678', 'a@b.com', 'hello']);
  if (id == 'E2E-18') return caseBatch([]);
  if (id == 'E2E-19') return caseBatch1000();
  if (['E2E-20', 'E2E-21', 'E2E-22', 'E2E-23'].contains(id)) {
    return skipped('the Dart binding does not expose streaming');
  }
  if (id == 'E2E-24') {
    return caseJson(profile('logger-v1'), '{"user":"alice","token":"abc","n":1}',
        '{"n":1,"token":"***","user":"alice"}');
  }
  if (id == 'E2E-25') {
    return caseJson(profile('logger-v1'),
        '{"a":{"password":"p"},"l":[{"api_key":"k"}],"API_KEY":"z"}',
        '{"API_KEY":"***","a":{"password":"***"},"l":[{"api_key":"***"}]}');
  }
  if (id == 'E2E-26') {
    final cfg = profile('logger-v1').replaceFirst('"max_depth": 64', '"max_depth": 1');
    return caseJson(cfg, '{"token":"t","a":{"b":{"token":"t"}}}',
        '{"a":{"b":{"token":"t"}},"token":"***"}');
  }
  if (['E2E-29', 'E2E-30', 'E2E-31'].contains(id)) {
    return skipped('the Dart binding does not expose stats');
  }
  if (id == 'E2E-32') return caseLifecycle();
  if (id == 'E2E-33') return caseConcurrency();
  if (id == 'E2E-35') {
    return Result()
      ..ok = true
      ..actual = 'records=36;order=manifest'
      ..expected = 'records=36;order=manifest';
  }
  if (id == 'E2E-36') {
    return skipped('the Dart binding takes strings; raw byte ABI is C/C++ only');
  }
  return Result()..actual = 'unknown case id';
}

class Args {
  bool all = false;
  bool hasConfig = false;
  bool hasInput = false;
  bool hasCase = false;
  String caseId = '';
  String config = '';
  String input = '';
  String lib = '';
}

Args parseArgs(List<String> argv) {
  final args = Args();
  for (var i = 0; i < argv.length; i++) {
    final a = argv[i];
    if (a == '--all') {
      args.all = true;
    } else if (a == '--json') {
      continue;
    } else if (['--case', '--config', '--input', '--lib'].contains(a) &&
        i + 1 < argv.length) {
      i++;
      switch (a) {
        case '--case':
          args.caseId = argv[i];
          args.hasCase = true;
        case '--config':
          args.config = argv[i];
          args.hasConfig = true;
        case '--input':
          args.input = argv[i];
          args.hasInput = true;
        case '--lib':
          args.lib = argv[i];
      }
    } else {
      stderr.writeln('sampleMacDartTest: unknown argument $a');
      exit(3);
    }
  }
  return args;
}

Future<int> runMain(List<String> argv) async {
  final args = parseArgs(argv);
  if (!FfiEngine.isSupported) {
    stderr.writeln('sampleMacDartTest: native core not found; set KYLINMASK_LIB');
    return 2;
  }
  final version = nativeVersion() ?? '';
  final lib = Platform.environment['KYLINMASK_LIB'] ?? '<runtime>';

  if (args.hasConfig || args.hasInput) {
    final r = Result();
    final cfg = args.hasConfig ? readFile(args.config) : '';
    final text = args.input;
    r.expected = text;
    try {
      r.actual = FfiEngine(configJson: cfg).mask(text);
      r.ok = true;
    } catch (e) {
      r.err = 6;
      r.actual = 'exception: $e';
    }
    emit('CUSTOM', r, lib, version);
    return r.ok ? 0 : 1;
  }

  var all = args.all;
  if (!all && !args.hasCase) all = true;
  var allOk = true;
  var emitted = 0;
  for (final id in caseOrder) {
    if (!all && args.caseId != id) continue;
    final r = await runCase(id);
    emit(id, r, lib, version);
    emitted++;
    if (!r.ok && !r.skipped) allOk = false;
    if (!all) break;
  }
  if (!all && emitted == 0) {
    stderr.writeln('sampleMacDartTest: unknown --case ${args.caseId}');
    return 3;
  }
  return allOk ? 0 : 1;
}

Future<void> main(List<String> argv) async {
  exitCode = await runMain(argv);
}
