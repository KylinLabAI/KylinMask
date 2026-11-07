// kylinmask-lite — WASM binding over the Rust KylinMask core (via wasm-bindgen).
// No JS fallback: the same Rust engine every other SDK runs is compiled to
// WebAssembly and loaded here, so masking is byte-identical on the canonical
// fixture set (test/fixtures/cases.json).
//
// Works in Node (tests/dev) and browsers / Electron / miniprograms: under Node
// the .wasm is read from disk; elsewhere it is fetched relative to this module.

import init, { LiteEngine as WasmEngine } from '../lib/wasm/kylinmask.js';
import { readFileSync } from 'node:fs';

const isNode =
  typeof process !== 'undefined' && process.versions && process.versions.node;

// Top-level await: the wasm module must be initialized before any engine is
// constructed. ESM top-level await is supported by Node (>=14.8) and browsers.
if (isNode) {
  const bytes = readFileSync(
    new URL('../lib/wasm/kylinmask_bg.wasm', import.meta.url)
  );
  // wasm-bindgen 0.2.99 warns if the bytes are passed positionally; wrap them in
  // the documented single-object form to keep the console clean.
  await init({ module_or_path: bytes });
} else {
  await init();
}

/**
 * Masking engine backed by the Rust KylinMask core (via WebAssembly).
 *
 * @param {string} [configJson] optional JSON config (profile). Empty/undefined
 *   selects the built-in default rule set.
 */
export class LiteEngine {
  constructor(configJson) {
    this._wasm = new WasmEngine(configJson);
  }

  /** Mask free text. @param {string} text @returns {string} */
  mask(text) {
    return this._wasm.maskText(text);
  }

  /** Mask a batch of texts. @param {string[]} texts @returns {string[]} */
  maskBatch(texts) {
    return this._wasm.maskBatch(texts);
  }

  /**
   * Structured (key-based) masking of a JSON string. Throws when this engine has
   * no structured config, and on invalid JSON.
   * @param {string} json @returns {string}
   */
  maskJson(json) {
    try {
      return this._wasm.maskJson(json);
    } catch (e) {
      // wasm-bindgen surfaces a Rust `JsError` as a JS Error/string. Reclassify
      // so callers get `Error` for "no structured config" and `SyntaxError` for
      // genuine JSON parse failures (matching the documented contract).
      const msg = typeof e === 'string' ? e : e && e.message;
      if (msg && /no structured config/i.test(msg)) {
        throw new Error('kylinmask: engine has no structured config');
      }
      throw new SyntaxError(msg || 'kylinmask: mask_json failed');
    }
  }

  /** Release the WASM engine immediately instead of waiting for GC. */
  destroy() {
    this._wasm.free();
  }
}

export default LiteEngine;
