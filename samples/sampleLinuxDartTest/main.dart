// sampleLinuxDartTest — thin entry point for the Linux Dart sample.
//
// The platform-neutral case suite (and the `runMain` function it exports) lives
// in ../sampleMacDartTest/main.dart: dart:ffi opens the core from
// the package-relative native/ bundle, so only the file name differs.
import 'dart:io';

import '../sampleMacDartTest/main.dart';

Future<void> main(List<String> argv) async {
  exitCode = await runMain(argv);
}
