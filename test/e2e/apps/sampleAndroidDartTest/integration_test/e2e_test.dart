// Integration test driver for the consumer E2E cell L4 (android-arm64, Dart).
//
// Runs the shared C01–C06 case engine from lib/main.dart on-device, prints the
// canonical result payload + environment report between markers (collected
// from the `flutter test` log), drops the same bytes into the app-private
// temp dir, and fails the test when any case mismatches its golden literal —
// so the `flutter test` exit code carries the pass/fail verdict.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import 'package:sample_android_dart_test/main.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('kylinmask consumer E2E cases C01–C06', (WidgetTester tester) async {
    final List<CaseOutcome> outcomes = runAllCases();
    final String resultsJson = canonicalResultsJson(outcomes);
    final String report = reportJson(outcomes); // device: null (no plugin dependency)

    // Print with markers so scripts/run.py (or a log scraper) can collect the
    // payloads from the `flutter test` output.
    // ignore: avoid_print
    print('E2E_RESULTS_BEGIN');
    // ignore: avoid_print
    print(resultsJson);
    // ignore: avoid_print
    print('E2E_RESULTS_END');
    // ignore: avoid_print
    print('E2E_REPORT_BEGIN');
    // ignore: avoid_print
    print(report);
    // ignore: avoid_print
    print('E2E_REPORT_END');

    // Best-effort file drop in the app-private temp dir (same bytes).
    try {
      final Directory dir = Directory.systemTemp;
      File('${dir.path}${Platform.pathSeparator}kylinmask_e2e_results.json')
          .writeAsStringSync(resultsJson);
      File('${dir.path}${Platform.pathSeparator}kylinmask_e2e_report.json')
          .writeAsStringSync(report);
      // ignore: avoid_print
      print('E2E_FILES_DIR ${dir.path}');
    } catch (_) {
      // The stdout markers above remain the authoritative collection path.
    }

    // Exit/pass semantics: all ok = pass; any mismatch fails the suite (the
    // `flutter test` process exits non-zero = functional/conformance failure).
    for (final CaseOutcome o in outcomes) {
      expect(o.ok, isTrue, reason: '${o.caseId} ${o.detail}');
    }
  });
}
