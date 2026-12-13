"""Unit tests for the shared build/test environment (TODO-016).

Regression guard: ``scripts/local.py::lib_env()`` must expose the staged native
slice as a *link-time* search path. The Swift package is deliberately thin — it
carries no core and declares only ``.linkedLibrary("kylinmask")`` — so ``ld``
cannot resolve ``-lkylinmask`` without ``LIBRARY_PATH``; a cold
``wrappers/swift/.build`` relinks and fails. Runtime module resolution stays
package-relative, so the runtime locators must remain stripped.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import local  # noqa: E402
import module_contract as mc  # noqa: E402


class LibEnvTests(unittest.TestCase):
    def test_posix_env_exposes_the_staged_slice_as_a_link_time_path(self):
        with mock.patch.object(local.sys, "platform", "darwin"):
            env = local.lib_env()
        self.assertEqual(env["LIBRARY_PATH"].split(os.pathsep)[0],
                         str(local.PACKAGES / "lib"))

    def test_inherited_library_path_is_prepended_not_replaced(self):
        with mock.patch.dict(os.environ, {"LIBRARY_PATH": "/caller/slice"},
                             clear=False):
            with mock.patch.object(local.sys, "platform", "linux"):
                env = local.lib_env()
        self.assertEqual(
            env["LIBRARY_PATH"],
            os.pathsep.join([str(local.PACKAGES / "lib"), "/caller/slice"]))

    def test_windows_env_does_not_inject_the_staged_slice(self):
        # Windows has no linker equivalent for Swift, so the builder must leave
        # LIBRARY_PATH exactly as it found it (an ambient value passes through
        # untouched). Asserting "no key" would instead fail on a developer shell
        # that already exports one, which is not what the fix promises.
        with mock.patch.dict(os.environ, {"LIBRARY_PATH": "/ambient/slice"},
                             clear=False):
            with mock.patch.object(local.sys, "platform", "win32"):
                env = local.lib_env()
        self.assertEqual(env.get("LIBRARY_PATH"), "/ambient/slice")

    def test_runtime_module_locators_stay_stripped(self):
        injected = {key: "/injected" for key in mc.MODULE_LOCATION_VARS}
        with mock.patch.dict(os.environ, injected, clear=False):
            with mock.patch.object(local.sys, "platform", "darwin"):
                env = local.lib_env()
        for key in mc.MODULE_LOCATION_VARS:
            self.assertNotIn(key, env)


if __name__ == "__main__":
    unittest.main()
