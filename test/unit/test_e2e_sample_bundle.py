"""Unit tests for the source-only sample native bundle (scripts/e2e.py).

Script-level coverage of the sample-smoke harness, which must hand a
source-only sample (`dart run`) the core through its app-owned `native/`
directory — the module contract no longer reads loader environment variables
for it:

  - `stage_app_bundle` writes the staged slice under `native/` with the
    per-platform library name;
  - `build_dart` stages that bundle before running the sample, and still
    returns the plain `dart run <sample>/main.dart` command;
  - `run_expect_exit` (E2E-03 "missing core must hard-fail") hides that bundle
    for the run — otherwise the sample would still load it — and restores it
    afterwards.

Run it like the rest of this suite: `python3 test/unit/test_e2e_sample_bundle.py`.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "scripts" / "e2e.py"


def load_harness():
    spec = importlib.util.spec_from_file_location("kylinmask_e2e_harness", HARNESS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StageAppBundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e2e = load_harness()

    def test_stages_the_platform_library_into_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            (stage / "lib").mkdir(parents=True)
            (stage / "lib" / "libkylinmask.dylib").write_bytes(b"core-bytes")
            target = self.e2e.stage_app_bundle(
                Path(tmp) / "sample" / "native", stage, "darwin-arm64")
            self.assertEqual(target, Path(tmp) / "sample" / "native" / "libkylinmask.dylib")
            self.assertEqual(target.read_bytes(), b"core-bytes")

    def test_windows_slice_uses_the_dll_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            (stage / "lib").mkdir(parents=True)
            (stage / "lib" / "kylinmask.dll").write_bytes(b"core-bytes")
            target = self.e2e.stage_app_bundle(
                Path(tmp) / "sample" / "native", stage, "windows-x64")
            self.assertEqual(target.name, "kylinmask.dll")


class BuildDartTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e2e = load_harness()

    def test_build_dart_stages_the_app_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            (stage / "lib").mkdir(parents=True)
            (stage / "lib" / "libkylinmask.dylib").write_bytes(b"core-bytes")
            sample = Path(tmp) / "sampleMacDartTest"
            (sample / ".dart_tool").mkdir(parents=True)
            (sample / ".dart_tool" / "package_config.json").write_text("{}")

            with mock.patch.object(self.e2e, "tool_cmd", lambda *_a: ["dart"]):
                cmd = self.e2e.build_dart("darwin-arm64", sample, stage, True)

            self.assertEqual(cmd, ["dart", "run", sample / "main.dart"])
            self.assertEqual(
                (sample / "native" / "libkylinmask.dylib").read_bytes(), b"core-bytes")


class ExpectExitHidesBundleTest(unittest.TestCase):
    """E2E-03 must fail the load even when the app owns a bundled slice."""

    @classmethod
    def setUpClass(cls):
        cls.e2e = load_harness()

    def _probe(self, bundle: Path) -> list:
        return [sys.executable, "-c",
                "import os, sys; "
                f"sys.exit(2 if not os.path.isdir({str(bundle)!r}) else 0)"]

    def _tree(self, tmp: Path) -> tuple:
        stage = tmp / "stage"
        (stage / "lib").mkdir(parents=True)
        (stage / "lib" / "libkylinmask.dylib").write_bytes(b"core-bytes")
        sample = tmp / "sample"
        bundle = sample / "native"
        bundle.mkdir(parents=True)
        (bundle / "libkylinmask.dylib").write_bytes(b"core-bytes")
        return stage, sample, bundle

    def test_bundle_is_hidden_for_the_run_and_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, sample, bundle = self._tree(Path(tmp))
            fails = self.e2e.run_expect_exit(
                self._probe(bundle), {}, stage, 2, hide=[bundle], guard_root=tmp)

            self.assertEqual(fails, [])
            self.assertTrue(bundle.is_dir(), "the bundle must be restored after the run")
            self.assertTrue((bundle / "libkylinmask.dylib").is_file())
            self.assertFalse((sample / "native.e2e-hidden").exists())

    def test_both_app_root_candidates_are_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, sample, bundle = self._tree(Path(tmp))
            sibling = sample.parent / "lib" / "darwin-arm64"
            sibling.mkdir(parents=True)
            (sibling / "libkylinmask.dylib").write_bytes(b"core-bytes")

            hidden = self.e2e.app_root_bundles(sample, "darwin-arm64")
            self.assertEqual(hidden, [bundle, sibling])

            paths = [str(p) for p in hidden]
            probe = [sys.executable, "-c",
                     "import os, sys; "
                     f"sys.exit(0 if any(os.path.isdir(p) for p in {paths!r}) else 2)"]
            fails = self.e2e.run_expect_exit(
                probe, {}, stage, 2, hide=hidden, guard_root=tmp)

            self.assertEqual(fails, [])
            self.assertTrue(bundle.is_dir() and sibling.is_dir())

    def test_paths_outside_the_guard_root_are_never_parked(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, sample, bundle = self._tree(Path(tmp))
            fails = self.e2e.run_expect_exit(
                self._probe(bundle), {}, stage, 2, hide=[bundle])

            # The default guard is the repo's samples/ tree, so a temp-dir
            # bundle stays visible and the sample does not hard-fail.
            self.assertTrue(fails)
            self.assertTrue(bundle.is_dir())

    def test_bundle_is_restored_when_the_run_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, sample, bundle = self._tree(Path(tmp))
            with mock.patch.object(self.e2e, "invoke", side_effect=RuntimeError("boom")):
                with self.assertRaises(RuntimeError):
                    self.e2e.run_expect_exit(
                        ["true"], {}, stage, 2, hide=[bundle], guard_root=tmp)

            self.assertTrue(bundle.is_dir())
            self.assertFalse((sample / "native.e2e-hidden").exists())

    def test_visible_bundle_would_not_be_mistaken_for_a_hard_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage, _sample, bundle = self._tree(Path(tmp))
            fails = self.e2e.run_expect_exit(
                [sys.executable, "-c", "import sys; sys.exit(0)"], {}, stage, 2,
                guard_root=tmp)

            self.assertTrue(fails)
            self.assertIn("expected 2", fails[0])

    @unittest.skipIf(os.name == "nt", "a directory mode does not gate rename on Windows")
    def test_a_failed_park_rolls_back_the_one_already_parked(self):
        """The second candidate refusing to move must not strand the first."""
        with tempfile.TemporaryDirectory() as tmp:
            stage, _sample, bundle = self._tree(Path(tmp))
            blocked = Path(tmp) / "blocked"
            (blocked / "native").mkdir(parents=True)
            blocked.chmod(0o555)  # rename inside a read-only dir raises
            try:
                with self.assertRaises(PermissionError):
                    self.e2e.run_expect_exit(
                        ["true"], {}, stage, 2,
                        hide=[bundle, blocked / "native"], guard_root=tmp)
            finally:
                blocked.chmod(0o755)

            self.assertTrue(bundle.is_dir(), "an already-parked bundle must be restored")
            self.assertFalse((bundle.parent / "native.e2e-hidden").exists())


if __name__ == "__main__":
    unittest.main()
