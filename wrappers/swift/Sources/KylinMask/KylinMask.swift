// KylinMask — Swift SDK (thin glue over the C-FFI core).
//
// No masking logic lives here: the Swift layer only translates the C ABI into
// a safe, idiomatic API (RAII handles, Swift String, thrown errors).
//
// Quick start:
//
//     let engine = try Engine()
//     try engine.mask("call 13812345678 or me@a.com")
//     // -> "call 138****5678 or m****@a.com"
//
// Structured (key-based) log redaction uses an engine created with a
// structured config (e.g. the logger-v1 profile):
//
//     let cfg = try String(contentsOfFile: loggerV1ProfilePath, encoding: .utf8)
//     let logger = try Engine(configJSON: cfg)
//     try logger.maskJSON(#"{"user":"alice","token":"abc"}"#)
//     // -> {"user":"alice","token":"***"}

import CKylinMask
import Foundation

/// Errors thrown by the KylinMask Swift SDK.
public enum KylinMaskError: Error, CustomStringConvertible {
    /// The config JSON could not be compiled into an engine.
    case invalidConfig
    /// The engine has no structured config, or the input is invalid JSON.
    case structuredUnsupported
    /// An FFI call returned NULL unexpectedly.
    case ffiFailure(String)

    public var description: String {
        switch self {
        case .invalidConfig: return "KylinMask: invalid config JSON"
        case .structuredUnsupported:
            return "KylinMask: engine has no structured config or input is invalid JSON"
        case .ffiFailure(let op): return "KylinMask: \(op) failed"
        }
    }
}

/// Library version, e.g. "kylinmask/1.2.0".
public func version() -> String {
    String(cString: kylinmask_version())
}

/// A default JSON config template.
public func defaultConfig() -> String {
    guard let p = kylinmask_default_config() else { return "" }
    defer { kylinmask_free_string(p) }
    return String(cString: p)
}

/// Read a single hit-statistics snapshot (rule name → count).
public struct MaskStats {
    public let total: UInt64
    public let rules: [String: UInt64]

    fileprivate init(from raw: KylinMaskStats) {
        total = raw.total
        var rules: [String: UInt64] = [:]
        if let names = raw.names, let counts = raw.counts {
            for i in 0..<raw.rule_count {
                if let namePtr = names[i] {
                    rules[String(cString: namePtr)] = counts[i]
                }
            }
        }
        self.rules = rules
    }
}

internal func takeAndFree(_ p: UnsafeMutablePointer<CChar>?) -> String {
    guard let p = p else { return "" }
    defer { kylinmask_free_string(p) }
    return String(cString: p)
}

/// Chunked streaming masker bound to an `Engine`.
/// Chunk boundaries may split a match; the core carries the overlap.
public final class Stream {
    private let handle: OpaquePointer
    private let owner: Engine

    fileprivate init(engine: Engine) throws {
        guard let h = kylinmask_stream_create(engine.rawHandle) else {
            throw KylinMaskError.ffiFailure("stream_create")
        }
        self.handle = h
        self.owner = engine // the stream must not outlive its engine
    }

    /// Push a raw chunk; returns the masked prefix that is safe to emit now.
    public func push(_ chunk: String) -> String {
        chunk.withCString { c in
            takeAndFree(kylinmask_stream_push(handle, c, strlen(c)))
        }
    }

    /// Finish streaming; returns any remaining masked text.
    public func finish() -> String {
        takeAndFree(kylinmask_stream_finish(handle))
    }

    deinit {
        kylinmask_stream_destroy(handle)
    }
}

/// The masking engine (RAII wrapper around `KylinMaskEngine*`).
public final class Engine {
    fileprivate let rawHandle: OpaquePointer

    /// Create an engine. Pass `nil` (or omit) for the built-in default config;
    /// pass a profile JSON (e.g. configs/profiles/logger-v1.json) for
    /// structured/log-redaction mode.
    public init(configJSON: String? = nil) throws {
        let cfg = configJSON ?? ""
        let handle = cfg.withCString { kylinmask_create($0) }
        guard let handle = handle else {
            throw KylinMaskError.invalidConfig
        }
        self.rawHandle = handle
    }

    deinit {
        kylinmask_destroy(rawHandle)
    }

    /// Content-based masking of free text (PII rules).
    public func mask(_ text: String) -> String {
        text.withCString { c in
            takeAndFree(kylinmask_mask_text(rawHandle, c))
        }
    }

    /// Structured (key-based) masking of a JSON string. Requires an engine
    /// created with a structured config; output is byte-identical across all
    /// language SDKs for the same input.
    public func maskJSON(_ json: String) throws -> String {
        let out = json.withCString { c in
            kylinmask_mask_json(rawHandle, c)
        }
        guard out != nil else {
            throw KylinMaskError.structuredUnsupported
        }
        return takeAndFree(out)
    }

    /// Mask a batch of texts in one FFI round-trip.
    public func maskBatch(_ texts: [String]) -> [String] {
        guard !texts.isEmpty else { return [] }
        // strdup keeps each C string alive for the FFI call; free after.
        let cStrings = texts.map { strdup($0)! }
        defer { cStrings.forEach { free($0) } }
        var ptrs = cStrings.map { UnsafePointer($0) }
        var result = kylinmask_mask_batch(rawHandle, &ptrs, texts.count)
        defer { kylinmask_free_string_array(&result) }
        guard let data = result.data else { return Array(repeating: "", count: texts.count) }
        return (0..<result.len).map { i in
            data[i].map { String(cString: $0) } ?? ""
        }
    }

    /// Create a streaming masker bound to this engine.
    public func stream() throws -> Stream {
        try Stream(engine: self)
    }

    /// Read hit statistics (total + per-rule counts).
    public func stats() -> MaskStats {
        var raw = kylinmask_stats(rawHandle)
        defer { kylinmask_free_stats(&raw) }
        return MaskStats(from: raw)
    }
}
