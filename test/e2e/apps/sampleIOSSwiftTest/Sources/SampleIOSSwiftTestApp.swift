//
// SampleIOSSwiftTestApp.swift — cell P4 (ios-arm64, device + simulator).
//
// Consumer E2E over the published C ABI: the app links the kyart-restored
// vendor slice (../../vendor/kylinmask — include/ header via the bridging
// header, lib/ios-arm64/libkylinmask.a via LIBRARY_SEARCH_PATHS) and compares
// against the fixed goldens of the shared case set (../../cases/v1.json,
// referenced directly as a bundle resource by XcodeGen — never copied into
// git). The wrapper sources are not used; the C ABI is the public surface.
//
// No --negative-missing-lib (no library-path override on a statically linked
// mobile app): native_loaded is asserted from a real engine probe and reported
// in env-report.json instead. Result/report payloads go to app Documents
// (or launch-argument overrides, same flags as the desktop CLI contract).
//

import Foundation
import UIKit

// MARK: - errors

enum E2eError: Error, CustomStringConvertible {
    case env(String)

    var description: String {
        switch self {
        case .env(let message): return "environment/setup: \(message)"
        }
    }
}

// MARK: - thin native interop (public C ABI, mirroring the Swift wrapper idioms)

private func lastError() -> String {
    guard let p = kylinmask_last_error() else { return "" }
    return String(cString: p)
}

private func takeAndFree(_ p: UnsafeMutablePointer<CChar>?) -> String {
    guard let p = p else { return "" }
    let s = String(cString: p)
    kylinmask_free_string(p)
    return s
}

/// A default (built-in rules) KylinMask engine over the published C ABI.
final class MaskEngine {
    private let raw: OpaquePointer

    init() throws {
        var err: Int32 = 0
        guard let h = kylinmask_create(nil, 0, &err) else {
            throw E2eError.env("engine create failed (\(err)): \(lastError())")
        }
        raw = h
    }

    deinit { kylinmask_destroy(raw) }

    /// Mask a plain-text string.
    func mask(_ text: String) -> String {
        text.withCString { c in
            takeAndFree(kylinmask_mask_text(raw, c, strlen(c), nil))
        }
    }

    /// mask_text success probe (the masked result is discarded).
    func maskSucceeded(_ text: String) -> Bool {
        text.withCString { c in
            kylinmask_mask_text(raw, c, strlen(c), nil) != nil
        }
    }

    /// Structured (key-based) masking; a default engine fails with the C
    /// error code (documented: 5 = KYLINMASK_ERR_UNSUPPORTED).
    func maskJSONCode(_ json: String) -> (ok: Bool, code: Int32) {
        var err: Int32 = 0
        let out = json.withCString { c in
            kylinmask_mask_json(raw, c, strlen(c), &err)
        }
        if let o = out {
            _ = takeAndFree(o)
            return (true, err)
        }
        return (false, err)
    }

    /// Mask a batch of strings in one FFI round-trip.
    func maskBatch(_ texts: [String]) -> [String] {
        // Stable, owned C-string copies so the pointers outlive the batch call.
        let cstrs = texts.map { $0.withCString { strdup($0)! } }
        defer { cstrs.forEach { free($0) } }
        var ptrs: [UnsafePointer<CChar>?] = cstrs.map { UnsafePointer($0) }
        var arr = kylinmask_mask_batch(raw, &ptrs, nil, texts.count, nil)
        var result: [String] = []
        for i in 0..<Int(arr.len) {
            if let p = arr.data?[i] { result.append(String(cString: p)) } else { result.append("") }
        }
        kylinmask_free_string_array(&arr)
        return result
    }
}

// MARK: - case runner (same contract as every E2E app)

struct CaseOutcome {
    let id: String
    let ok: Bool
    let errorCode: Int32
    let value: String
}

enum E2eRunner {
    static let sdkVersion = "v0.1.0-rc4"

    static func run(casesData: Data)
        throws -> (results: [[String: Any]], report: [String: Any], summary: String) {
        let root = try JSONSerialization.jsonObject(with: casesData, options: [])
        guard let dict = root as? [String: Any],
              let cases = dict["cases"] as? [[String: Any]] else {
            throw E2eError.env("cases payload malformed")
        }
        guard dict["batch_separator"] as? String ?? "US" == "US" else {
            throw E2eError.env("unsupported batch_separator")
        }
        let separator = "\u{1F}"

        // Native-load assertion from the binding itself, never assumed.
        var nativeLoaded = false
        var resolvedVersion = ""
        do {
            let probe = try MaskEngine()
            resolvedVersion = String(cString: kylinmask_version())
            if probe.maskSucceeded("13812345678") { nativeLoaded = true }
        } catch { nativeLoaded = false }

        var outcomes: [CaseOutcome] = []
        if nativeLoaded {
            for caseDict in cases {
                // The same shared file carries C01..C06 (default) and C08
                // (negative-missing-lib) — only the default-mode cases run here.
                guard (caseDict["mode"] as? String ?? "default") == "default" else { continue }
                outcomes.append(try dispatch(caseDict, separator: separator))
            }
        }
        outcomes.sort { $0.id < $1.id }

        let results = outcomes.map { o -> [String: Any] in
            ["case_id": o.id, "ok": o.ok, "error_code": Int(o.errorCode), "value": o.value]
        }
        let report: [String: Any] = [
            "product": "kylinmask",
            "sdk_version": sdkVersion,
            "resolved_version": resolvedVersion,
            "platform": "ios-arm64",
            "language": "swift",
            "binding": "c-abi (bridging header, static lib)",
            "native_loaded": nativeLoaded,
            "device": NSNull(),
            "runner": "instrumented",
        ]
        let failed = outcomes.filter { !$0.ok }.count
        let summary = nativeLoaded
            ? "\(outcomes.count) case(s): \(outcomes.count - failed) ok, \(failed) failed"
            : "native library not loaded (environment failure)"
        return (results, report, summary)
    }

    private static func dispatch(_ c: [String: Any], separator: String) throws -> CaseOutcome {
        guard let id = c["id"] as? String,
              let expected = c["expected"] as? [String: Any],
              let expValue = expected["value"] as? String,
              let expCode = expected["error_code"] as? Int else {
            throw E2eError.env("case malformed (missing id/expected)")
        }
        switch id {
        case "C01": return c01(expValue, expCode)
        case "C02", "C03": return try maskCase(c, id: id, expValue: expValue, expCode: expCode)
        case "C04": return try c04(c, expValue: expValue, expCode: expCode, separator: separator)
        case "C05": return try c05(c, expValue: expValue, expCode: expCode)
        case "C06": return try c06(c, expValue: expValue, expCode: expCode)
        default: throw E2eError.env("case \(id) not implemented by this app")
        }
    }

    private static func c01(_ expValue: String, _ expCode: Int) -> CaseOutcome {
        var err: Int32 = 0
        guard let h = kylinmask_create(nil, 0, &err) else {
            return CaseOutcome(id: "C01", ok: false, errorCode: err, value: "")
        }
        defer { kylinmask_destroy(h) }
        let version = String(cString: kylinmask_version())
        let lastErrorEmpty = lastError().isEmpty
        let ok = err == Int32(expCode) && lastErrorEmpty && version == expValue
        return CaseOutcome(id: "C01", ok: ok, errorCode: err, value: version)
    }

    private static func maskCase(_ c: [String: Any], id: String, expValue: String,
                                 expCode: Int) throws -> CaseOutcome {
        guard let input = c["input"] as? String else {
            throw E2eError.env("case \(id): missing string input")
        }
        let engine = try MaskEngine()
        let out = engine.mask(input)
        return CaseOutcome(id: id, ok: out == expValue && expCode == 0, errorCode: 0, value: out)
    }

    private static func c04(_ c: [String: Any], expValue: String, expCode: Int,
                            separator: String) throws -> CaseOutcome {
        guard let inputs = c["input"] as? [String] else {
            throw E2eError.env("C04: missing input array")
        }
        let engine = try MaskEngine()
        let joined = engine.maskBatch(inputs).joined(separator: separator)
        return CaseOutcome(id: "C04", ok: joined == expValue && expCode == 0,
                           errorCode: 0, value: joined)
    }

    private static func c05(_ c: [String: Any], expValue: String, expCode: Int) throws -> CaseOutcome {
        guard let input = c["input"] as? String else {
            throw E2eError.env("C05: missing string input")
        }
        let engine = try MaskEngine()
        let r = engine.maskJSONCode(input)
        if r.ok {
            // A default (non-structured) engine must not support structured
            // masking — unexpected success is a functional failure.
            return CaseOutcome(id: "C05", ok: false, errorCode: r.code,
                               value: "structured mask unexpectedly succeeded")
        }
        // Guards: documented error code, non-empty last error, engine still usable.
        let value = String(r.code)
        let ok = r.code == Int32(expCode) && !lastError().isEmpty
            && engine.maskSucceeded("13812345678") && value == expValue
        return CaseOutcome(id: "C05", ok: ok, errorCode: r.code, value: value)
    }

    private static func c06(_ c: [String: Any], expValue: String, expCode: Int) throws -> CaseOutcome {
        guard let input = c["input"] as? String else {
            throw E2eError.env("C06: missing string input")
        }
        var done = 0
        for _ in 0..<100 {
            guard let engine = try? MaskEngine() else { break }
            if !engine.maskSucceeded(input) { break }
            done += 1
        }
        let value = String(done)
        return CaseOutcome(id: "C06", ok: done == 100 && value == expValue && expCode == 0,
                           errorCode: 0, value: value)
    }
}

// MARK: - run orchestration (paths follow the desktop CLI contract)

enum E2eRun {
    /// Launch-argument overrides mirror the desktop CLI contract:
    /// `--cases <path> --out <result.json> --report <env-report.json>`.
    /// Defaults: cases from the bundle, payloads into app Documents.
    static func execute() throws -> String {
        let args = ProcessInfo.processInfo.arguments
        func value(_ flag: String) -> String? {
            guard let i = args.firstIndex(of: flag), i + 1 < args.count else { return nil }
            return args[i + 1]
        }
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let bundleCases = Bundle.main.url(forResource: "v1", withExtension: "json")?.path
        let casesPath = value("--cases") ?? bundleCases
        let outPath = value("--out") ?? docs.appendingPathComponent("result.json").path
        let reportPath = value("--report") ?? docs.appendingPathComponent("env-report.json").path

        guard let casesPath = casesPath,
              let data = FileManager.default.contents(atPath: casesPath) else {
            throw E2eError.env("cases file not readable (\(casesPath ?? "bundle v1.json missing"))")
        }

        let (results, report, summary) = try E2eRunner.run(casesData: data)
        try E2eOutput.write(["results": results], to: outPath)
        try E2eOutput.write(report, to: reportPath)
        return "\(summary)\nresults: \(outPath)\nreport: \(reportPath)"
    }
}

enum E2eOutput {
    static func write(_ payload: [String: Any], to path: String) throws {
        let data = try JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys])
        try data.write(to: URL(fileURLWithPath: path), options: .atomic)
    }
}

// MARK: - UIKit shell (classic lifecycle: no scene manifest in Info.plist)

@main
final class AppDelegate: NSObject, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions:
                         [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        window = UIWindow(frame: UIScreen.main.bounds)
        window?.rootViewController = RunViewController()
        window?.makeKeyAndVisible()
        return true
    }
}

final class RunViewController: UIViewController {
    private let status = UITextView()

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        title = "KylinMask E2E (Swift)"

        status.isEditable = false
        status.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
        status.translatesAutoresizingMaskIntoConstraints = false
        let button = UIButton(type: .system)
        button.setTitle("Run all cases", for: .normal)
        button.translatesAutoresizingMaskIntoConstraints = false
        button.addTarget(self, action: #selector(runAll), for: .touchUpInside)
        view.addSubview(button)
        view.addSubview(status)
        NSLayoutConstraint.activate([
            button.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 16),
            button.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            status.topAnchor.constraint(equalTo: button.bottomAnchor, constant: 16),
            status.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 16),
            status.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -16),
            status.bottomAnchor.constraint(equalTo: view.bottomAnchor, constant: -16),
        ])
    }

    @objc private func runAll() {
        do {
            status.text = try E2eRun.execute()
        } catch {
            status.text = "ENVIRONMENT FAILURE: \(error)"
        }
    }
}
