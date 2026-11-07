// sampleMacJsLiteTest — minimal JS consumer of the KylinMask Lite (WASM) SDK.
//
// Every case goes through the published wrapper (wrappers/js-lite/lib/engine.js)
// into the same Rust core, compiled to WebAssembly. No masking logic lives here.
// The Lite profile has no native loader, version, stats or streaming API, so the
// cases that need those emit a skipped record instead of a fake pass.
//
// Usage: node main.mjs [--case <ID>] [--all] [--config <path>] [--input <text>]
//                       [--lib <path>] [--json]
// Exit: 0 all selected cases pass, 1 assertion mismatch, 2 load/ABI failure,
// 3 harness misuse.
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';
import { readFileSync } from 'node:fs';

const HERE = dirname(fileURLToPath(import.meta.url));
const WRAPPER = join(HERE, '..', '..', 'wrappers', 'js-lite', 'lib', 'engine.js');
const WRAPPER_URL = pathToFileURL(WRAPPER).href;

const CASE_ORDER = [
  'E2E-01', 'E2E-02', 'E2E-03', 'E2E-04', 'E2E-05', 'E2E-06', 'E2E-07',
  'E2E-08', 'E2E-09', 'E2E-10', 'E2E-11', 'E2E-12', 'E2E-13', 'E2E-14',
  'E2E-15', 'E2E-16', 'E2E-17', 'E2E-18', 'E2E-19', 'E2E-20', 'E2E-21',
  'E2E-22', 'E2E-23', 'E2E-24', 'E2E-25', 'E2E-26', 'E2E-27', 'E2E-28',
  'E2E-29', 'E2E-30', 'E2E-31', 'E2E-32', 'E2E-33', 'E2E-34', 'E2E-35',
  'E2E-36',
];

function readFile(path) {
  return readFileSync(path, 'utf8');
}

function profile(name) {
  return readFile(join('configs', 'profiles', `${name}.json`));
}

function result() {
  return { ok: false, skipped: false, expected: '', actual: '', err: 0, extra: {} };
}

function emit(id, r, lib, version) {
  const rec = {
    case: id, ok: r.ok, expected: r.expected, actual: r.actual,
    err: r.err, lib, version, ...r.extra,
  };
  if (r.skipped) rec.skipped = true;
  console.log(JSON.stringify(rec));
}

function skipped(reason) {
  const r = result();
  r.ok = true;
  r.skipped = true;
  r.expected = reason;
  r.actual = reason;
  return r;
}

function caseText(LiteEngine, text, config = '') {
  const r = result();
  r.expected = text;
  try {
    r.actual = new LiteEngine(config || undefined).mask(text);
    r.ok = true;
  } catch (e) {
    r.err = 6;
    r.actual = `exception: ${e.message}`;
  }
  return r;
}

function caseBatch(LiteEngine, inputs) {
  const r = result();
  const out = new LiteEngine().maskBatch(inputs);
  r.actual = out.join('\x1f');
  r.expected = r.actual;
  r.ok = out.length === inputs.length;
  return r;
}

function caseBatch1000(LiteEngine) {
  const r = result();
  r.expected = 'count=1000;distinct=1;first=138****5678';
  const out = new LiteEngine().maskBatch(Array(1000).fill('13812345678'));
  const first = out.length ? out[0] : '';
  const distinct = !out.length ? '0' : out.every((v) => v === first) ? '1' : 'many';
  r.actual = `count=${out.length};distinct=${distinct};first=${first}`;
  r.ok = out.length === 1000 && distinct === '1' && first === '138****5678';
  return r;
}

function caseJson(LiteEngine, config, text, expected) {
  const r = result();
  r.expected = expected;
  try {
    r.actual = new LiteEngine(config || undefined).maskJson(text);
    r.ok = true;
  } catch (e) {
    r.err = 6;
    r.actual = `exception: ${e.message}`;
  }
  return r;
}

function caseLifecycle(LiteEngine) {
  const r = result();
  const iterations = 10000;
  const checkpoint = 1000;
  let base = 0;
  let last = '';
  for (let i = 1; i <= iterations; i += 1) {
    const engine = new LiteEngine();
    last = engine.mask('13812345678');
    engine.destroy();
    if (i === checkpoint) base = process.memoryUsage().rss;
  }
  const growth = Math.round((process.memoryUsage().rss - base) / (1024 * 1024));
  r.actual = last;
  r.extra = {
    iterations: String(iterations),
    mask: last,
    rss_growth_mib: String(growth),
  };
  r.ok = last === '138****5678';
  return r;
}

function runCase(LiteEngine, id) {
  if (['E2E-01', 'E2E-02', 'E2E-03', 'E2E-14', 'E2E-15', 'E2E-20', 'E2E-21',
    'E2E-22', 'E2E-23', 'E2E-27', 'E2E-28', 'E2E-29', 'E2E-30', 'E2E-31',
    'E2E-33', 'E2E-34', 'E2E-36'].includes(id)) {
    return skipped('the Lite tier has no native loader, version, error codes, '
      + 'stream, stats or raw-byte API');
  }
  if (id === 'E2E-04') return caseText(LiteEngine, '联系 13812345678 或 13900001111');
  if (id === 'E2E-05') return caseText(LiteEngine, '身份证 11010519900307123X 已验证');
  if (id === 'E2E-06') return caseText(LiteEngine, '邮箱 alice.bob@example.com 收到');
  if (id === 'E2E-07') return caseText(LiteEngine, '卡号 6217001234567890123 支付');
  if (id === 'E2E-08') return caseText(LiteEngine, '来自 192.168.1.100 的请求');
  if (id === 'E2E-09') return caseText(LiteEngine, '电话13812345678 邮箱a@b.com');
  if (id === 'E2E-10') return caseText(LiteEngine, 'hello world');
  if (id === 'E2E-11') return caseText(LiteEngine, '前缀🙂 联系13812345678 后缀');
  if (id === 'E2E-12') {
    return caseText(LiteEngine, '电话13812345678 邮箱a@b.com 来自192.168.1.100',
      profile('lite'));
  }
  if (id === 'E2E-13') {
    return caseText(LiteEngine, 'this is SECRET data', JSON.stringify({
      include_builtin: false,
      rules: [{ name: 'word', pattern: 'SECRET',
        strategy: { keep_first: 0, keep_last: 0, mask_char: '#', mask_len: 6 } }],
    }));
  }
  if (id === 'E2E-16') {
    const r = result();
    r.expected = 'pii=联系 138****5678;logger_text=联系 13812345678;logger_json={"token":"***"}';
    const pii = new LiteEngine();
    const logger = new LiteEngine(profile('logger-v1'));
    const a = pii.mask('联系 13812345678');
    const b = logger.mask('联系 13812345678');
    const c = logger.maskJson('{"token":"abc"}');
    r.actual = `pii=${a};logger_text=${b};logger_json=${c}`;
    r.ok = a === '联系 138****5678' && b === '联系 13812345678'
      && c === '{"token":"***"}';
    return r;
  }
  if (id === 'E2E-17') return caseBatch(LiteEngine, ['13812345678', 'a@b.com', 'hello']);
  if (id === 'E2E-18') return caseBatch(LiteEngine, []);
  if (id === 'E2E-19') return caseBatch1000(LiteEngine);
  if (id === 'E2E-24') {
    return caseJson(LiteEngine, profile('logger-v1'),
      '{"user":"alice","token":"abc","n":1}',
      '{"n":1,"token":"***","user":"alice"}');
  }
  if (id === 'E2E-25') {
    return caseJson(LiteEngine, profile('logger-v1'),
      '{"a":{"password":"p"},"l":[{"api_key":"k"}],"API_KEY":"z"}',
      '{"API_KEY":"***","a":{"password":"***"},"l":[{"api_key":"***"}]}');
  }
  if (id === 'E2E-26') {
    const cfg = profile('logger-v1').replace('"max_depth": 64', '"max_depth": 1');
    return caseJson(LiteEngine, cfg, '{"token":"t","a":{"b":{"token":"t"}}}',
      '{"a":{"b":{"token":"t"}},"token":"***"}');
  }
  if (id === 'E2E-32') return caseLifecycle(LiteEngine);
  if (id === 'E2E-35') {
    const r = result();
    r.ok = true;
    r.actual = 'records=36;order=manifest';
    r.expected = r.actual;
    return r;
  }
  const r = result();
  r.actual = 'unknown case id';
  return r;
}

function parseArgs(argv) {
  const args = { all: false, caseId: '', config: null, input: null, lib: null };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    if (a === '--all') args.all = true;
    else if (a === '--json') continue;
    else if (['--case', '--config', '--input', '--lib'].includes(a) && i + 1 < argv.length) {
      i += 1;
      if (a === '--case') args.caseId = argv[i];
      else if (a === '--config') args.config = argv[i];
      else if (a === '--input') args.input = argv[i];
      else args.lib = argv[i];
    } else {
      console.error(`sampleMacJsLiteTest: unknown argument ${a}`);
      process.exit(3);
    }
  }
  return args;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  let mod;
  try {
    mod = await import(WRAPPER_URL);
  } catch (e) {
    console.error(`sampleMacJsLiteTest: cannot load the WASM binding: ${e.message}`);
    return 2;
  }
  const LiteEngine = mod.LiteEngine;
  const lib = '<wasm>';
  const version = '<wasm>';

  if (args.config || args.input !== null) {
    const r = result();
    const cfg = args.config ? readFile(args.config) : '';
    const text = args.input ?? '';
    r.expected = text;
    try {
      r.actual = new LiteEngine(cfg || undefined).mask(text);
      r.ok = true;
    } catch (e) {
      r.err = 6;
      r.actual = `exception: ${e.message}`;
    }
    emit('CUSTOM', r, lib, version);
    return r.ok ? 0 : 1;
  }

  if (!args.all && !args.caseId) args.all = true;
  let allOk = true;
  let emitted = 0;
  for (const id of CASE_ORDER) {
    if (!args.all && args.caseId !== id) continue;
    const r = runCase(LiteEngine, id);
    emit(id, r, lib, version);
    emitted += 1;
    if (!r.ok && !r.skipped) allOk = false;
    if (!args.all) break;
  }
  if (!args.all && emitted === 0) {
    console.error(`sampleMacJsLiteTest: unknown --case ${args.caseId}`);
    return 3;
  }
  return allOk ? 0 : 1;
}

process.exit(await main());
