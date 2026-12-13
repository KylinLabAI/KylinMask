"""Unit tests for the consumer E2E dependency gate (TODO-017).

Script-level coverage of `test/e2e/scripts/run.py`, the consumer E2E runner:

  - the lock-verified readiness decision matrix — ready, missing manifest /
    lock / store entry, wrong version, missing host proof, wrong sha, missing
    slot, missing slot bytes, missing / foreign vendor link, and the legitimate
    hardlink view;
  - the --force-install / --skip-install / default decision rules, and the
    conflicting flag combination that must exit before app selection;
  - the install environment construction: the process-scoped empty credential
    helper by default, absent under the documented opt-out.

Run it like the rest of this suite: `python3 test/unit/test_e2e_dependency_gate.py`.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "test" / "e2e" / "scripts" / "run.py"

HOST = "darwin-x64"
VERSION = "v0.1.0-rc4"
PRODUCT = "kylinmask"
SLOTS = [HOST, "ts-any"]
CORE_SHA = "a" * 64
TS_SHA = "b" * 64


def load_runner():
    spec = importlib.util.spec_from_file_location("kylinmask_e2e_run", RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RUN = load_runner()


class ReadyTree:
    """A temp suite + machine store whose vendor link proves the store entry.

    Mirrors the real layout: `<store>/store/<product>/<version>` with KyArt's
    `.kyart-store.json` slot index, and `test/e2e/vendor/<product>` as a
    directory symlink to it.
    """

    def __init__(self, root):
        self.root = Path(root)
        self.suite = self.root / "suite"
        self.store = self.root / "store-root"
        self.entry = self.store / "store" / PRODUCT / VERSION
        self.suite.mkdir(parents=True)
        self.entry.mkdir(parents=True)
        (self.entry / "include").mkdir()
        (self.entry / "include" / "kylinmask.h").write_text("/* header */\n",
                                                            encoding="utf-8")
        (self.entry / "lib" / HOST).mkdir(parents=True)
        (self.entry / "lib" / HOST / "libkylinmask.dylib").write_text(
            "core\n", encoding="utf-8")
        (self.entry / "ts").mkdir()
        (self.entry / "ts" / "package.json").write_text("{}\n", encoding="utf-8")
        self.write_index({HOST: CORE_SHA, "ts-any": TS_SHA})
        self.write_manifest()
        self.write_lock()
        (self.suite / "vendor").mkdir()
        self.link_path = self.suite / "vendor" / PRODUCT
        os.symlink(self.entry, self.link_path)

    # -- fixtures -------------------------------------------------------- #
    def write_index(self, slots):
        payload = {"slots": {slot: {"sha256": sha} for slot, sha in slots.items()}}
        (self.entry / ".kyart-store.json").write_text(json.dumps(payload),
                                                      encoding="utf-8")

    def write_manifest(self, version=VERSION):
        payload = {"schema_version": "1.0.0", "dependencies": [{
            "product": PRODUCT, "version": version, "languages": ["ts"],
            "link": "vendor/%s" % PRODUCT, "link_mode": "auto"}]}
        (self.suite / "kylinartifacts.json").write_text(json.dumps(payload),
                                                        encoding="utf-8")

    def write_lock(self, version=VERSION, slots=None, sha=CORE_SHA,
                   platforms=True, store_entry=None):
        entry = {"product": PRODUCT, "version": version, "platform": "auto",
                 "link": "vendor/%s" % PRODUCT, "link_mode": "softlink",
                 "store_entry": store_entry or "store/%s/%s" % (PRODUCT, version),
                 "languages": ["ts"], "direct": True}
        if platforms:
            entry["platforms"] = {HOST: {
                "sha256": sha,
                "slots": list(SLOTS) if slots is None else list(slots)}}
        payload = {"schema_version": "2.0.0", "dependencies": [entry]}
        (self.suite / "kylinartifacts.lock").write_text(json.dumps(payload),
                                                        encoding="utf-8")

    # -- helpers --------------------------------------------------------- #
    def readiness(self):
        return RUN.dependency_readiness(self.suite, HOST, self.store)

    def action(self, force_install=False, skip_install=False):
        return RUN.dependency_action(force_install, skip_install,
                                     suite=self.suite, host_platform=HOST,
                                     store=self.store)

    def replace_link_with_copy(self):
        self.link_path.unlink()
        shutil.copytree(self.entry, self.link_path)

    def replace_link_with_hardlinks(self):
        self.link_path.unlink()
        self.link_path.mkdir(parents=True)
        for path in sorted(self.entry.rglob("*")):
            if path.is_dir():
                continue
            mirror = self.link_path / path.relative_to(self.entry)
            mirror.parent.mkdir(parents=True, exist_ok=True)
            os.link(path, mirror)


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tree = ReadyTree(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ready_tree_is_proven_and_skips(self):
        self.assertEqual(self.tree.readiness(), (True, "ready"))

    def test_missing_manifest(self):
        (self.tree.suite / "kylinartifacts.json").unlink()
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("missing or unreadable kylinartifacts.json", reason)

    def test_missing_lock(self):
        (self.tree.suite / "kylinartifacts.lock").unlink()
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("missing or unreadable kylinartifacts.lock", reason)

    def test_missing_store_entry(self):
        shutil.rmtree(self.tree.entry)
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("store entry missing", reason)

    def test_wrong_manifest_version(self):
        self.tree.write_manifest(version="v0.1.0-rc5")
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("manifest pins", reason)

    def test_wrong_store_entry_version(self):
        self.tree.write_lock(store_entry="store/%s/v0.1.0-rc3" % PRODUCT)
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("is not store/<product>/<version>", reason)

    def test_missing_host_proof(self):
        self.tree.write_lock(platforms=False)
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("no proof for %s" % HOST, reason)

    def test_wrong_sha(self):
        self.tree.write_index({HOST: "c" * 64, "ts-any": TS_SHA})
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("store sha256", reason)

    def test_missing_locked_slot_in_index(self):
        self.tree.write_lock(slots=SLOTS + ["python-any"])
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("python-any", reason)

    def test_missing_slot_bytes(self):
        shutil.rmtree(self.tree.entry / "ts")
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("store bytes missing for slot(s) ts-any", reason)

    def test_missing_vendor_link(self):
        self.tree.link_path.unlink()
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("vendor link missing", reason)

    def test_foreign_vendor_link_is_rejected(self):
        self.tree.replace_link_with_copy()
        ready, reason = self.tree.readiness()
        self.assertFalse(ready)
        self.assertIn("does not resolve to", reason)

    def test_hardlink_view_is_proven(self):
        self.tree.replace_link_with_hardlinks()
        self.assertEqual(self.tree.readiness(), (True, "ready"))


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tree = ReadyTree(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ready_tree_default_skips(self):
        self.assertEqual(self.tree.action(), ("skip", "ready"))

    def test_unready_tree_restores(self):
        shutil.rmtree(self.tree.entry)
        action, reason = self.tree.action()
        self.assertEqual(action, "install")
        self.assertIn("store entry missing", reason)

    def test_force_install_restores_a_ready_tree(self):
        action, reason = self.tree.action(force_install=True)
        self.assertEqual(action, "install")
        self.assertIn("--force-install", reason)

    def test_skip_install_never_restores(self):
        shutil.rmtree(self.tree.entry)
        action, reason = self.tree.action(skip_install=True)
        self.assertEqual(action, "skip")
        self.assertIn("--skip-install", reason)


class CliTests(unittest.TestCase):
    def test_conflicting_flags_exit_nonzero_before_app_selection(self):
        with mock.patch.object(RUN, "install_deps",
                               side_effect=AssertionError("install ran")), \
                mock.patch("sys.argv", ["run.py", "--all", "--skip-install",
                                        "--force-install"]):
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                rc = RUN.main()
        self.assertEqual(rc, 2)
        self.assertIn("mutually exclusive", buffer.getvalue())
        self.assertNotIn("==> build", buffer.getvalue())

    def test_ready_run_never_invokes_the_installer(self):
        # Lower-case cell name: the exact-case `--app` lookup has a separate,
        # pre-existing bug (`APPS.get()` returns the class, not its name) that
        # is out of this task's scope.
        with tempfile.TemporaryDirectory() as tmp:
            outputs = [Path(tmp, name) for name in ("results", "reports", "logs")]
            with mock.patch.object(RUN, "install_deps",
                                   side_effect=AssertionError("install ran")), \
                    mock.patch.object(RUN, "dependency_readiness",
                                      return_value=(True, "ready")), \
                    mock.patch.object(RUN, "OUT_RESULTS", outputs[0]), \
                    mock.patch.object(RUN, "OUT_REPORTS", outputs[1]), \
                    mock.patch.object(RUN, "OUT_LOGS", outputs[2]), \
                    mock.patch("sys.argv", ["run.py", "--app", "sampleIOSSwiftTest"]):
                buffer = io.StringIO()
                with redirect_stdout(buffer):
                    rc = RUN.main()
        self.assertEqual(rc, 0)
        self.assertIn("==> deps already satisfy test/e2e/kylinartifacts.lock; "
                      "skip kyart install", buffer.getvalue())


class InstallEnvTests(unittest.TestCase):
    def test_default_env_injects_the_empty_helper(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(RUN.GUI_CRED_OPT_OUT, None)
            env = RUN.install_env()
        self.assertEqual(env["GIT_CONFIG_COUNT"], "1")
        self.assertEqual(env["GIT_CONFIG_KEY_0"], "credential.helper")
        self.assertEqual(env["GIT_CONFIG_VALUE_0"], "")
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")

    def test_opt_out_leaves_the_host_configuration_alone(self):
        with mock.patch.dict(os.environ, {RUN.GUI_CRED_OPT_OUT: "1"}):
            env = RUN.install_env()
        self.assertNotIn("GIT_CONFIG_COUNT", env)
        self.assertNotIn("GIT_CONFIG_KEY_0", env)
        self.assertNotIn("GIT_CONFIG_VALUE_0", env)
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")

    def test_explicit_argument_overrides_the_ambient_opt_out(self):
        with mock.patch.dict(os.environ, {RUN.GUI_CRED_OPT_OUT: "1"}):
            env = RUN.install_env(allow_gui_cred=False)
        self.assertEqual(env["GIT_CONFIG_VALUE_0"], "")

    def test_store_root_honours_the_kyart_override(self):
        with mock.patch.dict(os.environ, {"KYLIN_ARTIFACTS_STORE": "/tmp/ka-store"}):
            self.assertEqual(RUN.kyart_store_root(), Path("/tmp/ka-store"))


if __name__ == "__main__":
    unittest.main()
