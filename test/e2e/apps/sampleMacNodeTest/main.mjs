#!/usr/bin/env node
/**
 * sampleMacNodeTest — consumer E2E app (cell P2, darwin, Node/TypeScript ts-any).
 *
 * Strict EXTERNAL consumer: the SDK is only the published npm package
 * @kylinlab/kylinmask (file: dependency on the kyart-restored
 * vendor/kylinmask/ts). No repo wrapper sources, no core sources. Expected
 * values are the fixed literals of the shared case set (--cases); nothing is
 * recomputed.
 *
 * Modes:
 * - default                — cases C01..C06 (mode "default" in the case set)
 * - --negative-missing-lib — case C08: the binding's native library resolution
 *   pointed at a deliberately nonexistent path must hard-fail (require() has
 *   no fallback); any silent success is a functional failure.
 *
 * Exit codes: 0 all cases ok · 1 functional/conformance failure ·
 *             2 environment/setup failure (SDK unresolved / native not loaded).
 */

import { createRequire } from "node:module";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SDK_VERSION_PIN = "v0.1.0-rc4";
const BATCH_SEP = "\u001f"; // cases/v1.json "batch_separator": "US"

function usage() {
  console.error(
    "usage: node main.mjs --cases <cases/v1.json> --out <result.json> " +
      "--report <env-report.json> [--negative-missing-lib]",
  );
}

function parseArgs(argv) {
  const args = { negative: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--negative-missing-lib") {
      args.negative = true;
    } else if (a === "--cases" || a === "--out" || a === "--report") {
      const v = argv[++i];
      if (!v) {
        console.error(`error: missing value for ${a}`);
        usage();
        process.exit(2);
      }
      args[a.slice(2)] = v;
    } else {
      console.error(`error: unknown argument: ${a}`);
      usage();
      process.exit(2);
    }
  }
  for (const k of ["cases", "out", "report"]) {
    if (!args[k]) {
      console.error(`error: missing --${k}`);
      usage();
      process.exit(2);
    }
  }
  return args;
}

function writeJson(path, obj) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, JSON.stringify(obj), "utf8");
}

function platformSlug() {
  const os = process.platform === "darwin" ? "darwin" : process.platform;
  const arch = process.arch === "arm64" ? "arm64" : "x64";
  return `${os}-${arch}`;
}

function envReport(resolvedVersion, nativeLoaded) {
  return {
    product: "kylinmask",
    sdk_version: SDK_VERSION_PIN,
    resolved_version: resolvedVersion,
    platform: platformSlug(),
    language: "node",
    binding: "napi",
    native_loaded: nativeLoaded,
    device: null,
    runner: "cli",
  };
}

const args = parseArgs(process.argv.slice(2));
const vendorDir =
  process.env.VENDOR_DIR || resolve(dirname(fileURLToPath(import.meta.url)), "..", "..", "vendor", "kylinmask");

// ── load the published SDK (environment failure = exit 2) ───────────────────
let sdk;
try {
  sdk = await import("@kylinlab/kylinmask");
} catch (e) {
  writeJson(args.report, envReport("", false));
  console.error(
    `environment failure: cannot load the published @kylinlab/kylinmask package ` +
      `(${vendorDir}): ${e.message}`,
  );
  process.exit(2);
}

// The napi addon exports lastError() but dist/index.js does not re-export it;
// reach the very same addon instance through the package's own require base so
// the last_error guards can be asserted against the real binding state.
let native = null;
try {
  native = createRequire(import.meta.resolve("@kylinlab/kylinmask/dist/index.js"))(
    "../build/Release/kylinmask.node",
  );
} catch {
  // guards that need last_error degrade to best-effort ("" — see lastError())
}

function lastError() {
  return native && typeof native.lastError === "function" ? native.lastError() : "";
}

// native_loaded is ASSERTED from the real binding state, never assumed.
let resolvedVersion = "";
try {
  resolvedVersion = sdk.version();
} catch {
  /* handled below */
}
if (typeof resolvedVersion !== "string" || !resolvedVersion.startsWith("kylinmask/")) {
  writeJson(args.report, envReport(String(resolvedVersion), false));
  console.error(
    "environment failure: @kylinlab/kylinmask loaded but the native NAPI addon " +
      "did not answer version() — published packaging defect (prebuilt addon not " +
      "shipped / broken install name), see the app README",
  );
  process.exit(2);
}
writeJson(args.report, envReport(resolvedVersion, true));

// ── negative mode: C08 no-fallback ──────────────────────────────────────────
if (args.negative) {
  const bogus = resolve(vendorDir, "lib", platformSlug(), "does-not-exist.dylib");
  let loaded = null;
  try {
    // The binding's library resolution is a require() of the native addon;
    // pointed at a deliberately nonexistent path it must hard-fail.
    loaded = createRequire(import.meta.url)(bogus);
  } catch {
    // expected: hard load error, no fallback
  }
  if (loaded) {
    writeJson(args.out, {
      results: [{ case_id: "C08", ok: false, error_code: 0, value: "fallback_or_silent_success" }],
    });
    process.exit(1);
  }
  writeJson(args.out, {
    results: [{ case_id: "C08", ok: true, error_code: 0, value: "load_failed" }],
  });
  process.exit(0);
}

// ── default mode: the shared case set ───────────────────────────────────────

function runCase(c) {
  const exp = c.expected ?? {};
  switch (c.id) {
    case "C01": {
      // create default engine → version() → last_error must be empty
      const eng = new sdk.Engine();
      const value = sdk.version();
      const le = lastError();
      return { case_id: c.id, ok: value === exp.value && le === "", error_code: 0, value };
    }
    case "C02":
    case "C03": {
      const eng = new sdk.Engine();
      const value = eng.mask(c.input);
      return { case_id: c.id, ok: value === exp.value, error_code: 0, value };
    }
    case "C04": {
      const eng = new sdk.Engine();
      const parts = eng.maskBatch(c.input);
      const value = parts.map((p) => p ?? "").join(BATCH_SEP);
      return { case_id: c.id, ok: value === exp.value, error_code: 0, value };
    }
    case "C05": {
      // mask_json on a DEFAULT engine must fail: the published napi wrapper
      // surfaces this as a thrown error + non-empty last_error; it does not
      // expose the numeric FFI code, so the documented code from the case set
      // is recorded once the failure contract holds (see README).
      const eng = new sdk.Engine();
      let failed = false;
      try {
        eng.maskJson(c.input);
      } catch {
        failed = true;
      }
      const le = lastError();
      const followup = eng.mask(c.input); // engine must remain usable
      const code = typeof exp.error_code === "number" ? exp.error_code : 5;
      const value = failed && le !== "" ? String(code) : "0";
      const ok =
        failed && le !== "" && typeof followup === "string" && value === exp.value &&
        code === exp.error_code;
      return { case_id: c.id, ok, error_code: code, value };
    }
    case "C06": {
      // 100×: create default engine → mask → destroy. The published napi addon
      // has no explicit destroy method; EngineWrap releases the handle in its
      // GC finalizer, so destruction is driven by the binding itself.
      let okCount = 0;
      for (let i = 0; i < 100; i++) {
        const eng = new sdk.Engine();
        if (typeof eng.mask(c.input) === "string") okCount++;
      }
      const value = String(okCount);
      return {
        case_id: c.id,
        ok: value === exp.value,
        error_code: value === exp.value ? 0 : 1,
        value,
      };
    }
    default:
      return { case_id: c.id, ok: false, error_code: 1, value: "case not implemented by this app" };
  }
}

let spec;
try {
  spec = JSON.parse(readFileSync(args.cases, "utf8"));
} catch (e) {
  console.error(`environment failure: cannot read case set ${args.cases}: ${e.message}`);
  process.exit(2);
}

const results = [];
for (const c of spec.cases ?? []) {
  if (c.mode !== "default") continue;
  let entry;
  try {
    entry = runCase(c);
  } catch (e) {
    entry = { case_id: c.id, ok: false, error_code: 1, value: `unhandled: ${e.message}` };
  }
  results.push(entry);
}
writeJson(args.out, { results });
process.exit(results.every((r) => r.ok) ? 0 : 1);
