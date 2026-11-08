import SwiftUI
import KylinMask

/// Minimal SwiftUI shell: shows the linked core version and runs the full E2E
/// case set on demand, reporting PASS / FAIL / SKIP per case.
struct ContentView: View {
    @State private var rows: [CaseOutcome] = []
    @State private var running = false

    var body: some View {
        NavigationView {
            List(rows, id: \.id) { row in
                HStack {
                    Text(row.id).font(.system(.body, design: .monospaced))
                        .frame(width: 72, alignment: .leading)
                    Text(row.skipped ? "SKIP" : (row.ok ? "PASS" : "FAIL"))
                        .foregroundColor(row.skipped ? .gray : (row.ok ? .green : .red))
                        .frame(width: 48, alignment: .leading)
                    Text(row.detail).font(.footnote).foregroundColor(.secondary)
                }
            }
            .navigationTitle("KylinMask iOS sample")
            .toolbar {
                ToolbarItem(placement: .bottomBar) {
                    Button(running ? "Running…" : "Run self-test") {
                        running = true
                        let nightly = ProcessInfo.processInfo.environment["KYLINMASK_E2E_NIGHTLY"] == "1"
                        DispatchQueue.global(qos: .userInitiated).async {
                            let outcomes = E2ECases().runAll(nightly: nightly)
                            DispatchQueue.main.async {
                                rows = outcomes
                                running = false
                            }
                        }
                    }
                    .disabled(running)
                }
            }
            .overlay(alignment: .top) {
                Text("core: \(kylinMaskVersion())")
                    .font(.caption).foregroundColor(.secondary)
            }
        }
    }
}
