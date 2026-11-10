#!/usr/bin/env node
// sampleMacWasmTest — consumer E2E app (matrix cell L5, darwin headless
// browser, js-lite WASM binding).
//
// A strict EXTERNAL consumer of the published KylinMask bytes: the SDK comes
// only from the kyart-restored vendor wasm slot (<vendor>/kylinmask/wasm —
// the npm package of wrappers/js-lite, @kylinlab/kylinmask-lite). This runner
// serves the vendor package + page/ over a local http server, drives a
// headless Chromium at it, and the in-page consumer (page/app.mjs) loads the
// binding with the `browser` module graph — engine.js -> wasm-bindgen glue ->
// kylinmask_bg.wasm, all fetched over http — runs the shared case set and
// hands back the canonical payloads. It never touches the repo's core/,
// wrappers/ or build/ trees.
//
// CLI (see test/e2e/README.md): --cases <cases/v1.json> --out <result.json>
//   --report <env-report.json> [--negative-missing-lib]
// Exit: 0 all cases pass; 1 functional/conformance failure;
//       2 environment/setup failure (no browser, slot unrestored, page error).

import { createServer } from 'node:http';
import { spawnSync, spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync, mkdtempSync } from 'node:fs';
import { dirname, extname, join, normalize } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';

const APP_DIR = dirname(fileURLToPath(import.meta.url));
const PAGE_DIR = join(APP_DIR, 'page');
const EXIT = { OK: 0, FUNCTIONAL: 1, ENVIRONMENT: 2 };
const SDK_VERSION = 'v0.1.0-rc4'; // pinned in test/e2e/kylinartifacts.json
const PAGE_TIMEOUT_MS = 120_000;

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.wasm': 'application/wasm',
  '.map': 'application/json',
};

function fail(message, code = EXIT.ENVIRONMENT) {
  console.error(`error: ${message}`);
  process.exit(code);
}

function parseArgs(argv) {
  const out = { cases: null, out: null, report: null, negative: false };
  for (let i = 0; i < argv.length; i++) {
    switch (argv[i]) {
      case '--cases': out.cases = argv[++i]; break;
      case '--out': out.out = argv[++i]; break;
      case '--report': out.report = argv[++i]; break;
      case '--negative-missing-lib': out.negative = true; break;
      default: return null;
    }
  }
  return out.cases && out.out && out.report ? out : null;
}

// CHROME_PATH wins, then the macOS app bundles, then PATH.
function resolveChrome() {
  const candidates = [];
  if (process.env.CHROME_PATH) candidates.push(process.env.CHROME_PATH);
  candidates.push(
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
  );
  for (const c of candidates) {
    if (c && existsSync(c)) return c;
  }
  for (const c of ['chromium', 'google-chrome', 'google-chrome-stable']) {
    const w = spawnSync('which', [c], { encoding: 'utf8' });
    if (w.status === 0 && w.stdout.trim()) return w.stdout.trim();
  }
  return null;
}

function hostPlatform() {
  const arch = process.arch === 'x64' ? 'x64' : process.arch; // darwin-x64 / darwin-arm64
  return `${process.platform}-${arch}`;
}

// serveFile: path-traversal safe static file response.
function serveFile(res, baseDir, urlPath) {
  const rel = normalize(decodeURIComponent(urlPath)).replace(/^([/\\])+/, '');
  const file = join(baseDir, rel);
  if (!file.startsWith(baseDir) || !existsSync(file) ) {
    res.writeHead(404);
    res.end('not found');
    return;
  }
  const mime = MIME[extname(file)] ?? 'application/octet-stream';
  res.writeHead(200, { 'content-type': mime });
  res.end(readFileSync(file));
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let data = '';
    req.on('data', (c) => { data += c; });
    req.on('end', () => resolve(data));
    req.on('error', reject);
  });
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args) {
    fail('usage: node main.mjs --cases <cases/v1.json> --out <result.json> '
      + '--report <env-report.json> [--negative-missing-lib]');
  }

  let casesDoc;
  try {
    casesDoc = JSON.parse(readFileSync(args.cases, 'utf8'));
  } catch (e) {
    fail(`cannot read cases file ${args.cases}: ${e.message}`);
  }
  if (!Array.isArray(casesDoc.cases)) fail(`no "cases" array in ${args.cases}`);

  // The vendor wasm slot must be restored (run.py gates the cell on it too).
  const vendorDir = process.env.VENDOR_DIR
    || join(APP_DIR, '..', '..', 'vendor', 'kylinmask');
  const wasmSlot = join(vendorDir, 'wasm');
  if (!existsSync(join(wasmSlot, 'lib', 'engine.js'))
      || !existsSync(join(wasmSlot, 'lib', 'wasm', 'kylinmask.js'))) {
    fail('published wasm-any slot not restored at <vendor>/kylinmask/wasm '
      + '(npm pack of wrappers/js-lite: package.json + lib/engine.js '
      + '+ lib/wasm/kylinmask.js + lib/wasm/kylinmask_bg.wasm)');
  }
  const packageVersion = JSON.parse(
    readFileSync(join(wasmSlot, 'package.json'), 'utf8'),
  ).version;

  const chrome = resolveChrome();
  if (!chrome) {
    fail('no headless Chromium found (set CHROME_PATH, or install '
      + 'Google Chrome / Chromium)');
  }

  const mode = args.negative ? 'negative' : 'default';
  let chromeProc = null;
  let server = null;
  let timeout = null;
  let done = false;

  const payloadPromise = new Promise((resolvePayload) => {
    server = createServer(async (req, res) => {
      const url = new URL(req.url, 'http://127.0.0.1');
      try {
        if (req.method === 'POST' && url.pathname === '/result') {
          const body = await readBody(req);
          res.writeHead(204).end();
          resolvePayload(JSON.parse(body));
          return;
        }
        if (req.method === 'GET' && url.pathname === '/cases') {
          res.writeHead(200, { 'content-type': MIME['.json'] });
          res.end(JSON.stringify(casesDoc));
          return;
        }
        if (req.method === 'GET' && url.pathname === '/meta') {
          res.writeHead(200, { 'content-type': MIME['.json'] });
          res.end(JSON.stringify({
            product: 'kylinmask',
            sdkVersion: SDK_VERSION,
            packageVersion,
            platform: hostPlatform(),
          }));
          return;
        }
        if (req.method === 'GET' && url.pathname.startsWith('/page/')) {
          serveFile(res, PAGE_DIR, url.pathname.slice('/page/'.length));
          return;
        }
        if (req.method === 'GET' && url.pathname.startsWith('/vendor/')) {
          serveFile(res, wasmSlot, url.pathname.slice('/vendor/'.length));
          return;
        }
        res.writeHead(404).end('not found');
      } catch (e) {
        res.writeHead(500).end(String(e));
      }
    });

    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port;
      const url = `http://127.0.0.1:${port}/page/index.html?mode=${mode}`;
      // Chromium profile goes to the system temp folder, never the repo tree.
      const profile = mkdtempSync(join(tmpdir(), 'kylinmask-e2e-wasm-'));
      chromeProc = spawn(chrome, [
        '--headless',
        '--disable-gpu',
        '--no-first-run',
        '--disable-extensions',
        `--user-data-dir=${profile}`,
        url,
      ], { stdio: ['ignore', 'ignore', 'pipe'] });
      let stderr = '';
      chromeProc.stderr.on('data', (c) => { stderr += c; });
      chromeProc.on('exit', (code) => {
        if (!done) {
          resolvePayload({ error: `headless browser exited early (code ${code})\n${stderr.slice(-2000)}` });
        }
      });
      timeout = setTimeout(() => {
        if (!done) {
          resolvePayload({ error: 'in-page run did not finish within '
            + `${PAGE_TIMEOUT_MS / 1000}s (wasm slot present? binding loads?)` });
        }
      }, PAGE_TIMEOUT_MS);
    });
  });

  let payload;
  try {
    payload = await payloadPromise;
  } finally {
    done = true;
    clearTimeout(timeout);
    if (chromeProc) chromeProc.kill();
    server?.close();
  }

  if (payload.error) fail(payload.error);

  const { results, report } = payload;
  if (!Array.isArray(results) || !report) {
    fail('in-page run returned no canonical payload');
  }

  // Canonical payload: keys sorted per row, UTF-8, compact — compare.py
  // re-canonicalizes, but emit the canonical order directly anyway.
  const row = (r) => JSON.stringify({
    case_id: r.case_id, error_code: r.error_code, ok: r.ok, value: r.value,
  });
  writeFile(args.out, `{"results":[${results.map(row).join(',')}]}`);
  writeFile(args.report, JSON.stringify(report));

  if (mode === 'default' && report.native_loaded !== true) {
    fail('wasm module did not load in default mode (native_loaded:false)', EXIT.ENVIRONMENT);
  }
  const failed = results.some((r) => r.ok !== true);
  process.exit(failed ? EXIT.FUNCTIONAL : EXIT.OK);
}

function writeFile(path, content) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, content, 'utf8');
}

main().catch((e) => fail(e && e.stack ? e.stack : String(e)));
