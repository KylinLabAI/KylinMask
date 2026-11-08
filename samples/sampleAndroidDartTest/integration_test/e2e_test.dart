import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import 'package:sample_android_dart_test/e2e_cases.dart';

/// Integration test driver over the same case engine the Flutter screen uses.
/// A failing manifest case produces one failure message prefixed with its id,
/// so scripts/e2e.py can map the run output back to test/e2e/cases.json.
void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('fast profile covers the Dart-observable manifest cases', (tester) async {
    final cases = await E2ECases.fromBundle();
    final outcomes = cases.runAll();
    expect(outcomes.map((o) => o.id).toList(), E2ECases.allIds);
    for (final outcome in outcomes) {
      if (outcome.skipped) continue;
      if (!outcome.ok) fail('${outcome.id} ${outcome.detail}');
    }
  });

  testWidgets('nightly profile when requested', (tester) async {
    final nightly = const String.fromEnvironment('KYLINMASK_E2E_NIGHTLY') == '1';
    if (!nightly) return;
    final cases = await E2ECases.fromBundle();
    for (final id in E2ECases.nightlyIds) {
      final outcome = cases.run(id, nightly: true);
      if (!outcome.ok || outcome.skipped) fail('$id ${outcome.detail}');
    }
  });
}
