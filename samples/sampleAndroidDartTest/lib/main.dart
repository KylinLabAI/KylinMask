import 'package:flutter/material.dart';

import 'e2e_cases.dart';

/// Minimal Flutter shell: runs the E2E case set and renders PASS/FAIL/SKIP.
Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const SampleApp());
}

class SampleApp extends StatefulWidget {
  const SampleApp({super.key});

  @override
  State<SampleApp> createState() => _SampleAppState();
}

class _SampleAppState extends State<SampleApp> {
  List<CaseResult> _rows = const [];
  bool _running = false;

  Future<void> _run() async {
    setState(() => _running = true);
    final cases = await E2ECases.fromBundle();
    final rows = cases.runAll();
    setState(() {
      _rows = rows;
      _running = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'KylinMask Dart sample',
      home: Scaffold(
        appBar: AppBar(title: const Text('KylinMask Dart sample')),
        body: Column(
          children: [
            Padding(
              padding: const EdgeInsets.all(16),
              child: ElevatedButton(
                onPressed: _running ? null : _run,
                child: Text(_running ? 'Running…' : 'Run self-test'),
              ),
            ),
            Expanded(
              child: ListView.builder(
                itemCount: _rows.length,
                itemBuilder: (context, i) {
                  final row = _rows[i];
                  return ListTile(
                    dense: true,
                    leading: Text(row.id),
                    title: Text(row.skipped
                        ? 'SKIP'
                        : (row.ok ? 'PASS' : 'FAIL')),
                    subtitle: Text(row.detail),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}
