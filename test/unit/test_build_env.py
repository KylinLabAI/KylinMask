"""Unit tests for the shared build/test environment (TODO-016).

Regression guard: ``scripts/local.py::lib_env()`` must expose the staged native
slice as a *link-time* search path. The Swift package is deliberately thin — it
carries no core and declares only ``.linkedLibrary("kylinmask")`` — so ``ld``
cannot resolve ``-lkylinmask`` without ``LIBRARY_PATH``; a cold
``wrappers/swift/.build`` relinks and fails. Runtime module resolution stays
package-relative, so the runtime locators must remain stripped.
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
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


class StageModuleBundleTests(unittest.TestCase):
    """The declared core must be staged from the *target* platform's own build.

    Regression (release pipeline #103): ``stage_module_bundle(slug)`` always read
    ``lib_path()`` — the host core — so ``build.py build --platform
    ios-sim-arm64,ios-sim-x64 --allow-cross`` overwrote both freshly
    cross-compiled slices with the host library. ``lipo -create`` then refused
    the pair as "same architecture" (rc=1), and ``ios-arm64`` / ``darwin-x64``
    would have been poisoned the same way on an arm64 runner.
    """

    def _fixture(self, tmp: Path) -> Path:
        """A build tree with one host core and two cross ``.a`` slices."""
        root = tmp / "build"
        host = root / local.HOST_PLATFORM / local.CONFIG / local.lib_filename()
        host.parent.mkdir(parents=True)
        host.write_bytes(b"host-core")
        for slug in ("ios-sim-arm64", "ios-sim-x64"):
            slice_path = self._cross_slice(root, slug)
            slice_path.parent.mkdir(parents=True)
            slice_path.write_bytes(slug.encode())
        return root

    @staticmethod
    def _cross_slice(root: Path, slug: str) -> Path:
        return root / slug / local.CONFIG / "stage" / "lib" / mc.native_file_name("kylinmask", slug)

    def _patched(self, root: Path, build=None):
        """Point local.py at ``root``; wrapper copies are off (no repo writes)."""
        host = root / local.HOST_PLATFORM / local.CONFIG / local.lib_filename()
        patches = [
            mock.patch.object(local, "stage_dir_for",
                              lambda slug: root / slug / local.CONFIG / "stage"),
            mock.patch.object(local, "lib_path", lambda: host),
            # The real stages write into wrappers/*/native; keep the repo clean.
            mock.patch.object(mc, "WRAPPER_NATIVE_DIRS", ()),
            mock.patch.object(local, "build_rust",
                              build or mock.Mock(side_effect=AssertionError(
                                  "an existing slice must not trigger a rebuild"))),
        ]
        return patches

    def test_cross_target_slice_comes_from_its_own_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._fixture(Path(tmp))
            with contextlib.ExitStack() as stack:
                for patch in self._patched(root):
                    stack.enter_context(patch)
                staged = local.stage_module_bundle("ios-sim-arm64")

            target = self._cross_slice(root, "ios-sim-arm64")
            self.assertEqual(staged["modules"]["kylinmask"]["path"], target)
            self.assertEqual(target.read_bytes(), b"ios-sim-arm64",
                             "the cross slice must keep its own bytes")
            # The pair the release lipo's together must stay distinct.
            self.assertNotEqual(target.read_bytes(),
                                self._cross_slice(root, "ios-sim-x64").read_bytes())

    def test_cross_target_does_not_touch_the_wrapper_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._fixture(Path(tmp))
            seen = []
            real = mc.stage_modules

            def spy(root_dir, slug, core_lib, stage_wrappers=True):
                seen.append((slug, stage_wrappers))
                return real(root_dir, slug, core_lib, stage_wrappers=stage_wrappers)

            with contextlib.ExitStack() as stack:
                for patch in self._patched(root):
                    stack.enter_context(patch)
                stack.enter_context(mock.patch.object(mc, "stage_modules", spy))
                local.stage_module_bundle("ios-sim-arm64")

            self.assertEqual(seen, [("ios-sim-arm64", False)],
                             "wrapper copies are host artefacts")

    def test_host_target_keeps_the_host_source_and_wrapper_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._fixture(Path(tmp))
            seen = []
            real = mc.stage_modules

            def spy(root_dir, slug, core_lib, stage_wrappers=True):
                seen.append((slug, core_lib, stage_wrappers))
                return real(root_dir, slug, core_lib, stage_wrappers=stage_wrappers)

            with contextlib.ExitStack() as stack:
                for patch in self._patched(root):
                    stack.enter_context(patch)
                stack.enter_context(mock.patch.object(mc, "stage_modules", spy))
                staged = local.stage_module_bundle()

            host = root / local.HOST_PLATFORM / local.CONFIG / local.lib_filename()
            self.assertEqual(seen, [(local.HOST_PLATFORM, host, True)],
                             "host behaviour must stay byte-identical to before")
            self.assertEqual(staged["modules"]["kylinmask"]["path"],
                             self._cross_slice(root, local.HOST_PLATFORM))

    def test_missing_cross_slice_builds_that_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._fixture(Path(tmp))
            target = self._cross_slice(root, "ios-arm64")
            target.parent.mkdir(parents=True)
            built = []

            def fake_build(slug=None):
                built.append(slug)
                target.write_bytes(b"ios-arm64")

            with contextlib.ExitStack() as stack:
                for patch in self._patched(root, build=mock.Mock(side_effect=fake_build)):
                    stack.enter_context(patch)
                local.stage_module_bundle("ios-arm64")

            self.assertEqual(built, ["ios-arm64"],
                             "the missing slice's own platform must be built")
            self.assertEqual(target.read_bytes(), b"ios-arm64")

    def test_an_unbuildable_target_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._fixture(Path(tmp))
            with contextlib.ExitStack() as stack:
                for patch in self._patched(root, build=mock.Mock()):
                    stack.enter_context(patch)
                with self.assertRaises(FileNotFoundError) as caught:
                    local.stage_module_bundle("ios-arm64")

            self.assertIn("ios-arm64", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
