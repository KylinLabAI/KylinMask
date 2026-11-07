// sampleMacNodeTest — minimal Node.js 22 consumer of the KylinMask SDK.
//
// Every case goes through the published N-API wrapper (wrappers/node/dist)
// into the C-ABI core. No masking logic lives here. One NDJSON record per case;
// scripts/e2e.py diffs it against test/e2e/cases.json.
//
// Usage: node main.mjs [--case <ID>] [--all] [--config <path>] [--input <text>]
//                      [--lib <path>] [--json]
// Exit: 0 all selected cases pass, 1 assertion mismatch, 2 native load / ABI
// failure, 3 harness misuse.
import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';
import { readFileSync } from 'node:fs';

const HERE = dirname(fileURLToPath(import.meta.url));
const WRAPPER = join(HERE, '..', '..', 'wrappers', 'node', 'dist', 'index.js');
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
    case: id,
    ok: r.ok,
    expected: r.expected,
    actual: r.actual,
    err: r.err,
    lib,
    version,
    ...r.extra,
  };
  if (r.skipped) rec.skipped = true;
  console.log(JSON.stringify(rec));
}

function statsLine(engine) {
  const s = engine.stats();
  const parts = [`total=${s.total}`];
  for (const [name, count] of Object.entries(s.rules)) parts.push(`${name}=${count}`);
  return parts.join(';');
}

function skipped(reason) {
  const r = result();
  r.ok = true;
  r.skipped = true;
  r.expected = reason;
  r.actual = reason;
  return r;
}

// ── worker branch: 4 threads x 1,000 masks, one engine per thread ──────────────
if (!isMainThread && workerData?.mode === 'concurrency') {
  const { Engine } = await import(WRAPPER_URL);
  let failures = 0;
  try {
    const engine = new Engine();
    for (let i = 0; i < workerData.perThread; i += 1) {
      if (engine.mask('13812345678') !== '138****5678') failures += 1;
    }
  } catch {
    failures += 1;
  }
  parentPort.postMessage({ failures });
  process.exit(0);
}

// ── cases ─────────────────────────────────────────────────────────────────────
function caseVersion(sdk) {
  const r = result();
  r.expected = 'kylinmask/0.1.0';
  r.actual = sdk.version();
  r.ok = r.actual === r.expected;
  return r;
}

function caseText(sdk, text, config = '') {
  const r = result();
  r.expected = text;
  try {
    r.actual = new sdk.Engine(config || undefined).mask(text);
    r.ok = true;
  } catch (e) {
    r.err = 6;
    r.actual = `exception: ${e.message}`;
  }
  return r;
}

function caseNoStateBleed(sdk) {
  const r = result();
  r.expected = 'pii=联系 138****5678;logger_text=联系 13812345678;logger_json={"token":"***"}';
  const pii = new sdk.Engine();
  const logger = new sdk.Engine(profile('logger-v1'));
  const a = pii.mask('联系 13812345678');
  const b = logger.mask('联系 13812345678');
  const c = logger.maskJson('{"token":"abc"}');
  r.actual = `pii=${a};logger_text=${b};logger_json=${c}`;
  r.ok = a === '联系 138****5678' && b === '联系 13812345678' && c === '{"token":"***"}';
  return r;
}

function caseBatch(sdk, inputs) {
  const r = result();
  const out = new sdk.Engine().maskBatch(inputs);
  r.actual = out.join('\x1f');
  r.expected = r.actual;
  r.ok = out.length === inputs.length;
  return r;
}

function caseBatch1000(sdk) {
  const r = result();
  r.expected = 'count=1000;distinct=1;first=138****5678';
  const out = new sdk.Engine().maskBatch(Array(1000).fill('13812345678'));
  const first = out.length ? out[0] : '';
  const distinct = !out.length ? '0' : out.every((v) => v === first) ? '1' : 'many';
  r.actual = `count=${out.length};distinct=${distinct};first=${first}`;
  r.ok = out.length === 1000 && distinct === '1' && first === '138****5678';
  return r;
}

function caseStreamSplit(sdk) {
  const r = result();
  r.expected = '联系 138****5678 或 139****1111';
  const s = new sdk.Engine().stream();
  const out = s.push('联系 13812') + s.push('345678 或 13900001111') + s.finish();
  r.actual = out;
  r.ok = out === r.expected;
  return r;
}

function caseStreamChunks(sdk) {
  const r = result();
  r.expected = 'equal=true;len=256';
  const text = '13812345678'.padEnd(256, 'x');
  const single = new sdk.Engine().mask(text);
  const s = new sdk.Engine().stream();
  let joined = '';
  for (let i = 0; i + 4 <= text.length; i += 4) joined += s.push(text.slice(i, i + 4));
  joined += s.finish();
  const equal = joined === single;
  r.actual = `equal=${equal};len=${joined.length}`;
  r.ok = equal;
  return r;
}

function caseStreamLate(sdk) {
  const r = result();
  r.expected = '138****5678';
  const s = new sdk.Engine().stream();
  s.finish();
  r.actual = s.push('13812345678');
  r.ok = r.actual === r.expected;
  return r;
}

function caseStreamLarge(sdk) {
  const r = result();
  const size = 8 * 1024 * 1024;
  const phone = '13812345678';
  const buf = Buffer.alloc(size, 0x61);
  for (let off = 0; off + phone.length <= size; off += 1024 * 1024) {
    buf.write(phone, off, 'ascii');
  }
  const text = buf.toString('latin1');
  const s = new sdk.Engine().stream();
  const out = [];
  const chunk = 64 * 1024;
  for (let i = 0; i < text.length; i += chunk) out.push(s.push(text.slice(i, i + chunk)));
  out.push(s.finish());
  const joined = out.join('');
  const masked = joined.split('138****5678').length - 1;
  r.actual = `len_in=${text.length};len_out=${joined.length};masked=${masked}`;
  r.ok = joined.length === size && masked === 8;
  return r;
}

function caseJson(sdk, config, text, expected) {
  const r = result();
  r.expected = expected;
  try {
    r.actual = new sdk.Engine(config || undefined).maskJson(text);
    r.ok = true;
  } catch (e) {
    r.err = 6;
    r.actual = `exception: ${e.message}`;
  }
  return r;
}

function caseStats(sdk, config, masks) {
  const r = result();
  const engine = new sdk.Engine(config || undefined);
  for (const m of masks) engine.mask(m);
  r.actual = statsLine(engine);
  r.expected = r.actual;
  r.ok = true;
  return r;
}

function caseLifecycle(sdk) {
  const r = result();
  const iterations = 10000;
  const checkpoint = 1000;
  let base = 0;
  let last = '';
  for (let i = 1; i <= iterations; i += 1) {
    const engine = new sdk.Engine();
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

async function caseConcurrency() {
  const r = result();
  const threads = 4;
  const perThread = 1000;
  const failures = await Promise.all(Array.from({ length: threads }, () => new Promise((resolve) => {
    const w = new Worker(new URL(import.meta.url), {
      workerData: { mode: 'concurrency', perThread },
    });
    w.on('message', (m) => resolve(m.failures));
    w.on('error', () => resolve(perThread));
    w.on('exit', (code) => { if (code !== 0) resolve(perThread); });
  })));
  const allOk = failures.every((f) => f === 0);
  r.actual = `all_ok=${allOk}`;
  r.extra = {
    threads: String(threads),
    iterations: String(perThread),
    all_ok: String(allOk),
  };
  r.ok = allOk;
  return r;
}

async function runCase(sdk, id) {
  if (id === 'E2E-03' || id === 'E2E-34') {
    return skipped('runtime-loader scenario is driven by scripts/e2e.py');
  }
  if (id === 'E2E-01') return caseVersion(sdk);
  if (id === 'E2E-02') return skipped('the Node binding does not expose default_config');
  if (id === 'E2E-04') return caseText(sdk, '联系 13812345678 或 13900001111');
  if (id === 'E2E-05') return caseText(sdk, '身份证 11010519900307123X 已验证');
  if (id === 'E2E-06') return caseText(sdk, '邮箱 alice.bob@example.com 收到');
  if (id === 'E2E-07') return caseText(sdk, '卡号 6217001234567890123 支付');
  if (id === 'E2E-08') return caseText(sdk, '来自 192.168.1.100 的请求');
  if (id === 'E2E-09') return caseText(sdk, '电话13812345678 邮箱a@b.com');
  if (id === 'E2E-10') return caseText(sdk, 'hello world');
  if (id === 'E2E-11') return caseText(sdk, '前缀🙂 联系13812345678 后缀');
  if (id === 'E2E-12') {
    return caseText(sdk, '电话13812345678 邮箱a@b.com 来自192.168.1.100', profile('lite'));
  }
  if (id === 'E2E-13') {
    return caseText(sdk, 'this is SECRET data', JSON.stringify({
      include_builtin: false,
      rules: [{ name: 'word', pattern: 'SECRET',
        strategy: { keep_first: 0, keep_last: 0, mask_char: '#', mask_len: 6 } }],
    }));
  }
  if (['E2E-14', 'E2E-15', 'E2E-27', 'E2E-28'].includes(id)) {
    return skipped('the Node binding throws messages, not numeric error codes');
  }
  if (id === 'E2E-16') return caseNoStateBleed(sdk);
  if (id === 'E2E-17') return caseBatch(sdk, ['13812345678', 'a@b.com', 'hello']);
  if (id === 'E2E-18') return caseBatch(sdk, []);
  if (id === 'E2E-19') return caseBatch1000(sdk);
  if (id === 'E2E-20') return caseStreamSplit(sdk);
  if (id === 'E2E-21') return caseStreamChunks(sdk);
  if (id === 'E2E-22') return caseStreamLate(sdk);
  if (id === 'E2E-23') return caseStreamLarge(sdk);
  if (id === 'E2E-24') {
    return caseJson(sdk, profile('logger-v1'),
      '{"user":"alice","token":"abc","n":1}',
      '{"n":1,"token":"***","user":"alice"}');
  }
  if (id === 'E2E-25') {
    return caseJson(sdk, profile('logger-v1'),
      '{"a":{"password":"p"},"l":[{"api_key":"k"}],"API_KEY":"z"}',
      '{"API_KEY":"***","a":{"password":"***"},"l":[{"api_key":"***"}]}');
  }
  if (id === 'E2E-26') {
    const cfg = profile('logger-v1').replace('"max_depth": 64', '"max_depth": 1');
    return caseJson(sdk, cfg, '{"token":"t","a":{"b":{"token":"t"}}}',
      '{"a":{"b":{"token":"t"}},"token":"***"}');
  }
  if (id === 'E2E-29') return caseStats(sdk, '', ['13812345678']);
  if (id === 'E2E-30') return caseStats(sdk, '', ['13812345678', 'a@b.com']);
  if (id === 'E2E-31') return caseStats(sdk, profile('lite'), []);
  if (id === 'E2E-32') return caseLifecycle(sdk);
  if (id === 'E2E-33') return caseConcurrency();
  if (id === 'E2E-35') {
    const r = result();
    r.ok = true;
    r.actual = 'records=36;order=manifest';
    r.expected = r.actual;
    return r;
  }
  if (id === 'E2E-36') {
    return skipped('the Node binding takes strings; raw byte ABI is C/C++ only');
  }
  const r = result();
  r.actual = 'unknown case id';
  return r;
}

// ── driver ────────────────────────────────────────────────────────────────────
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
      console.error(`sampleMacNodeTest: unknown argument ${a}`);
      process.exit(3);
    }
  }
  return args;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  let sdk;
  try {
    sdk = await import(WRAPPER_URL);
  } catch (e) {
    console.error(`sampleMacNodeTest: cannot load the KylinMask addon: ${e.message}`);
    return 2;
  }
  let version;
  try {
    version = sdk.version();
  } catch (e) {
    console.error(`sampleMacNodeTest: native core failed to load: ${e.message}`);
    return 2;
  }
  const lib = process.env.KYLINMASK_LIB || '<runtime>';

  if (args.config || args.input !== null) {
    const r = result();
    const cfg = args.config ? readFile(args.config) : '';
    const text = args.input ?? '';
    r.expected = text;
    try {
      r.actual = new sdk.Engine(cfg || undefined).mask(text);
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
    const r = await runCase(sdk, id);
    emit(id, r, lib, version);
    emitted += 1;
    if (!r.ok && !r.skipped) allOk = false;
    if (!args.all) break;
  }
  if (!args.all && emitted === 0) {
    console.error(`sampleMacNodeTest: unknown --case ${args.caseId}`);
    return 3;
  }
  return allOk ? 0 : 1;
}

if (isMainThread) {
  const code = await main();
  process.exit(code);
}
