//
// App-level E2E case engine for the iOS sample.
//
// Shared by the SwiftUI self-test screen and the XCTest target. Every assertion
// goes through the published Swift wrapper (wrappers/swift) into the C-ABI
// core — there is no masking logic here. Case ids, expectations and the nightly
// split come from test/e2e/cases.json.
//
// Cases the Swift wrapper cannot observe numerically (create/mask C error codes,
// invalid raw bytes, runtime library lookup) are reported as skipped, exactly
// like the desktop Swift sample.
import Foundation
import KylinMask

struct CaseOutcome {
    let id: String
    let ok: Bool
    let detail: String
    let skipped: Bool

    init(id: String, ok: Bool, detail: String, skipped: Bool = false) {
        self.id = id
        self.ok = ok
        self.detail = detail
        self.skipped = skipped
    }
}

/// Bundle sentinel so the resource lookup also works from within the test bundle.
final class ResourceBundleToken {}

enum SampleResources {
    static func profile(_ name: String) throws -> String {
        for bundle in [Bundle.main, Bundle(for: ResourceBundleToken.self)] {
            if let url = bundle.url(forResource: name, withExtension: "json"),
               let text = try? String(contentsOf: url, encoding: .utf8) {
                return text
            }
        }
        throw KylinMaskError.ffiFailure("missing bundled resource \(name).json")
    }
}

final class E2ECases {
    static let allIDs = [
        "E2E-01", "E2E-02", "E2E-03", "E2E-04", "E2E-05", "E2E-06", "E2E-07",
        "E2E-08", "E2E-09", "E2E-10", "E2E-11", "E2E-12", "E2E-13", "E2E-14",
        "E2E-15", "E2E-16", "E2E-17", "E2E-18", "E2E-19", "E2E-20", "E2E-21",
        "E2E-22", "E2E-23", "E2E-24", "E2E-25", "E2E-26", "E2E-27", "E2E-28",
        "E2E-29", "E2E-30", "E2E-31", "E2E-32", "E2E-33", "E2E-34", "E2E-35",
        "E2E-36",
    ]

    /// test/e2e/cases.json `profiles.nightly`.
    static let nightlyIDs: Set<String> = ["E2E-23", "E2E-32", "E2E-33"]

    private let ruleOrder = ["phone", "idcard", "email", "bankcard", "ip"]

    func run(_ id: String, nightly: Bool) -> CaseOutcome {
        if Self.nightlyIDs.contains(id) && !nightly {
            return CaseOutcome(id: id, ok: true,
                               detail: "nightly case (set KYLINMASK_E2E_NIGHTLY=1)",
                               skipped: true)
        }
        switch id {
        case "E2E-01": return versionCase(id)
        case "E2E-02": return defaultConfigCase(id)
        case "E2E-03", "E2E-34":
            return CaseOutcome(id: id, ok: true, skipped: true,
                               detail: "link-time loader; covered by the build/link gate")
        case "E2E-04": return text(id, "联系 13812345678 或 13900001111")
        case "E2E-05": return text(id, "身份证 11010519900307123X 已验证")
        case "E2E-06": return text(id, "邮箱 alice.bob@example.com 收到")
        case "E2E-07": return text(id, "卡号 6217001234567890123 支付")
        case "E2E-08": return text(id, "来自 192.168.1.100 的请求")
        case "E2E-09": return text(id, "电话13812345678 邮箱a@b.com")
        case "E2E-10": return text(id, "hello world")
        case "E2E-11": return text(id, "前缀🙂 联系13812345678 后缀")
        case "E2E-12":
            return text(id, "电话13812345678 邮箱a@b.com 来自192.168.1.100", config: .lite)
        case "E2E-13": return customWordCase(id)
        case "E2E-14", "E2E-15", "E2E-27", "E2E-28", "E2E-36":
            return CaseOutcome(id: id, ok: true, skipped: true,
                               detail: "the Swift wrapper surfaces enum errors, not numeric codes")
        case "E2E-16": return noStateBleedCase(id)
        case "E2E-17": return batchCase(id, ["13812345678", "a@b.com", "hello"])
        case "E2E-18": return batchCase(id, [])
        case "E2E-19": return batch1000Case(id)
        case "E2E-20": return streamSplitCase(id)
        case "E2E-21": return streamChunksCase(id)
        case "E2E-22": return streamLateCase(id)
        case "E2E-23": return streamLargeCase(id)
        case "E2E-24":
            return jsonCase(id, "{\"user\":\"alice\",\"token\":\"abc\",\"n\":1}",
                            "{\"n\":1,\"token\":\"***\",\"user\":\"alice\"}", config: .loggerV1)
        case "E2E-25":
            return jsonCase(id, "{\"a\":{\"password\":\"p\"},\"l\":[{\"api_key\":\"k\"}],\"API_KEY\":\"z\"}",
                            "{\"API_KEY\":\"***\",\"a\":{\"password\":\"***\"},\"l\":[{\"api_key\":\"***\"}]}",
                            config: .loggerV1)
        case "E2E-26": return maxDepthCase(id)
        case "E2E-29": return statsCase(id, [], "total=1;phone=1;idcard=0;email=0;bankcard=0;ip=0",
                                        masks: ["13812345678"])
        case "E2E-30": return statsCase(id, [], "total=2;phone=1;idcard=0;email=1;bankcard=0;ip=0",
                                        masks: ["13812345678", "a@b.com"])
        case "E2E-31": return statsCase(id, .lite, "total=0;phone=0;idcard=0;email=0", masks: [])
        case "E2E-32": return lifecycleCase(id)
        case "E2E-33": return concurrencyCase(id)
        case "E2E-35":
            return CaseOutcome(id: id, ok: true, skipped: true,
                               detail: "NDJSON ordering is a desktop-CLI contract; XCTest runs one assertion per case")
        default:
            return CaseOutcome(id: id, ok: false, detail: "unknown case id")
        }
    }

    /// Run every id in manifest order; nightly ids follow the same switch.
    func runAll(nightly: Bool) -> [CaseOutcome] {
        Self.allIDs.map { run($0, nightly: nightly) }
    }

    // MARK: - cases

    private func versionCase(_ id: String) -> CaseOutcome {
        let expected = "kylinmask/0.1.10"
        let actual = kylinMaskVersion()
        return check(id, actual == expected, "expected \(expected), got \(actual)")
    }

    private func defaultConfigCase(_ id: String) -> CaseOutcome {
        let cfg = kylinMaskDefaultConfig()
        let builtin = cfg.contains("\"include_builtin\": true")
        var masked = ""
        if let engine = try? Engine(configJSON: cfg) {
            masked = engine.mask("13812345678")
        }
        let actual = "include_builtin=\(builtin);mask=\(masked)"
        let expected = "include_builtin=true;mask=138****5678"
        return check(id, actual == expected, "expected \(expected), got \(actual)")
    }

    private func text(_ id: String, _ input: String, config: Profile? = nil) -> CaseOutcome {
        do {
            let engine = try makeEngine(config)
            let actual = engine.mask(input)
            return check(id, actual == expect(id), "expected \(expect(id)), got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func customWordCase(_ id: String) -> CaseOutcome {
        let cfg = "{\"include_builtin\":false,\"rules\":[{\"name\":\"word\",\"pattern\":\"SECRET\","
            + "\"strategy\":{\"keep_first\":0,\"keep_last\":0,\"mask_char\":\"#\",\"mask_len\":6}}]}"
        do {
            let actual = try Engine(configJSON: cfg).mask("this is SECRET data")
            return check(id, actual == "this is ###### data", "got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func noStateBleedCase(_ id: String) -> CaseOutcome {
        let expected = "pii=联系 138****5678;logger_text=联系 13812345678;logger_json={\"token\":\"***\"}"
        do {
            let pii = try Engine()
            let logger = try Engine(configJSON: SampleResources.profile("logger-v1"))
            let a = pii.mask("联系 13812345678")
            let b = logger.mask("联系 13812345678")
            let c = try logger.maskJSON("{\"token\":\"abc\"}")
            let actual = "pii=\(a);logger_text=\(b);logger_json=\(c)"
            return check(id, actual == expected, "expected \(expected), got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func batchCase(_ id: String, _ inputs: [String]) -> CaseOutcome {
        let actual = Engine().maskBatch(inputs).joined(separator: "\u{001f}")
        return check(id, actual == expect(id), "expected \(expect(id)), got \(actual)")
    }

    private func batch1000Case(_ id: String) -> CaseOutcome {
        let out = Engine().maskBatch(Array(repeating: "13812345678", count: 1000))
        let first = out.first ?? ""
        let distinct = out.allSatisfy { $0 == first } ? "1" : "many"
        let actual = "count=\(out.count);distinct=\(distinct);first=\(first)"
        let expected = "count=1000;distinct=1;first=138****5678"
        return check(id, actual == expected, "expected \(expected), got \(actual)")
    }

    private func streamSplitCase(_ id: String) -> CaseOutcome {
        do {
            let s = try Engine().makeStream()
            let actual = s.push("联系 13812") + s.push("345678 或 13900001111") + s.finish()
            let expected = "联系 138****5678 或 139****1111"
            return check(id, actual == expected, "expected \(expected), got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func streamChunksCase(_ id: String) -> CaseOutcome {
        let base = "13812345678"
        let text = base + String(repeating: "x", count: 256 - base.count)
        do {
            let engine = try Engine()
            let single = engine.mask(text)
            let s = try engine.makeStream()
            var joined = ""
            var i = text.startIndex
            while text.distance(from: i, to: text.endIndex) >= 4 {
                let end = text.index(i, offsetBy: 4)
                joined += s.push(String(text[i..<end]))
                i = end
            }
            joined += s.finish()
            let actual = "equal=\(joined == single);len=\(joined.count)"
            let expected = "equal=true;len=256"
            return check(id, actual == expected, "expected \(expected), got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func streamLateCase(_ id: String) -> CaseOutcome {
        do {
            let s = try Engine().makeStream()
            _ = s.finish()
            let actual = s.push("13812345678")
            return check(id, actual == "138****5678", "got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func streamLargeCase(_ id: String) -> CaseOutcome {
        let size = 8 * 1024 * 1024
        let phone = "13812345678"
        var bytes = [UInt8](repeating: 0x61, count: size)
        var off = 0
        while off + phone.utf8.count <= size {
            for (j, c) in phone.utf8.enumerated() { bytes[off + j] = c }
            off += 1024 * 1024
        }
        let text = String(decoding: bytes, as: UTF8.self)
        do {
            let s = try Engine().makeStream()
            var joined = ""
            var i = 0
            while i < text.count {
                let start = text.index(text.startIndex, offsetBy: i)
                let end = text.index(start, offsetBy: min(64 * 1024, text.count - i))
                joined += s.push(String(text[start..<end]))
                i += 64 * 1024
            }
            joined += s.finish()
            let masked = joined.components(separatedBy: "138****5678").count - 1
            let actual = "len_in=\(text.count);len_out=\(joined.count);masked=\(masked)"
            let expected = "len_in=8388608;len_out=8388608;masked=8"
            return check(id, actual == expected, "expected \(expected), got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func jsonCase(_ id: String, _ input: String, _ expected: String,
                          config: Profile) -> CaseOutcome {
        do {
            let actual = try makeEngine(config).maskJSON(input)
            return check(id, actual == expected, "expected \(expected), got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func maxDepthCase(_ id: String) -> CaseOutcome {
        do {
            let cfg = try SampleResources.profile("logger-v1")
                .replacingOccurrences(of: "\"max_depth\": 64", with: "\"max_depth\": 1")
            let actual = try Engine(configJSON: cfg)
                .maskJSON("{\"token\":\"t\",\"a\":{\"b\":{\"token\":\"t\"}}}")
            let expected = "{\"a\":{\"b\":{\"token\":\"t\"}},\"token\":\"***\"}"
            return check(id, actual == expected, "expected \(expected), got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func statsCase(_ id: String, _ config: Profile?, _ expected: String,
                           masks: [String]) -> CaseOutcome {
        do {
            let engine = try makeEngine(config)
            for m in masks { _ = engine.mask(m) }
            let actual = statsLine(engine)
            return check(id, actual == expected, "expected \(expected), got \(actual)")
        } catch {
            return failure(id, "\(error)")
        }
    }

    private func lifecycleCase(_ id: String) -> CaseOutcome {
        // RSS is not observable through the public SDK on iOS; the desktop
        // sample asserts rss_growth_mib. This sample asserts the iteration and
        // mask contract only.
        let iterations = 10000
        var last = ""
        for _ in 1...iterations {
            do {
                let engine = try Engine()
                last = engine.mask("13812345678")
            } catch {
                return failure(id, "\(error)")
            }
        }
        let ok = last == "138****5678"
        return check(id, ok, "iterations=\(iterations);mask=\(last)")
    }

    private func concurrencyCase(_ id: String) -> CaseOutcome {
        let threads = 4
        let perThread = 1000
        let lock = NSLock()
        var failures = 0
        DispatchQueue.concurrentPerform(iterations: threads) { _ in
            do {
                let engine = try Engine()
                for _ in 0..<perThread where engine.mask("13812345678") != "138****5678" {
                    lock.lock(); failures += 1; lock.unlock()
                }
            } catch {
                lock.lock(); failures += 1; lock.unlock()
            }
        }
        return check(id, failures == 0, "all_ok=\(failures == 0)")
    }

    // MARK: - helpers

    private enum Profile { case lite, loggerV1 }

    private func makeEngine(_ profile: Profile?) throws -> Engine {
        switch profile {
        case .none: return try Engine()
        case .lite: return try Engine(configJSON: SampleResources.profile("lite"))
        case .loggerV1: return try Engine(configJSON: SampleResources.profile("logger-v1"))
        }
    }

    private func statsLine(_ engine: Engine) -> String {
        let s = engine.stats()
        var parts = ["total=\(s.total)"]
        for name in ruleOrder where s.rules[name] != nil {
            parts.append("\(name)=\(s.rules[name]!)")
        }
        return parts.joined(separator: ";")
    }

    private func check(_ id: String, _ ok: Bool, _ detail: String) -> CaseOutcome {
        CaseOutcome(id: id, ok: ok, detail: ok ? "ok" : detail)
    }

    private func failure(_ id: String, _ detail: String) -> CaseOutcome {
        CaseOutcome(id: id, ok: false, detail: detail)
    }

    /// Canonical expected values copied from test/e2e/cases.json.
    private func expect(_ id: String) -> String {
        switch id {
        case "E2E-04": return "联系 138****5678 或 139****1111"
        case "E2E-05": return "身份证 110105********123X 已验证"
        case "E2E-06": return "邮箱 a****@example.com 收到"
        case "E2E-07": return "卡号 621700********90123 支付"
        case "E2E-08": return "来自 ***.***.*.*** 的请求"
        case "E2E-09": return "电话138****5678 邮箱a****@b.com"
        case "E2E-10": return "hello world"
        case "E2E-11": return "前缀🙂 联系138****5678 后缀"
        case "E2E-12": return "电话138****5678 邮箱a****@b.com 来自192.168.1.100"
        case "E2E-17": return "138****5678\u{001f}a****@b.com\u{001f}hello"
        case "E2E-18": return ""
        default: return ""
        }
    }
}
