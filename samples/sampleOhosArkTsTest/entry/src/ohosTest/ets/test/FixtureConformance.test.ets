import { abilityDelegatorRegistry } from '@kit.TestKit';
import { util } from '@kit.ArkTS';
import { resourceManager } from '@kit.LocalizationKit';
import { describe, expect, it } from '@ohos/hypium';
import { MaskEngine } from '@kylinlab/kylinmask';

/**
 * Cross-language fixture conformance on the OHOS entry point (byte-identical
 * contract, K8). The canonical fixture set lives in test/fixtures/cases.json;
 * the e2e runner stages a rawfile copy (`fixtures/cases.json`) before the
 * hypium suite runs, so the device never recomputes expected values.
 *
 * Per-case kinds mirror the orchestrator's contract: mask/batch/stream/stats/
 * json are compared byte-identically; the `error` kind verifies the op throws
 * (the ArkTS SDK exposes no numeric err code — recorded as a skipped detail,
 * never a silent pass).
 */

// Parsed shape of one fixture case (all fields optional except `name`; the
// kind defaults to `mask` exactly like the orchestrator's `compare`).
interface RawCase {
  name: string;
  kind?: string;
  input?: string;
  inputs?: string[];
  chunks?: string[];
  op?: string;
  expected?: Object;
}

interface FixtureFile {
  cases: RawCase[];
}

interface FixtureCase {
  name: string;
  kind: string;
  input: string;
  inputs: string[];
  chunks: string[];
  config: string;
  configRaw: string;
  op: string;
  expected: Object;
}

// The fixture's `expected` object for the `stats` kind: {"total": n, "rules":
// {name: count}}. Only the `rules` map stays a Record (dynamic keys); the
// five builtin rule names are the universe (RULE_ORDER drives the compare).
interface StatsExpected {
  total: number;
  rules: Record<string, number>;
}

const RULE_ORDER: string[] = ['phone', 'idcard', 'email', 'bankcard', 'ip'];

// Per-case config JSON (must equal the fixture's `config` object; kept
// explicit instead of re-serializing parsed JSON on-device) and, for the
// `create` error case, the fixture's `config_raw` payload. Both are embedded
// copies under the keep-in-sync rule of the fixture set.
interface CaseJson {
  config: string;
  configRaw: string;
}

function caseJson(config: string, configRaw: string): CaseJson {
  return { config: config, configRaw: configRaw };
}

const CASE_JSON: Map<string, CaseJson> = new Map<string, CaseJson>([
  ['custom_word_rule', caseJson('{"include_builtin":false,"rules":'
    + '[{"name":"word","pattern":"SECRET","strategy":{"keep_first":0,'
    + '"keep_last":0,"mask_char":"#","mask_len":6}}]}', '')],
  ['json_structured_deny_token', caseJson('{"version":1,"include_builtin":'
    + 'false,"rules":[],"structured":{"key_denylist":["token"],'
    + '"value_mask":"***","max_depth":1}}', '')],
  ['error_mask_json_invalid', caseJson('{"version":1,"include_builtin":'
    + 'false,"rules":[],"structured":{"key_denylist":["token"],'
    + '"value_mask":"***","max_depth":1}}', '')],
  ['error_create_malformed', caseJson('', '{')],
]);

interface CaseResult {
  ok: boolean;
  detail: string;
  skipped: boolean;
}

function ok(name: string): CaseResult {
  return { ok: true, detail: 'ok', skipped: false };
}

function fail(name: string, why: string): CaseResult {
  return { ok: false, detail: why, skipped: false };
}

function skippedCase(name: string, why: string): CaseResult {
  return { ok: true, detail: why, skipped: true };
}

function readFixtureText(resMgr: resourceManager.ResourceManager): string {
  const bytes: Uint8Array = resMgr.getRawFileContentSync('fixtures/cases.json');
  const decoder = util.TextDecoder.create('utf-8');
  return decoder.decodeToString(bytes);
}

function loadFixtureCases(resMgr: resourceManager.ResourceManager): FixtureCase[] {
  const root = JSON.parse(readFixtureText(resMgr)) as FixtureFile;
  const cases: FixtureCase[] = [];
  for (const r of root.cases) {
    const name = r.name as string;
    const json = CASE_JSON.has(name) ? (CASE_JSON.get(name) as CaseJson)
      : caseJson('', '');
    cases.push({
      name: name,
      kind: r.kind === undefined ? 'mask' : r.kind as string,
      input: r.input === undefined ? '' : r.input as string,
      inputs: r.inputs === undefined ? [] : r.inputs as string[],
      chunks: r.chunks === undefined ? [] : r.chunks as string[],
      config: json.config,
      configRaw: json.configRaw,
      op: r.op === undefined ? '' : r.op as string,
      expected: r.expected as Object,
    });
  }
  return cases;
}

function runCase(c: FixtureCase): CaseResult {
  const engine = c.config === '' ? new MaskEngine() : new MaskEngine(c.config);
  try {
    switch (c.kind) {
      case 'mask': {
        const actual = engine.mask(c.input);
        return actual === (c.expected as string)
          ? ok(c.name) : fail(c.name, `expected <${c.expected as string}> got <${actual}>`);
      }
      case 'batch': {
        const out: string[] = engine.maskBatch(c.inputs);
        const expected: string[] = c.expected as string[];
        if (out.length !== expected.length) {
          return fail(c.name, `expected ${expected.length} outputs, got ${out.length}`);
        }
        for (let i = 0; i < out.length; i++) {
          if (out[i] !== expected[i]) {
            return fail(c.name, `item ${i}: expected <${expected[i]}> got <${out[i]}>`);
          }
        }
        return ok(c.name);
      }
      case 'stream': {
        const s = engine.stream();
        let acc = '';
        for (const chunk of c.chunks) {
          acc += s.push(chunk);
        }
        acc += s.finish();
        s.destroy();
        return acc === (c.expected as string)
          ? ok(c.name) : fail(c.name, `expected <${c.expected as string}> got <${acc}>`);
      }
      case 'stats': {
        for (const text of c.inputs) {
          engine.mask(text);
        }
        const st = engine.stats();
        const exp = c.expected as StatsExpected;
        if (st.total.toString() !== exp.total.toString()) {
          return fail(c.name, `expected total ${exp.total}, got ${st.total}`);
        }
        const actualCounts: Map<string, string> = new Map();
        for (const rule of st.rules) {
          actualCounts.set(rule.name, rule.count.toString());
        }
        for (const name of RULE_ORDER) {
          const want = exp.rules[name];
          const got = actualCounts.has(name) ? (actualCounts.get(name) as string) : '0';
          if (got !== want.toString()) {
            return fail(c.name, `rule ${name}: expected ${want}, got ${got}`);
          }
        }
        return ok(c.name);
      }
      case 'json': {
        const actual = engine.maskJson(c.input);
        return actual === (c.expected as string)
          ? ok(c.name) : fail(c.name, `expected <${c.expected as string}> got <${actual}>`);
      }
      case 'error': {
        // The ArkTS SDK throws Error and exposes no numeric err code; verify
        // the op throws and record the capability gap explicitly.
        try {
          if (c.op === 'create') {
            new MaskEngine(c.configRaw === '' ? c.config : c.configRaw).destroy();
          } else {
            engine.maskJson(c.input);
          }
        } catch (e) {
          return skippedCase(c.name,
            'error code not exposed by the ArkTS SDK; op-throws verified');
        }
        return fail(c.name, 'the op was expected to fail');
      }
      default:
        return fail(c.name, `unknown case kind: ${c.kind}`);
    }
  } catch (e) {
    const err = e as Error;
    return fail(c.name, `${err.name}: ${err.message}`);
  } finally {
    engine.destroy();
  }
}

export default function fixtureConformanceTest(): void {
  describe('KylinMaskFixtureConformance', () => {
    const ctx = abilityDelegatorRegistry.getAbilityDelegator().getAppContext();
    const cases = loadFixtureCases(ctx.resourceManager);
    for (const c of cases) {
      it(`fixture ${c.name}`, 0, (): void => {
        const r = runCase(c);
        // The case name rides in the assertion message as well as the test
        // name, so a failing line in the `aa test` log is unambiguous. A
        // skipped case passes with its capability-gap reason in the log.
        const actual = r.ok ? `${c.name} ok` : `${c.name} FAIL ${r.detail}`;
        expect(actual).assertEqual(`${c.name} ok`);
        if (r.skipped) {
          console.info(`[KylinMaskFixtureConformance] ${c.name} SKIP: ${r.detail}`);
        }
      });
    }
  });
}
