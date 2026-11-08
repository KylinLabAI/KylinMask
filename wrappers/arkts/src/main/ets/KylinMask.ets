// KylinMask.ets — ArkTS facade over the KylinMask NAPI module.
//
// Thin glue by design (Architecture §4): this file owns NO masking logic. It
// forwards to `libkylinmask_napi.so`, which in turn marshals into the Rust core
// through the stable C ABI (core/include/kylinmask.h). Output is byte-identical
// with every other KylinMask SDK.

// The NAPI module is untyped at the language level; declare its contract once
// so the rest of this file is statically checked in ArkTS strict mode.
interface KylinMaskNative {
  version(): string;
  defaultConfig(): string;
  create(configJson: string): bigint;
  mask(handle: bigint, text: string): string;
  maskJson(handle: bigint, json: string): string;
  maskBatch(handle: bigint, texts: string[]): string[];
  stats(handle: bigint): EngineStats;
  destroy(handle: bigint): void;
  createStream(handle: bigint): bigint;
  streamPush(stream: bigint, chunk: string): string;
  streamFinish(stream: bigint): string;
  destroyStream(stream: bigint): void;
}

// `libkylinmask_napi.so` is resolved from the app's `libs/arm64-v8a/` (or from
// the HAR that this package ships).
import nativeModule from 'libkylinmask_napi.so';

const native: KylinMaskNative = nativeModule as KylinMaskNative;

/** Per-rule hit counter returned by [MaskEngine.stats]. */
export interface RuleStat {
  name: string;
  count: bigint;
}

/** Aggregate engine counters returned by [MaskEngine.stats]. */
export interface EngineStats {
  total: bigint;
  rules: RuleStat[];
}

/**
 * A masking engine: one native core instance with its own compiled config.
 *
 * Create one per configuration and reuse it — construction compiles the rules.
 * Call [destroy] when done (the native memory is not garbage-collected).
 */
export class MaskEngine {
  private handle: bigint | undefined;

  /**
   * @param configJson Optional config JSON (see `configs/profiles/*.json`).
   *        Omit for the built-in PII rule set.
   * @throws Error when the config is rejected by the core.
   */
  constructor(configJson?: string) {
    this.handle = native.create(configJson === undefined ? '' : configJson);
  }

  /** Library version string, e.g. `kylinmask/1.2.0`. */
  static version(): string {
    return native.version();
  }

  /** The built-in default config JSON (the same bytes the other SDKs use). */
  static defaultConfig(): string {
    return native.defaultConfig();
  }

  /** Content-based masking of free text (PII rules). */
  mask(text: string): string {
    return native.mask(this.requireHandle(), text);
  }

  /**
   * Structured (key-based) masking of a JSON string. Requires an engine created
   * with a structured config; keys are re-serialized in sorted order — the
   * byte-identical contract shared by every KylinMask SDK.
   */
  maskJson(json: string): string {
    return native.maskJson(this.requireHandle(), json);
  }

  /** Mask a batch of texts (one native round-trip). */
  maskBatch(texts: string[]): string[] {
    return native.maskBatch(this.requireHandle(), texts);
  }

  /** Total hits plus per-rule counters. */
  stats(): EngineStats {
    return native.stats(this.requireHandle());
  }

  /** Release the native engine. Idempotent. */
  destroy(): void {
    const handle = this.handle;
    if (handle !== undefined) {
      this.handle = undefined;
      native.destroy(handle);
    }
  }

  /**
   * A streaming masker bound to this engine.
   *
   * A pattern split across two `push()` calls is still masked: the core holds
   * back an overlap window. `destroy()` the stream when finished; text pushed
   * after `finish()` is masked immediately.
   */
  stream(): MaskStream {
    return new MaskStream(native.createStream(this.requireHandle()));
  }

  private requireHandle(): bigint {
    const handle = this.handle;
    if (handle === undefined) {
      throw new Error('KylinMask engine has already been destroyed');
    }
    return handle;
  }
}

/**
 * Incremental masking of a byte stream (e.g. a log file read in chunks).
 *
 * Obtain one from [MaskEngine.stream]; it is bound to that engine's lifetime.
 * Concatenating every [push] result plus [finish] equals the single-shot
 * [MaskEngine.mask] of the whole text.
 */
export class MaskStream {
  private handle: bigint | undefined;

  /** @internal Constructed by [MaskEngine.stream], never by callers. */
  constructor(streamHandle: bigint) {
    this.handle = streamHandle;
  }

  /** Mask the next chunk; returns the prefix that is safe to emit now. */
  push(chunk: string): string {
    return native.streamPush(this.requireHandle(), chunk);
  }

  /** End the stream; returns the remaining masked text. */
  finish(): string {
    return native.streamFinish(this.requireHandle());
  }

  /** Release the native stream. Idempotent. */
  destroy(): void {
    const handle = this.handle;
    if (handle !== undefined) {
      this.handle = undefined;
      native.destroyStream(handle);
    }
  }

  private requireHandle(): bigint {
    const handle = this.handle;
    if (handle === undefined) {
      throw new Error('KylinMask stream has already been destroyed');
    }
    return handle;
  }
}
