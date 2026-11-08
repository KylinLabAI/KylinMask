import XCTest

/// XCTest driver over the same case engine the SwiftUI screen uses.
///
/// One manifest case that fails produces exactly one `XCTAssertTrue` failure
/// whose message starts with the case id, so scripts/e2e.py can map simulator
/// output back to test/e2e/cases.json.
final class E2ECasesTests: XCTestCase {
    private var nightlyEnabled: Bool {
        ProcessInfo.processInfo.environment["KYLINMASK_E2E_NIGHTLY"] == "1"
    }

    func testFastProfileCoversEveryFastManifestCase() {
        let outcomes = E2ECases().runAll(nightly: false)
        XCTAssertEqual(outcomes.map(\.id), E2ECases.allIDs,
                       "case list/order must match test/e2e/cases.json")
        for outcome in outcomes where !outcome.skipped {
            XCTAssertTrue(outcome.ok, "\(outcome.id) \(outcome.detail)")
        }
    }

    func testNightlyProfileOnlyWhenEnabled() throws {
        guard nightlyEnabled else {
            throw XCTSkip("set KYLINMASK_E2E_NIGHTLY=1 to run nightly cases")
        }
        for id in E2ECases.nightlyIDs.sorted() {
            let outcome = E2ECases().run(id, nightly: true)
            XCTAssertFalse(outcome.skipped, "\(id) must not be skipped in nightly mode")
            XCTAssertTrue(outcome.ok, "\(id) \(outcome.detail)")
        }
    }
}
