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
import subprocess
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


class SourceTagContractTests(unittest.TestCase):
    """TODO-022: the SOURCE tag is the bare version (publish contract §13).

    The KylinArtifacts store tag `<product>-v<version>` is a different tag set
    (created by `kyart publish`); a source-repo run must use the bare annotated
    `v<version>` tag and fail closed on anything else.
    """

    @staticmethod
    def _completed(cmd, stdout="", returncode=0):
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")

    def _git_tag_kinds(self, kinds):
        def fake_run(cmd, **kwargs):
            self.assertNotIn("check_output", kwargs)
            self.assertEqual(cmd[:1], ["git"])
            self.assertIn("cat-file", cmd)
            self.assertEqual(cmd[cmd.index("cat-file") + 1], "-t")
            tag = cmd[-1]
            kind = kinds.get(tag, "")
            return self._completed(cmd, (kind + "\n") if kind else "", 0 if kind else 128)
        return fake_run

    def test_resolve_version_accepts_bare_source_tags_only(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(build_script.resolve_version("v0.1.11"), "v0.1.11")
            self.assertEqual(build_script.resolve_version("v0.1.11-rc1"), "v0.1.11-rc1")
            self.assertEqual(build_script.resolve_version("v1.2.3"), "v1.2.3")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit):
                build_script.resolve_version("kylinmask-v0.1.11")
        self.assertIn("no product prefix", stderr.getvalue())

    def test_read_git_version_tag_uses_newest_bare_v_tag(self):
        seen = []

        def fake_run(cmd, **kwargs):
            seen.append(cmd)
            return self._completed(cmd, "v0.1.11\nv0.1.10\nv0.1.0-rc4\n")

        out = io.StringIO()
        with mock.patch.object(build_script.shutil, "which", return_value="/usr/bin/git"), \
                mock.patch.object(build_script.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stdout(out):
            self.assertEqual(build_script.read_git_version_tag(), "v0.1.11")
        self.assertEqual(seen[0][-2:], ["v*", "--sort=-v:refname"])
        self.assertNotIn("kylinmask-v*", seen[0])

        # A checkout that only carries legacy product-prefixed tags yields nothing:
        # the fallback never reads `<product>-v*` as a source tag.
        with mock.patch.object(build_script.shutil, "which", return_value="/usr/bin/git"), \
                mock.patch.object(build_script.subprocess, "run",
                                  side_effect=lambda cmd, **kw: self._completed(cmd, "")), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(build_script.read_git_version_tag(), "")

    def test_read_release_notes_prefers_bare_annotated_tag(self):
        probed = []

        def fake_run(cmd, **kwargs):
            if "cat-file" in cmd:
                tag = cmd[-1]
                probed.append(tag)
                kind = "tag" if tag == "v0.1.11" else ""
                return self._completed(cmd, (kind + "\n") if kind else "", 0 if kind else 128)
            self.assertEqual(cmd[:3], ["git", "-C", cmd[2]])
            self.assertIn("--format=%(contents)", cmd)
            self.assertEqual(cmd[-1], "v0.1.11")
            return self._completed(cmd, "Bilingual release note\n")

        with mock.patch.object(build_script.shutil, "which", return_value="/usr/bin/git"), \
                mock.patch.object(build_script.subprocess, "run", side_effect=fake_run):
            text, source = build_script.read_release_notes("v0.1.11")
        self.assertEqual(text, "Bilingual release note")
        self.assertEqual(source, "annotated tag message of v0.1.11")
        self.assertEqual(probed[0], "v0.1.11")

    def test_read_release_notes_falls_back_to_legacy_product_tag_read_only(self):
        def fake_run(cmd, **kwargs):
            if "cat-file" in cmd:
                # bare v0.1.10 is a lightweight tag; the historical prefixed tag is annotated
                kind = "tag" if cmd[-1] == "kylinmask-v0.1.10" else "commit"
                return self._completed(cmd, kind + "\n")
            self.assertEqual(cmd[-1], "kylinmask-v0.1.10")
            return self._completed(cmd, "Legacy note\n")

        with mock.patch.object(build_script.shutil, "which", return_value="/usr/bin/git"), \
                mock.patch.object(build_script.subprocess, "run", side_effect=fake_run):
            text, source = build_script.read_release_notes("v0.1.10")
        self.assertEqual(text, "Legacy note")
        self.assertEqual(source, "annotated tag message of kylinmask-v0.1.10")

    def _run_gate(self, kinds, version="v0.1.11", release_type="official"):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(build_script.shutil, "which", return_value="/usr/bin/git"), \
                mock.patch.object(build_script.subprocess, "run", side_effect=self._git_tag_kinds(kinds)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            build_script.check_source_tag_gate(version, release_type)
        return out.getvalue(), err.getvalue()

    def test_source_tag_gate_accepts_annotated_bare_tag(self):
        out, _ = self._run_gate({"v0.1.11": "tag"})
        self.assertIn("tag: v0.1.11 (annotated, official source tag)", out)

    def test_source_tag_gate_fails_closed_when_bare_tag_missing(self):
        with self.assertRaises(SystemExit) as caught:
            self._run_gate({})
        self.assertNotEqual(caught.exception.code, 0)
        stderr = io.StringIO()
        with mock.patch.object(build_script.shutil, "which", return_value="/usr/bin/git"), \
                mock.patch.object(build_script.subprocess, "run", side_effect=self._git_tag_kinds({})), \
                contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit):
                build_script.check_source_tag_gate("v0.1.11", "official")
        self.assertIn("ANNOTATED source tag v0.1.11", stderr.getvalue())
        self.assertIn("git tag -a v0.1.11", stderr.getvalue())

    def test_source_tag_gate_rejects_lightweight_bare_tag(self):
        with self.assertRaises(SystemExit):
            self._run_gate({"v0.1.11": "commit"})

    def test_source_tag_gate_rejects_product_prefixed_twin(self):
        stderr = io.StringIO()
        with mock.patch.object(build_script.shutil, "which", return_value="/usr/bin/git"), \
                mock.patch.object(build_script.subprocess, "run",
                                  side_effect=self._git_tag_kinds({"v0.1.11": "tag",
                                                                    "kylinmask-v0.1.11": "tag"})), \
                contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit):
                build_script.check_source_tag_gate("v0.1.11", "official")
        self.assertIn("kylinmask-v0.1.11", stderr.getvalue())
        self.assertIn("not a source tag", stderr.getvalue())

    def test_source_tag_gate_warns_but_proceeds_for_pre_release(self):
        out, _ = self._run_gate({}, version="v0.1.11-rc1", release_type="non-official")
        self.assertIn("WARNING: annotated tag v0.1.11-rc1 not found", out)

    def test_helper_engines_reject_product_prefixed_version(self):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        local = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "local.py"),
             "package", "--version", "kylinmask-v0.1.11"],
            capture_output=True, text=True, env=env, cwd=ROOT)
        self.assertNotEqual(local.returncode, 0)
        self.assertIn("not a source-tag version", local.stderr)

        bindings = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "package_bindings.py"),
             "--version", "kylinmask-v0.1.11"],
            capture_output=True, text=True, env=env, cwd=ROOT)
        self.assertNotEqual(bindings.returncode, 0)
        self.assertIn("not a source-tag version", bindings.stderr)


if __name__ == "__main__":
    unittest.main()
