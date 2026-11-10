// KylinMask Swift SDK tests.
//
// 1. Conformance: every case in test/fixtures/cases.json must produce
//    byte-identical output (exact String equality) — the cross-language
//    contract shared by all SDKs.
// 2. Structured masking: logger-v1 profile masks deny-listed keys.
// 3. Batch, stream, and stats smoke tests.

import XCTest
@testable import KylinMask

final class KylinMaskTests: XCTestCase {
    /// Repo root, resolved relative to this source file:
    /// <root>/wrappers/swift/Tests/KylinMaskTests/KylinMaskTests.swift
    private var repoRoot: String {
        (#filePath as NSString).deletingLastPathComponent  // .../Tests/KylinMaskTests
            + "/../../../.."  // repo root (KylinMaskTests -> Tests -> swift -> wrappers -> root)
    }

    // MARK: - Basic

    func testVersionIsReported() {
        XCTAssertTrue(kylinMaskVersion().hasPrefix("kylinmask/"), kylinMaskVersion())
    }

    func testDefaultConfigIsUsable() throws {
        let cfg = kylinMaskDefaultConfig()
        XCTAssertFalse(cfg.isEmpty)
        _ = try Engine(configJSON: cfg)
    }

    func testMasksPhoneAndEmail() throws {
        let engine = try Engine()
        XCTAssertEqual(
            try engine.mask("联系 13812345678 或 13900001111"),
            "联系 138****5678 或 139****1111"
        )
        XCTAssertEqual(
            try engine.mask("邮箱 alice.bob@example.com 收到"),
            "邮箱 a****@example.com 收到"
        )
    }

    // MARK: - Cross-language conformance (byte-identical)

    func testFixtureCasesAreByteIdentical() throws {
        let data = try Data(contentsOf: URL(fileURLWithPath: repoRoot + "/test/fixtures/cases.json"))
        let document = try XCTUnwrap(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        let cases = try XCTUnwrap(document["cases"] as? [[String: Any]])
        XCTAssertFalse(cases.isEmpty)
        var skipped = 0

        for c in cases {
            let name = try XCTUnwrap(c["name"] as? String)
            let kind = (c["kind"] as? String) ?? "mask"
            let engine: Engine
            if let cfg = c["config"] {
                let cfgJSON = String(data: try JSONSerialization.data(withJSONObject: cfg), encoding: .utf8)
                engine = try Engine(configJSON: cfgJSON)
            } else {
                engine = try Engine()
            }
            // ARC-managed: the wrapper releases the native handle in deinit.

            switch kind {
            case "mask":
                let input = try XCTUnwrap(c["input"] as? String)
                let expected = try XCTUnwrap(c["expected"] as? String)
                XCTAssertEqual(engine.mask(input), expected, "case \(name) diverged")
            case "batch":
                let inputs = try XCTUnwrap(c["inputs"] as? [String])
                let expected = try XCTUnwrap(c["expected"] as? [String])
                XCTAssertEqual(engine.maskBatch(inputs), expected, "case \(name) diverged")
            case "stream":
                let chunks = try XCTUnwrap(c["chunks"] as? [String])
                let expected = try XCTUnwrap(c["expected"] as? String)
                let stream = try engine.makeStream()
                var acc = ""
                for chunk in chunks { acc += stream.push(chunk) }
                acc += stream.finish()
                XCTAssertEqual(acc, expected, "case \(name) diverged")
            case "stats":
                let inputs = try XCTUnwrap(c["inputs"] as? [String])
                for text in inputs { _ = engine.mask(text) }
                let expected = try XCTUnwrap(c["expected"] as? [String: Any])
                let expectedTotal = try XCTUnwrap(expected["total"] as? Int)
                let expectedRules = try XCTUnwrap(expected["rules"] as? [String: Int])
                let stats = engine.stats()
                XCTAssertEqual(stats.total, UInt64(expectedTotal), "case \(name) diverged (total)")
                XCTAssertEqual(stats.rules.mapValues(Int.init), expectedRules, "case \(name) diverged (rules)")
            case "json":
                let input = try XCTUnwrap(c["input"] as? String)
                let expected = try XCTUnwrap(c["expected"] as? String)
                XCTAssertEqual(try engine.maskJSON(input), expected, "case \(name) diverged")
            case "error":
                // The KylinMask module wraps the hpp, which passes nil for the
                // C-ABI `err` out-param — numeric codes are not reachable here.
                // The exact codes are asserted by the raw-FFI runners
                // (python/dart/C++/Go); the failure behavior of the same ops is
                // covered by testStructuredRejectsInvalidJSON.
                skipped += 1
                print("skip \(name) (error codes not exposed through the module boundary)")
            default:
                XCTFail("unknown case kind: \(kind)")
            }
        }
        if skipped > 0 {
            print("conformance: \(skipped) fixture case(s) skipped")
        }
    }

    // MARK: - Structured masking (logger-v1)

    private func makeLoggerV1Engine() throws -> Engine {
        let cfg = try String(contentsOfFile: repoRoot + "/configs/profiles/logger-v1.json", encoding: .utf8)
        return try Engine(configJSON: cfg)
    }

    func testStructuredMasksDenyListedKeys() throws {
        let engine = try makeLoggerV1Engine()
        XCTAssertEqual(try engine.maskJSON(#"{"token":"abc"}"#), #"{"token":"***"}"#)
        let out = try engine.maskJSON(
            #"{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}"#
        )
        // Structured mode replaces deny-listed key values only (no content
        // rules) and re-serializes keys in sorted order — the byte-identical
        // contract every SDK shares.
        XCTAssertEqual(
            out,
            #"{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}"#
        )
    }

    func testStructuredRejectsInvalidJSON() throws {
        let engine = try makeLoggerV1Engine()
        XCTAssertThrowsError(try engine.maskJSON("{not-json"))
    }

    // MARK: - Batch / Stream / Stats

    func testBatchMatchesSingleCalls() throws {
        let engine = try Engine()
        let inputs = ["a@b.com", "13812345678", "no secrets here"]
        let batch = engine.maskBatch(inputs)
        XCTAssertEqual(batch.count, inputs.count)
        for (input, masked) in zip(inputs, batch) {
            XCTAssertEqual(masked, engine.mask(input))
        }
    }

    func testStreamAcrossSplitMatch() throws {
        let engine = try Engine()
        let stream = try engine.makeStream()
        var acc = ""
        acc += stream.push("call 13812")
        acc += stream.push("345678 end")
        acc += stream.finish()
        XCTAssertEqual(acc, "call 138****5678 end")
    }

    func testStatsCountHits() throws {
        let engine = try Engine()
        _ = engine.mask("13812345678")
        _ = engine.mask("13812345678")
        let stats = engine.stats()
        XCTAssertEqual(stats.total, UInt64(2))
    }
}
