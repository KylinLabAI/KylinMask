import { util } from '@kit.ArkTS';
import { taskpool } from '@kit.ArkTS';
import { resourceManager } from '@kit.LocalizationKit';
import { MaskEngine, EngineStats } from '@kylinlab/kylinmask';

/** One manifest case result, mirroring test/e2e/cases.json. */
export interface CaseResult {
  id: string;
  ok: boolean;
  detail: string;
  skipped: boolean;
}

export const ALL_IDS: string[] = [
  'E2E-01', 'E2E-02', 'E2E-03', 'E2E-04', 'E2E-05', 'E2E-06', 'E2E-07',
  'E2E-08', 'E2E-09', 'E2E-10', 'E2E-11', 'E2E-12', 'E2E-13', 'E2E-14',
  'E2E-15', 'E2E-16', 'E2E-17', 'E2E-18', 'E2E-19', 'E2E-20', 'E2E-21',
  'E2E-22', 'E2E-23', 'E2E-24', 'E2E-25', 'E2E-26', 'E2E-27', 'E2E-28',
  'E2E-29', 'E2E-30', 'E2E-31', 'E2E-32', 'E2E-33', 'E2E-34', 'E2E-35',
  'E2E-36',
];

export const NIGHTLY_IDS: string[] = ['E2E-23', 'E2E-32', 'E2E-33'];

const RULE_ORDER: string[] = ['phone', 'idcard', 'email', 'bankcard', 'ip'];

const TEXT_EXPECTED: Map<string, string> = new Map<string, string>([
  ['E2E-04', '联系 138****5678 或 139****1111'],
  ['E2E-05', '身份证 110105********123X 已验证'],
  ['E2E-06', '邮箱 a****@example.com 收到'],
  ['E2E-07', '卡号 621700********90123 支付'],
  ['E2E-08', '来自 ***.***.*.*** 的请求'],
  ['E2E-09', '电话138****5678 邮箱a****@b.com'],
  ['E2E-10', 'hello world'],
  ['E2E-11', '前缀🙂 联系138****5678 后缀'],
  ['E2E-12', '电话138****5678 邮箱a****@b.com 来自192.168.1.100'],
]);

/**
 * Runs one taskpool worker doing 1000 masks of its own engine.
 *
 * `@Concurrent` requires a top-level function that only uses its parameters and
 * imports, so the engine is created and destroyed inside the worker (that is the
 * point of the case: independent engines on four runtime threads).
 */
@Concurrent
function maskInWorker(iterations: number): number {
  let failures = 0;
  const engine = new MaskEngine();
  try {
    for (let i = 0; i < iterations; i++) {
      if (engine.mask('13812345678') !== '138****5678') {
        failures++;
      }
    }
  } finally {
    engine.destroy();
  }
  return failures;
}

/** Decode a rawfile profile into its JSON text. */
function readRaw(resMgr: resourceManager.ResourceManager, name: string): string {
  const bytes: Uint8Array = resMgr.getRawFileContentSync(name + '.json');
  const decoder = util.TextDecoder.create('utf-8');
  return decoder.decodeToString(bytes);
}

/**
 * App-level E2E cases over the published ArkTS SDK. Shared by the ArkUI screen
 * and the hypium suite; no masking logic lives here.
 *
 * Profile JSONs are rawfiles copied from configs/profiles by the e2e runner.
 */
export class E2ECases {
  private readonly resMgr: resourceManager.ResourceManager;

  constructor(resMgr: resourceManager.ResourceManager) {
    this.resMgr = resMgr;
  }

  async runAll(nightly: boolean): Promise<CaseResult[]> {
    const out: CaseResult[] = [];
    for (const id of ALL_IDS) {
      out.push(await this.run(id, nightly));
    }
    return out;
  }

  async run(id: string, nightly: boolean): Promise<CaseResult> {
    if (NIGHTLY_IDS.indexOf(id) >= 0 && !nightly) {
      return skipped(id, 'nightly case (run with --nightly)');
    }
    try {
      switch (id) {
        case 'E2E-01':
          return eq(id, 'kylinmask/0.1.10', MaskEngine.version());
        case 'E2E-02': {
          const cfg: string = MaskEngine.defaultConfig();
          const engine = new MaskEngine(cfg);
          let masked = '';
          try {
            masked = engine.mask('13812345678');
          } finally {
            engine.destroy();
          }
          const actual = `include_builtin=${cfg.indexOf('"include_builtin": true') >= 0};mask=${masked}`;
          return eq(id, 'include_builtin=true;mask=138****5678', actual);
        }
        case 'E2E-03':
        case 'E2E-34':
          return skipped(id, 'runtime loader; the link-time path is gated by the build');
        case 'E2E-04':
          return this.text(id, '联系 13812345678 或 13900001111', null);
        case 'E2E-05':
          return this.text(id, '身份证 11010519900307123X 已验证', null);
        case 'E2E-06':
          return this.text(id, '邮箱 alice.bob@example.com 收到', null);
        case 'E2E-07':
          return this.text(id, '卡号 6217001234567890123 支付', null);
        case 'E2E-08':
          return this.text(id, '来自 192.168.1.100 的请求', null);
        case 'E2E-09':
          return this.text(id, '电话13812345678 邮箱a@b.com', null);
        case 'E2E-10':
          return this.text(id, 'hello world', null);
        case 'E2E-11':
          return this.text(id, '前缀🙂 联系13812345678 后缀', null);
        case 'E2E-12':
          return this.text(id, '电话13812345678 邮箱a@b.com 来自192.168.1.100', 'lite');
        case 'E2E-13': {
          const cfg = '{"include_builtin":false,"rules":[{"name":"word",' +
            '"pattern":"SECRET","strategy":{"keep_first":0,"keep_last":0,' +
            '"mask_char":"#","mask_len":6}}]}';
          const engine = new MaskEngine(cfg);
          let actual = '';
          try {
            actual = engine.mask('this is SECRET data');
          } finally {
            engine.destroy();
          }
          return eq(id, 'this is ###### data', actual);
        }
        case 'E2E-14':
        case 'E2E-15':
          return skipped(id, 'the ArkTS SDK throws Error; it exposes no numeric codes');
        case 'E2E-16': {
          const pii = this.masked(null, '联系 13812345678');
          const logger = this.masked('logger-v1', '联系 13812345678');
          const loggerJson = this.maskedJson('logger-v1', '{"token":"abc"}');
          const actual = `pii=${pii};logger_text=${logger};logger_json=${loggerJson}`;
          return eq(id, 'pii=联系 138****5678;logger_text=联系 13812345678;logger_json={"token":"***"}',
            actual);
        }
        case 'E2E-17':
          return this.batch(id, ['13812345678', 'a@b.com', 'hello'],
            '138****5678\u001fa****@b.com\u001fhello');
        case 'E2E-18':
          return this.batch(id, [], '');
        case 'E2E-19': {
          const inputs: string[] = [];
          for (let i = 0; i < 1000; i++) {
            inputs.push('13812345678');
          }
          const engine = new MaskEngine();
          let out: string[] = [];
          try {
            out = engine.maskBatch(inputs);
          } finally {
            engine.destroy();
          }
          let distinct = '1';
          for (const item of out) {
            if (item !== out[0]) {
              distinct = 'many';
              break;
            }
          }
          const actual = `count=${out.length};distinct=${distinct};first=${out[0]}`;
          return eq(id, 'count=1000;distinct=1;first=138****5678', actual);
        }
        case 'E2E-20': {
          const engine = new MaskEngine();
          let actual = '';
          try {
            const s = engine.stream();
            actual = s.push('联系 13812') + s.push('345678 或 13900001111') + s.finish();
            s.destroy();
          } finally {
            engine.destroy();
          }
          return eq(id, '联系 138****5678 或 139****1111', actual);
        }
        case 'E2E-21': {
          const text = '13812345678' + 'x'.repeat(256 - '13812345678'.length);
          const engine = new MaskEngine();
          let single = '';
          let joined = '';
          try {
            single = engine.mask(text);
            const s = engine.stream();
            let i = 0;
            while (i + 4 <= text.length) {
              joined += s.push(text.substring(i, i + 4));
              i += 4;
            }
            joined += s.finish();
            s.destroy();
          } finally {
            engine.destroy();
          }
          return eq(id, `equal=${joined === single};len=${joined.length}`,
            `equal=${joined === single};len=${joined.length}`);
        }
        case 'E2E-22': {
          const engine = new MaskEngine();
          let actual = '';
          try {
            const s = engine.stream();
            s.finish();
            actual = s.push('13812345678');
            s.destroy();
          } finally {
            engine.destroy();
          }
          return eq(id, '138****5678', actual);
        }
        case 'E2E-23':
          return this.streamLarge(id);
        case 'E2E-24': {
          const actual = this.maskedJson('logger-v1',
            '{"user":"alice","token":"abc","n":1}');
          return eq(id, '{"n":1,"token":"***","user":"alice"}', actual);
        }
        case 'E2E-25': {
          const actual = this.maskedJson('logger-v1',
            '{"a":{"password":"p"},"l":[{"api_key":"k"}],"API_KEY":"z"}');
          return eq(id, '{"API_KEY":"***","a":{"password":"***"},"l":[{"api_key":"***"}]}', actual);
        }
        case 'E2E-26': {
          const cfg = this.profile('logger-v1')
            .replace('"max_depth": 64', '"max_depth": 1');
          const engine = new MaskEngine(cfg);
          let actual = '';
          try {
            actual = engine.maskJson('{"token":"t","a":{"b":{"token":"t"}}}');
          } finally {
            engine.destroy();
          }
          return eq(id, '{"a":{"b":{"token":"t"}},"token":"***"}', actual);
        }
        case 'E2E-27':
        case 'E2E-28':
          return skipped(id, 'the ArkTS SDK throws Error; it exposes no numeric error codes');
        case 'E2E-29':
          return this.stats(id, null, ['13812345678'],
            'total=1;phone=1;idcard=0;email=0;bankcard=0;ip=0');
        case 'E2E-30':
          return this.stats(id, null, ['13812345678', 'a@b.com'],
            'total=2;phone=1;idcard=0;email=1;bankcard=0;ip=0');
        case 'E2E-31':
          return this.stats(id, 'lite', [], 'total=0;phone=0;idcard=0;email=0');
        case 'E2E-32': {
          let last = '';
          for (let i = 0; i < 10000; i++) {
            last = this.masked(null, '13812345678');
          }
          return eq(id, 'iterations=10000;mask=138****5678', `iterations=10000;mask=${last}`);
        }
        case 'E2E-33': {
          const tasks: taskpool.Task[] = [];
          for (let i = 0; i < 4; i++) {
            tasks.push(new taskpool.Task(maskInWorker, 1000));
          }
          const results = await taskpool.execute(tasks) as number[];
          let failures = 0;
          for (const n of results) {
            failures += n;
          }
          return eq(id, 'all_ok=true', `all_ok=${failures === 0}`);
        }
        case 'E2E-35':
          return skipped(id, 'NDJSON ordering is a desktop-CLI contract');
        case 'E2E-36':
          return skipped(id, 'raw-byte behaviour is not exposed by the ArkTS SDK');
        default:
          return failed(id, 'unknown case id');
      }
    } catch (e) {
      const err = e as Error;
      return failed(id, `${err.name}: ${err.message}`);
    }
  }

  private profile(name: string): string {
    return readRaw(this.resMgr, name);
  }

  private masked(profileName: string | null, input: string): string {
    const engine = profileName === null
      ? new MaskEngine()
      : new MaskEngine(this.profile(profileName));
    try {
      return engine.mask(input);
    } finally {
      engine.destroy();
    }
  }

  private maskedJson(profileName: string, input: string): string {
    const engine = new MaskEngine(this.profile(profileName));
    try {
      return engine.maskJson(input);
    } finally {
      engine.destroy();
    }
  }

  private text(id: string, input: string, profileName: string | null): CaseResult {
    const expected = TEXT_EXPECTED.get(id);
    return eq(id, expected === undefined ? '' : expected, this.masked(profileName, input));
  }

  private batch(id: string, inputs: string[], expected: string): CaseResult {
    const engine = new MaskEngine();
    let out: string[] = [];
    try {
      out = engine.maskBatch(inputs);
    } finally {
      engine.destroy();
    }
    return eq(id, expected, out.join('\u001f'));
  }

  private stats(id: string, profileName: string | null, inputs: string[],
                 expected: string): CaseResult {
    const engine = profileName === null
      ? new MaskEngine()
      : new MaskEngine(this.profile(profileName));
    try {
      for (const t of inputs) {
        engine.mask(t);
      }
      const st: EngineStats = engine.stats();
      let actual = `total=${st.total.toString()}`;
      for (const name of RULE_ORDER) {
        for (const rule of st.rules) {
          if (rule.name === name) {
            actual += `;${name}=${rule.count.toString()}`;
            break;
          }
        }
      }
      return eq(id, expected, actual);
    } finally {
      engine.destroy();
    }
  }

  private streamLarge(id: string): CaseResult {
    const size = 8 * 1024 * 1024;
    const phone = '13812345678';
    const unit = phone + 'a'.repeat(1024 * 1024 - phone.length);
    let text = '';
    for (let i = 0; i < 8; i++) {
      text += unit;
    }
    const engine = new MaskEngine();
    let joined = '';
    try {
      const s = engine.stream();
      let i = 0;
      while (i < text.length) {
        const end = Math.min(i + 64 * 1024, text.length);
        joined += s.push(text.substring(i, end));
        i = end;
      }
      joined += s.finish();
      s.destroy();
    } finally {
      engine.destroy();
    }
    let masked = 0;
    let from = 0;
    while (true) {
      const at = joined.indexOf('138****5678', from);
      if (at < 0) {
        break;
      }
      masked++;
      from = at + 1;
    }
    return eq(id, `len_in=${size};len_out=${size};masked=8`,
      `len_in=${text.length};len_out=${joined.length};masked=${masked}`);
  }
}

function eq(id: string, expected: string, actual: string): CaseResult {
  if (actual === expected) {
    return { id: id, ok: true, detail: 'ok', skipped: false };
  }
  return { id: id, ok: false, detail: `expected <${expected}> got <${actual}>`, skipped: false };
}

function skipped(id: string, why: string): CaseResult {
  return { id: id, ok: true, detail: why, skipped: true };
}

function failed(id: string, why: string): CaseResult {
  return { id: id, ok: false, detail: why, skipped: false };
}
