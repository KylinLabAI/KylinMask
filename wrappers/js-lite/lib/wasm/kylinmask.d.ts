/* tslint:disable */
/* eslint-disable */
/**
 * Masking engine backed by the Rust KylinMask core, exposed to JS.
 */
export class LiteEngine {
  free(): void;
  /**
   * Mask a batch of texts (one engine pass each).
   */
  maskBatch(texts: (string)[]): (string)[];
  /**
   * Build an engine. `config_json` is an optional JSON profile; pass
   * `undefined`, `null`, or `""` for the built-in default rule set. Throws on
   * invalid JSON.
   */
  constructor(config_json?: string);
  /**
   * Structured (key-based) masking of a JSON string. Throws when this engine
   * has no structured config, and on invalid JSON.
   */
  maskJson(json: string): string;
  /**
   * Mask free text.
   */
  maskText(text: string): string;
}

export type InitInput = RequestInfo | URL | Response | BufferSource | WebAssembly.Module;

export interface InitOutput {
  readonly memory: WebAssembly.Memory;
  readonly __wbg_liteengine_free: (a: number, b: number) => void;
  readonly liteengine_maskBatch: (a: number, b: number, c: number) => [number, number];
  readonly liteengine_maskJson: (a: number, b: number, c: number) => [number, number, number, number];
  readonly liteengine_maskText: (a: number, b: number, c: number) => [number, number];
  readonly liteengine_new: (a: number, b: number) => [number, number, number];
  readonly __wbindgen_export_0: WebAssembly.Table;
  readonly __wbindgen_malloc: (a: number, b: number) => number;
  readonly __wbindgen_realloc: (a: number, b: number, c: number, d: number) => number;
  readonly __externref_table_alloc: () => number;
  readonly __externref_drop_slice: (a: number, b: number) => void;
  readonly __wbindgen_free: (a: number, b: number, c: number) => void;
  readonly __externref_table_dealloc: (a: number) => void;
  readonly __wbindgen_start: () => void;
}

export type SyncInitInput = BufferSource | WebAssembly.Module;
/**
* Instantiates the given `module`, which can either be bytes or
* a precompiled `WebAssembly.Module`.
*
* @param {{ module: SyncInitInput }} module - Passing `SyncInitInput` directly is deprecated.
*
* @returns {InitOutput}
*/
export function initSync(module: { module: SyncInitInput } | SyncInitInput): InitOutput;

/**
* If `module_or_path` is {RequestInfo} or {URL}, makes a request and
* for everything else, calls `WebAssembly.instantiate` directly.
*
* @param {{ module_or_path: InitInput | Promise<InitInput> }} module_or_path - Passing `InitInput` directly is deprecated.
*
* @returns {Promise<InitOutput>}
*/
export default function __wbg_init (module_or_path?: { module_or_path: InitInput | Promise<InitInput> } | InitInput | Promise<InitInput>): Promise<InitOutput>;
