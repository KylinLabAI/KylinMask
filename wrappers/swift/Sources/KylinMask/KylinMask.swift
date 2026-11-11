import CKylinMask
import Foundation

/// Errors surfaced by the KylinMask Swift wrapper.
public enum KylinMaskError: Error {
    case invalidConfig
    case structuredUnsupported
    case ffiFailure(String)
}

/// Reads the thread-local last-error message from the core (UTF-8, or "").
private func lastError() -> String {
    guard let p = kylinmask_last_error() else { return "" }
    return String(cString: p)
}

/// A configured KylinMask engine.
public final class Engine {
    let rawHandle: OpaquePointer

    /// Create an engine. Pass `nil` (or `""`) for the built-in default config.
    public init(configJSON: String? = nil) throws {
        let cfg = configJSON ?? ""
        let handle: OpaquePointer?
        if cfg.isEmpty {
            handle = kylinmask_create(nil, 0, nil)
        } else {
            handle = cfg.withCString { kylinmask_create($0, strlen($0), nil) }
        }
        guard let h = handle else {
            throw KylinMaskError.invalidConfig
        }
        rawHandle = h
    }

    deinit {
        kylinmask_destroy(rawHandle)
    }

    /// Mask a plain-text string.
    public func mask(_ text: String) -> String {
        text.withCString { c in
            takeAndFree(kylinmask_mask_text(rawHandle, c, strlen(c), nil))
        }
    }

    /// Structured (key-based) masking. Throws when the engine has no structured
    /// config (unsupported) or the input is invalid JSON.
    public func maskJSON(_ json: String) throws -> String {
        let out = json.withCString { c in
            kylinmask_mask_json(rawHandle, c, strlen(c), nil)
        }
        guard let o = out else {
            throw KylinMaskError.structuredUnsupported
        }
        return takeAndFree(o)
    }

    /// Mask a batch of strings.
    public func maskBatch(_ texts: [String]) -> [String] {
        // Stable, owned C-string copies so the pointers outlive the batch call.
        let cstrs = texts.map { $0.withCString { strdup($0)! } }
        defer { cstrs.forEach { free($0) } }
        var ptrs: [UnsafePointer<CChar>?] = cstrs.map { UnsafePointer($0) }
        // `lens` is REQUIRED by the C-ABI (byte lengths; the NUL-terminated
        // fallback was removed with TODO-013). `utf8.count` is the UTF-8 byte
        // length; escaping a pointer out of `withCString` is undefined
        // behaviour and yielded 0 for every element.
        var lens: [Int] = texts.map { $0.utf8.count }
        var arr = kylinmask_mask_batch(rawHandle, &ptrs, &lens, texts.count, nil)
        var result: [String] = []
        for i in 0..<Int(arr.len) {
            if let p = arr.data?[i] {
                result.append(String(cString: p))
            } else {
                result.append("")
            }
        }
        kylinmask_free_string_array(&arr)
        return result
    }

    /// Create a streaming masker bound to this engine.
    public func makeStream() throws -> Stream {
        guard let s = kylinmask_stream_create(rawHandle, nil) else {
            throw KylinMaskError.ffiFailure("stream_create: " + lastError())
        }
        return Stream(raw: s)
    }

    /// Current hit statistics.
    public func stats() -> (total: UInt64, rules: [String: UInt64]) {
        var s = kylinmask_stats(rawHandle)
        var rules: [String: UInt64] = [:]
        for i in 0..<Int(s.rule_count) {
            if let name = s.names?[i] {
                rules[String(cString: name)] = s.counts?[i] ?? 0
            }
        }
        kylinmask_free_stats(&s)
        return (total: s.total, rules: rules)
    }
}

/// A streaming masker.
public final class Stream {
    let raw: OpaquePointer

    init(raw: OpaquePointer) { self.raw = raw }

    deinit {
        kylinmask_stream_destroy(raw)
    }

    /// Push a chunk; returns the masked prefix safe to emit now.
    public func push(_ chunk: String) -> String {
        chunk.withCString { c in
            takeAndFree(kylinmask_stream_push(raw, c, strlen(c)))
        }
    }

    /// Finish streaming; returns any remaining masked text.
    public func finish() -> String {
        takeAndFree(kylinmask_stream_finish(raw))
    }
}

// MARK: - helpers

/// Convert a (non-null) C string pointer to a Swift String and free it.
private func takeAndFree(_ p: UnsafeMutablePointer<CChar>?) -> String {
    guard let p = p else { return "" }
    let s = String(cString: p)
    kylinmask_free_string(p)
    return s
}

// MARK: - library info

public func kylinMaskVersion() -> String {
    String(cString: kylinmask_version())
}

public func kylinMaskDefaultConfig() -> String {
    takeAndFree(kylinmask_default_config())
}
