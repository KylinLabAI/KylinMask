"""Unit tests for the single consumer-side module contract (TODO-015)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import module_contract as mc  # noqa: E402

FORBIDDEN_DIRS = ("/usr/lib", "/usr/local/lib", "System32",
                  "/System/Library/Frameworks")
MODULE_VARS = mc.MODULE_LOCATION_VARS

SOURCE_EXTENSIONS = {".py", ".mjs", ".rs", ".dart", ".java", ".kt", ".swift",
                     ".gyp", ".kts"}


def source_files():
    roots = [
        ROOT / "scripts",
        ROOT / "wrappers",
        ROOT / "samples",
        ROOT / "test" / "e2e" / "scripts",
        ROOT / "test" / "tools",
    ]
    for base in roots:
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix not in SOURCE_EXTENSIONS:
                continue
            # The helper owns the canonical list of forbidden variables.
            if path == mc.CONTRACT_PATH or path.name == "module_contract.py":
                continue
            # Generated caches are not source.
            if any(part in {"node_modules", ".dart_tool", "build", ".build"}
                   for part in path.parts):
                continue
            yield path


class ModuleContractTests(unittest.TestCase):
    def test_contract_lists_every_module_with_all_fields(self):
        contract = mc.load_contract()
        ids = [item["module_id"] for item in contract["modules"]]
        self.assertEqual(ids, ["kylinmask"])
        for item in contract["modules"]:
            for field in mc.REQUIRED_FIELDS:
                self.assertTrue(item.get(field), "%s lacks %s" % (item["module_id"], field))
            self.assertTrue(item["platform_slices"])
            self.assertIn("build/<platform>", item["build_stage_path"]["unix"])

    def test_no_field_points_to_a_system_library_directory(self):
        text = mc.CONTRACT_PATH.read_text(encoding="utf-8")
        for forbidden in FORBIDDEN_DIRS:
            self.assertNotIn(forbidden, text)

    def test_native_file_names_cover_every_platform_slice(self):
        slug = "windows-x64"
        self.assertEqual(mc.native_file_name("kylinmask", slug), "kylinmask.dll")
        self.assertEqual(mc.native_file_name("kylinmask", "linux-x64"), "libkylinmask.so")
        self.assertEqual(mc.native_file_name("kylinmask", "darwin-arm64"),
                         "libkylinmask.dylib")

    def test_stage_modules_copies_the_declared_core(self):
        with tempfile.TemporaryDirectory(prefix="kylinmask-module-test-") as temp:
            temp_root = Path(temp)
            source = temp_root / "source" / "libkylinmask.so"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"native-bytes")
            staged = mc.stage_modules(temp_root / "build" / "stage", "linux-x64",
                                      source, stage_wrappers=False)
            item = staged["modules"]["kylinmask"]
            self.assertTrue(item["path"].is_file())
            self.assertEqual(item["path"].read_bytes(), b"native-bytes")
            self.assertEqual(item["sha256"], mc.sha256_file(source))
            self.assertEqual(staged["bundle_dir"], temp_root / "build" / "stage" / "lib")
            self.assertEqual(staged["wrapper_targets"], [])

    def test_windows_stage_includes_the_import_library(self):
        with tempfile.TemporaryDirectory(prefix="kylinmask-module-test-") as temp:
            temp_root = Path(temp)
            source = temp_root / "source" / "kylinmask.dll"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"dll")
            implib = source.with_name("kylinmask.dll.lib")
            implib.write_bytes(b"implib")
            staged = mc.stage_modules(temp_root / "bundle", "windows-x64",
                                      source, stage_wrappers=False)
            item = staged["modules"]["kylinmask"]
            self.assertEqual(len(item["auxiliaries"]), 1)
            self.assertEqual(item["auxiliaries"][0].read_bytes(), b"implib")
            self.assertTrue((staged["bundle_dir"] / "kylinmask.dll.lib").is_file())

    def test_missing_required_module_is_actionable(self):
        with tempfile.TemporaryDirectory(prefix="kylinmask-module-test-") as temp:
            missing = Path(temp) / "absent" / "libkylinmask.so"
            with self.assertRaises(FileNotFoundError) as caught:
                mc.stage_modules(Path(temp) / "bundle", "linux-x64", missing,
                                 stage_wrappers=False)
            self.assertIn("kylinmask_unavailable", str(caught.exception))
            self.assertIn("scripts/build.py build", str(caught.exception))

    def test_clean_env_removes_every_module_location_variable(self):
        base = {key: "/injected" for key in MODULE_VARS}
        base["KYLINMASK_JNA_JAR"] = "/allowed-tool-locator"
        clean = mc.clean_env(base)
        for key in MODULE_VARS:
            self.assertNotIn(key, clean)
        self.assertEqual(clean["KYLINMASK_JNA_JAR"], "/allowed-tool-locator")

    def test_sources_do_not_read_or_set_module_location_variables(self):
        offenders = []
        for path in source_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            for key in MODULE_VARS:
                if key in text:
                    offenders.append("%s mentions %s" % (path.relative_to(ROOT), key))
        self.assertEqual(offenders, [], "\n".join(offenders))

    def test_ci_workflows_do_not_set_module_location_variables(self):
        offenders = []
        for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            text = path.read_text(encoding="utf-8", errors="ignore")
            for key in MODULE_VARS:
                if key in text:
                    offenders.append("%s mentions %s" % (path.name, key))
        self.assertEqual(offenders, [], "\n".join(offenders))


    def test_node_binding_stages_windows_core_beside_the_addon(self):
        text = (ROOT / "wrappers" / "node" / "binding.gyp").read_text(encoding="utf-8")
        # node-gyp's delay-load hook only intercepts the host executable; the
        # core DLL must stay a normal app-local dependency beside the addon.
        self.assertNotIn("DelayLoadDLLs", text)
        self.assertIn('"target_name": "stage_native_core"', text)
        self.assertIn('"destination": "<(module_root_dir)/build/Release"', text)
        self.assertIn('"files": ["<(module_root_dir)/native/kylinmask.dll"]', text)


    def test_node_rpath_token_survives_gyp_shell_expansion(self):
        text = (ROOT / "wrappers" / "node" / "binding.gyp").read_text(encoding="utf-8")
        self.assertIn("String.fromCharCode(36)+'ORIGIN'", text)
        self.assertNotIn("'$ORIGIN'", text)
        self.assertIn("token+'/../../native'", text)
        self.assertNotIn("p.join(token", text)

    def test_rust_conformance_rpath_excludes_windows(self):
        text = (ROOT / "test" / "tools" / "conformance.py").read_text(encoding="utf-8")
        self.assertIn('if not sys.platform.startswith("win"):', text)


if __name__ == "__main__":
    unittest.main()
