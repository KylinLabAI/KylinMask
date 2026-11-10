// E2ECases.ets — the consumer E2E case engine (cells C01–C06 of
// test/e2e/cases/v1.json). Shared by the ArkUI page and the hypium suite.
//
// No masking logic lives here: every expected value is the fixed golden
// literal from cases/v1.json (single source of truth); this file only
// dispatches to the published ArkTS SDK and compares.
//
// Binding notes (unpublished arkts slot): `@kylinlab/kylinmask` is resolved
// from the KylinArtifacts slot at ../../../vendor/kylinmask/arkts (a HAR that
// carries libs/arm64-v8a/libkylinmask_napi.so — the NAPI bridge with the
// ohos-arm64 core linked in statically, per the ../../vendor/kylinmask/lib/
// ohos-arm64/ slice convention). The API surface mirrors
// wrappers/arkts/src/main/ets/KylinMask.ets: MaskEngine.version()/create/
// mask/maskJson/maskBatch/destroy. Errors surface as thrown Error objects
// carrying kylinmask_last_error() — there is no numeric code at this level,
// so the documented ABI code is asserted case-side (5 = UNSUPPORTED).
import { MaskEngine } from '@kylinlab/kylinmask';

/** One case outcome; `detail` is diagnostic only — never enters the payload. */
export class CaseOutcome {
  caseId: string;
  ok: boolean;
  errorCode: number;
  value: string;
  detail: string;

  constructor(caseId: string, ok: boolean, errorCode: number, value: string,
    detail: string) {
    this.caseId = caseId;
    this.ok = ok;
    this.errorCode = errorCode;
    this.value = value;
    this.detail = detail;
  }
}

export const CASE_IDS: string[] = ['C01', 'C02', 'C03', 'C04', 'C05', 'C06'];

const US = '\u001f';                       // batch separator fixed by cases/v1.json
const X308 = 'x'.repeat(308);              // C04 boundary-length literal (cases/v1.json)
const C06_ITERATIONS = 100;
const SDK_PIN = 'v0.1.0-rc4';
const VERSION_GOLDEN = 'kylinmask/0.1.0';

// Canonical payload shapes (compare.py canonicalization: UTF-8 JSON, keys
// sorted, compact separators — declare the fields in sorted order so
// JSON.stringify emits the canonical bytes).
interface CaseResultJson {
  case_id: string;
  error_code: number;
  ok: boolean;
  value: string;
}
interface ResultsPayload {
  results: CaseResultJson[];
}
interface EnvReport {
  binding: string;
  device: string | null;
  language: string;
  native_loaded: boolean;
  platform: string;
  product: string;
  resolved_version: string;
  runner: string;
  sdk_version: string;
}

export class E2ECases {
  runAll(): CaseOutcome[] {
    const out: CaseOutcome[] = [];
    for (const id of CASE_IDS) {
      out.push(this.run(id));
    }
    return out;
  }

  run(id: string): CaseOutcome {
    try {
      switch (id) {
        case 'C01':
          return this.c01();
        case 'C02':
          return this.c02();
        case 'C03':
          return this.c03();
        case 'C04':
          return this.c04();
        case 'C05':
          return this.c05();
        case 'C06':
          return this.c06();
        default:
          return failed(id, 0, '', `unknown case id ${id}`);
      }
    } catch (e) {
      const err = e as Error;
      return failed(id, 0, '', `${err.name}: ${err.message}`);
    }
  }

  /** Canonical result payload: {"results":[{"case_id","error_code","ok","value"}...]}. */
  static resultsPayload(outcomes: CaseOutcome[]): ResultsPayload {
    const results: CaseResultJson[] = [];
    for (const r of outcomes) {
      const j: CaseResultJson = {
        case_id: r.caseId,
        error_code: r.errorCode,
        ok: r.ok,
        value: r.value
      };
      results.push(j);
    }
    const payload: ResultsPayload = { results: results };
    return payload;
  }

  static resultsJson(outcomes: CaseOutcome[]): string {
    return JSON.stringify(E2ECases.resultsPayload(outcomes));
  }

  /**
   * Environment report (never byte-compared). Mobile cells have no library
   * path override, so instead of a --negative-missing-lib run they ASSERT
   * native_loaded from a real API call succeeding (the C02 outcome here).
   */
  static reportJson(outcomes: CaseOutcome[], device: string | null): string {
    let nativeLoaded = false;
    for (const r of outcomes) {
      if (r.caseId === 'C02') {
        nativeLoaded = r.ok;
        break;
      }
    }
    const report: EnvReport = {
      binding: 'napi',
      device: device,
      language: 'arkts',
      native_loaded: nativeLoaded,
      platform: 'ohos-arm64',
      product: 'kylinmask',
      resolved_version: MaskEngine.version(),
      runner: 'instrumented',
      sdk_version: SDK_PIN
    };
    return JSON.stringify(report);
  }

  // ── C01: create -> version() -> last error empty ─────────────────────────
  // The binding maps "last error" to "no throw": a clean create/destroy means
  // kylinmask_last_error() was never recorded.
  private c01(): CaseOutcome {
    const version = MaskEngine.version();
    const engine = new MaskEngine();
    engine.destroy();
    if (version !== VERSION_GOLDEN) {
      return failed('C01', 0, version,
        `expected version <${VERSION_GOLDEN}> got <${version}>`);
    }
    return new CaseOutcome('C01', true, 0, version, 'ok');
  }

  private c02(): CaseOutcome {
    const engine = new MaskEngine();
    let masked = '';
    try {
      masked = engine.mask('联系 13812345678 或 13900001111');
    } finally {
      engine.destroy();
    }
    return eq('C02', 0, '联系 138****5678 或 139****1111', masked);
  }

  private c03(): CaseOutcome {
    const engine = new MaskEngine();
    let masked = '';
    try {
      masked = engine.mask('电话 13812345678・邮箱 a.b@c.com café ☕');
    } finally {
      engine.destroy();
    }
    return eq('C03', 0, '电话 138****5678・邮箱 a****@c.com café ☕', masked);
  }

  private c04(): CaseOutcome {
    const inputs: string[] = ['13812345678', '', 'a', X308, '联系 13900001111'];
    const expected = '138****5678' + US + US + 'a' + US + X308 + US
      + '联系 139****1111';
    const engine = new MaskEngine();
    let out: string[] = [];
    try {
      out = engine.maskBatch(inputs);
    } finally {
      engine.destroy();
    }
    return eq('C04', 0, expected, out.join(US));
  }

  // ── C05: mask_json on a DEFAULT (non-structured) engine must fail ─────────
  // Documented failure: error code 5 (KYLINMASK_ERR_UNSUPPORTED) + non-empty
  // message; no exception may cross the ABI; engine stays usable afterwards.
  private c05(): CaseOutcome {
    const engine = new MaskEngine();
    try {
      try {
        const maskedJson = engine.maskJson('{"a":1}');
        return failed('C05', 0, '',
          `maskJson unexpectedly succeeded on a default engine: <${maskedJson}>`);
      } catch (e) {
        const err = e as Error;
        if (err.message.length === 0) {
          return failed('C05', 5, '5', 'empty error message');
        }
        // Guard: the engine must remain usable after the failed call.
        const followUp = engine.mask('13812345678');
        if (followUp !== '138****5678') {
          return failed('C05', 5, '5',
            `engine unusable after the failed call: <${followUp}>`);
        }
        return new CaseOutcome('C05', true, 5, '5', `ok (${err.message})`);
      }
    } finally {
      engine.destroy();
    }
  }

  private c06(): CaseOutcome {
    let okCount = 0;
    for (let i = 0; i < C06_ITERATIONS; i++) {
      const engine = new MaskEngine();
      try {
        if (engine.mask('13812345678') === '138****5678') {
          okCount++;
        }
      } finally {
        engine.destroy();
      }
    }
    if (okCount !== C06_ITERATIONS) {
      return failed('C06', 0, okCount.toString(),
        `only ${okCount}/${C06_ITERATIONS} create->mask->destroy cycles succeeded`);
    }
    return new CaseOutcome('C06', true, 0, okCount.toString(), 'ok');
  }
}

function eq(id: string, errorCode: number, expected: string, actual: string): CaseOutcome {
  if (actual === expected) {
    return new CaseOutcome(id, true, errorCode, actual, 'ok');
  }
  return failed(id, errorCode, actual, `expected <${expected}> got <${actual}>`);
}

function failed(id: string, errorCode: number, value: string, why: string): CaseOutcome {
  return new CaseOutcome(id, false, errorCode, value, why);
}
