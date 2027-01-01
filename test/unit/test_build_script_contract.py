"""Unit tests for the generated build-script contract (TODO-021).

Regression guard: ``scripts/build.py`` must declare the released generator
contract version (``app-release-build-script-creator/2``) while preserving
KylinMask's command surface, published asset set and repo-owned mobile signing
gate outside the generated block.
"""

from __future__ import annotations

import ast
import contextlib
import io
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build as build_script  # noqa: E402

BUILD_PY = ROOT / "scripts" / "build.py"
EXPECTED_SUBCOMMANDS = ("build", "test", "clean", "package", "publish", "dev")


class BuildScriptContractTests(unittest.TestCase):
    def test_generated_stamp_declares_released_contract_version(self):
        text = BUILD_PY.read_text(encoding="utf-8")
        match = re.search(r'^SKILL_CONTRACT\s*=\s*"([^"]+)"', text, re.M)
        self.assertIsNotNone(match, "scripts/build.py must carry a contract stamp")
        self.assertEqual(match.group(1), "app-release-build-script-creator/2")
        self.assertEqual(build_script.SKILL_CONTRACT, match.group(1))

    def test_command_surface_and_published_asset_set_are_preserved(self):
        tree = ast.parse(BUILD_PY.read_text(encoding="utf-8"))
        main_fn = next(node for node in tree.body
                       if isinstance(node, ast.FunctionDef) and node.name == "main")
        adds = [node.args[0].value for node in ast.walk(main_fn)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_parser"
                and node.args and isinstance(node.args[0], ast.Constant)]
        self.assertEqual(tuple(adds), EXPECTED_SUBCOMMANDS)
        self.assertEqual(build_script.BINDING_LANGS,
                         ("python", "rust", "dart", "node", "js-lite",
                          "java", "kotlin", "go", "swift", "arkts"))
        self.assertEqual(build_script.CHANNELS, ("kylinartifacts", "github-release"))
        self.assertIn("ohos-arm64", build_script.ASSET_NAME_RE.pattern)
        self.assertNotIn("ios-sim-arm64", build_script.ASSET_NAME_RE.pattern)
        self.assertTrue(build_script.SLICE_ASSET_NAME_RE.match(
            "kylinmask-v0.1.9-ios-sim-arm64.slices.tar.gz"))

    def test_repo_owned_signing_gate_fails_closed_on_partial_material(self):
        self.assertEqual(build_script.SIGNED_EXPORT_PLATFORMS, ())
        self.assertEqual(set(build_script.RELEASE_SIGNING_INPUTS),
                         {"android", "ios", "ohos"})
        stderr = io.StringIO()
        with mock.patch.dict(
                os.environ,
                {"ANDROID_KEYSTORE_BASE64": "present-only-one"},
                clear=False):
            with contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit):
                    build_script.prepare_release_signing("v0.1.9", "build")
        self.assertIn("incomplete", stderr.getvalue())
        self.assertIn("ANDROID_KEYSTORE_PASSWORD", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
