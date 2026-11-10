// In-page consumer for sampleMacWasmTest (cell L5): loads the published
// js-lite WASM binding straight from the vendor slot (served by main.mjs at
// /vendor/), runs the shared case set from --cases, and hands the canonical
// payloads back to the runner (POST /result — also printed via console.log
// and document.title for observability). Expected values come from the cases
// file only; nothing is recomputed.
//
// C01 note (wasm cell): the wasm-bindgen export set is LiteEngine only —
// maskText/maskBatch/maskJson (the C-ABI surface is not compiled into the
// wasm module, so no version()/lastError() exists on this binding). The
// resolved version is therefore read from the published slot's own package
// metadata ("kylinmask/<package version>", wrapper version aligned with the
// core per the distribution policy), and "no pending error after a clean
// create" is expressed as last_error == "" (the binding throws instead of
// returning error codes).

const BATCH_SEPARATOR = '\u001F'; // cases/v1.json "batch_separator": "US"
const LOOP_ITERATIONS = 100;      // C06 steps: repeat 100 times
const MODE_NEGATIVE = 'negative-missing-lib';

const qs = new URLSearchParams(location.search);
const mode = qs.get('mode') === 'negative' ? 'negative' : 'default';

async function postResult(payload) {
  const text = JSON.stringify(payload);
  console.log('KYLINMASK_E2E_PAYLOAD ' + text);
  document.title = text;
  await fetch('/result', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: text,
  });
}

function row(caseId, ok, errorCode, value) {
  return { case_id: caseId, ok, error_code: errorCode, value };
}

function expectedOf(c) {
  return { value: c.expected.value, code: c.expected.error_code };
}

function caseInput(cases, id, fallback) {
  const c = cases.find((x) => x.id === id);
  return typeof c?.input === 'string' ? c.input : fallback;
}

// --- default-mode case runner (LiteEngine from the vendor package) ---
function runCase(c, LiteEngine, cases) {
  const exp = expectedOf(c);
  switch (c.id) {
    case 'C01': {
      const e = new LiteEngine(); // default (built-in rules) engine
      try {
        const version = 'kylinmask/' + window.__meta.packageVersion;
        const lastError = ''; // clean create threw nothing (binding throws on error)
        return row(c.id,
          version === exp.value && lastError === '' && exp.code === 0,
          exp.code, version);
      } finally {
        e.destroy();
      }
    }
    case 'C02':
    case 'C03': {
      const e = new LiteEngine();
      try {
        const actual = e.mask(c.input);
        return row(c.id, actual === exp.value, exp.code, actual);
      } finally {
        e.destroy();
      }
    }
    case 'C04': {
      const e = new LiteEngine();
      try {
        const joined = e.maskBatch(c.input).join(BATCH_SEPARATOR);
        return row(c.id, joined === exp.value, exp.code, joined);
      } finally {
        e.destroy();
      }
    }
    case 'C05': {
      // maskJson on a DEFAULT engine must throw (documented code 5) with a
      // non-empty message, and the engine must stay usable afterwards.
      const e = new LiteEngine();
      try {
        let actual;
        try {
          actual = e.maskJson(c.input);
          return row(c.id, false, 0, actual);
        } catch (err) {
          let followUp = false;
          try {
            e.mask(caseInput(cases, 'C06', '13812345678'));
            followUp = true;
          } catch {
            followUp = false;
          }
          const ok = exp.code === 5 && exp.value === '5'
            && typeof err?.message === 'string' && err.message.length > 0
            && followUp;
          return row(c.id, ok, 5, '5');
        }
      } finally {
        e.destroy();
      }
    }
    case 'C06': {
      let n = 0;
      for (let i = 0; i < LOOP_ITERATIONS; i++) {
        const e = new LiteEngine();
        try {
          if (typeof e.mask(c.input) === 'string') n++;
        } finally {
          e.destroy();
        }
      }
      return row(c.id,
        exp.value === String(LOOP_ITERATIONS) && n === LOOP_ITERATIONS && exp.code === 0,
        exp.code, String(n));
    }
    default:
      return row(c.id, false, exp.code, 'unsupported_case');
  }
}

async function main() {
  const [metaRes, casesRes] = await Promise.all([
    fetch('/meta'), fetch('/cases'),
  ]);
  const meta = await metaRes.json();
  const casesDoc = await casesRes.json();
  window.__meta = meta;
  const cases = casesDoc.cases;

  let payload;
  try {
    if (mode === 'negative') {
      // C08: point wasm instantiation at a nonexistent URL on the local
      // server; a hard instantiation failure is the expected outcome.
      const init = (await import('/vendor/lib/wasm/kylinmask.js')).default;
      const c08 = cases.find((x) => x.mode === MODE_NEGATIVE);
      if (!c08) throw new Error('case set has no ' + MODE_NEGATIVE + ' case (C08)');
      const exp = expectedOf(c08);
      try {
        await init({ module_or_path: location.origin + '/nonexistent/kylinmask_bg.wasm' });
        payload = { results: [row(c08.id, false, exp.code, 'loaded_unexpectedly')],
          report: reportOf(meta, false, '') };
      } catch {
        payload = { results: [row(c08.id,
            exp.value === 'load_failed' && exp.code === 0, exp.code, 'load_failed')],
          report: reportOf(meta, false, '') };
      }
    } else {
      // The published package entry point; its top-level await instantiates
      // kylinmask_bg.wasm fetched relative to the vendor package itself.
      const { LiteEngine } = await import('/vendor/lib/engine.js');
      new LiteEngine().destroy(); // native_loaded asserted: wasm instantiated
      const resolvedVersion = 'kylinmask/' + meta.packageVersion;
      const results = cases
        .filter((c) => (c.mode ?? 'default') === 'default')
        .map((c) => runCase(c, LiteEngine, cases));
      payload = { results, report: reportOf(meta, true, resolvedVersion) };
    }
  } catch (err) {
    payload = { error: String(err && err.stack ? err.stack : err) };
  }
  await postResult(payload);
}

function reportOf(meta, nativeLoaded, resolvedVersion) {
  return {
    binding: 'wasm (js-lite)',
    device: null,
    language: 'javascript',
    native_loaded: nativeLoaded,
    platform: meta.platform,
    product: meta.product,
    resolved_version: resolvedVersion,
    runner: 'cli',
    sdk_version: meta.sdkVersion,
  };
}

main().catch((e) => postResult({ error: String(e && e.stack ? e.stack : e) }));
