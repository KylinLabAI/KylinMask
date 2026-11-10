// Pure-JS LiteEngine tests: canonical fixture conformance + structured
// masking behavior. Zero dependencies — uses the node:test runner.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { LiteEngine } from '../lib/engine.js';

const repoRoot = fileURLToPath(new URL('../../..', import.meta.url));
const fixture = JSON.parse(
  readFileSync(new URL('../../../test/fixtures/cases.json', import.meta.url), 'utf8')
);
const loggerV1 = readFileSync(
  new URL('../../../configs/profiles/logger-v1.json', import.meta.url),
  'utf8'
);

test('conformance fixtures are byte-identical', () => {
  let skipped = 0;
  for (const c of fixture.cases) {
    const kind = c.kind ?? 'mask';
    switch (kind) {
      case 'mask':
      case 'json': {
        const eng = new LiteEngine(c.config ? JSON.stringify(c.config) : undefined);
        assert.equal(
          kind === 'mask' ? eng.mask(c.input) : eng.maskJson(c.input),
          c.expected,
          `case ${c.name} diverged`
        );
        break;
      }
      case 'batch': {
        const eng = new LiteEngine(c.config ? JSON.stringify(c.config) : undefined);
        assert.deepEqual(eng.maskBatch(c.inputs), c.expected, `case ${c.name} diverged`);
        break;
      }
      case 'stream':
      case 'stats':
      case 'error':
        // Not in the wasm-bindgen export set (mask/maskBatch/maskJson only) —
        // asserted by the native runners (see test/README.md coverage table).
        skipped++;
        console.log(`skip ${c.name} (${kind} not in the wasm export set)`);
        break;
      default:
        assert.fail(`unknown case kind: ${kind}`);
    }
  }
  if (skipped) console.log(`conformance: ${skipped} fixture case(s) skipped`);
});

test('masks phone, idcard, bankcard, email and IP like the core', () => {
  const eng = new LiteEngine();
  assert.equal(eng.mask('联系 13812345678 或 13900001111'), '联系 138****5678 或 139****1111');
  assert.equal(eng.mask('身份证 11010519900307123X 已验证'), '身份证 110105********123X 已验证');
  assert.equal(eng.mask('卡号 6217001234567890123 支付'), '卡号 621700********90123 支付');
  assert.equal(eng.mask('邮箱 alice.bob@example.com 收到'), '邮箱 a****@example.com 收到');
  assert.equal(eng.mask('来自 192.168.1.100 的请求'), '来自 ***.***.*.*** 的请求');
});

test('structured masking with logger-v1 profile', () => {
  const eng = new LiteEngine(loggerV1);
  assert.equal(eng.maskJson('{"token":"abc"}'), '{"token":"***"}');
  // Structured mode replaces deny-listed key values only and re-serializes
  // keys in sorted order — the byte-identical contract every SDK shares.
  assert.equal(
    eng.maskJson('{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}'),
    '{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}'
  );
});

test('structured replaces entire value of denied containers', () => {
  const eng = new LiteEngine(loggerV1);
  assert.equal(eng.maskJson('{"secret":{"inner":"data"},"n":3}'), '{"n":3,"secret":"***"}');
});

test('maskJson without structured config throws', () => {
  const eng = new LiteEngine();
  assert.throws(() => eng.maskJson('{"token":"abc"}'), /no structured config/);
});

test('structured rejects invalid JSON', () => {
  const eng = new LiteEngine(loggerV1);
  assert.throws(() => eng.maskJson('{not-json}'), SyntaxError);
});

test('case-insensitive deny-list and nesting', () => {
  const eng = new LiteEngine(loggerV1);
  assert.equal(
    eng.maskJson('{"user":{"name":"a","API_KEY":"k"},"list":[{"phone":"1"}],"plain":"x"}'),
    '{"list":[{"phone":"***"}],"plain":"x","user":{"API_KEY":"***","name":"a"}}'
  );
});

test('maskBatch matches single calls', () => {
  const eng = new LiteEngine();
  const inputs = ['a@b.com', '13812345678', 'no secrets here'];
  const batch = eng.maskBatch(inputs);
  assert.equal(batch.length, inputs.length);
  for (let i = 0; i < inputs.length; i++) assert.equal(batch[i], eng.mask(inputs[i]));
});

test('engine is reusable across calls (global regexes reset)', () => {
  const eng = new LiteEngine();
  for (let i = 0; i < 3; i++) {
    assert.equal(eng.mask('call 13812345678'), 'call 138****5678');
  }
});
