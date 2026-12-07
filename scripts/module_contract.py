"""Build-time helper for the single consumer-side module contract.

The table lives in ``configs/module-contract.json`` (the single source of truth
required by dependency-library-module-management.md §2 and §5). This module only
reads and applies it; it never discovers modules by scanning a library path and
never reads a module-location environment variable.
"""

from __future__ import annotations

import hashlib
import json
import platform
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = REPO_ROOT / "configs" / "module-contract.json"

# Environment variables that MUST NOT be used to locate the native module.
# They are removed before every module-dependent child process.
MODULE_LOCATION_VARS = (
    "KYLINMASK_LIB",
    "KYLINMASK_LIB_DIR",
    "PYTHON_KYLINMASK_LIB",
    "DYLD_LIBRARY_PATH",
    "LD_LIBRARY_PATH",
)

FORBIDDEN_PATH_TOKENS = (
    "/usr/lib",
    "/usr/local/lib",
    "System32",
    "/System/Library/Frameworks",
)

REQUIRED_FIELDS = (
    "module_id",
    "origin",
    "version_pin",
    "platform_slices",
    "language_binding",
    "native_file_names",
    "dev_materialization_path",
    "build_stage_path",
    "install_path",
    "runtime_resolver",
    "integrity_proof",
)

# Wrapper packages that load the native module from their own bundle. Python is
# nested one level deeper because its import package is wrappers/python/kylinmask.
WRAPPER_NATIVE_DIRS = (
    "wrappers/python/kylinmask/native",
    "wrappers/cpp/native",
    "wrappers/dart/native",
    "wrappers/go/native",
    "wrappers/java/native",
    "wrappers/kotlin/native",
    "wrappers/node/native",
    "wrappers/rust/native",
    "wrappers/swift/native",
)


def load_contract(path: Path | None = None) -> dict:
    """Load and structurally validate the committed module table."""
    source = path or CONTRACT_PATH
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("cannot read module contract %s: %s" % (source, exc)) from exc
    modules = data.get("modules")
    if not isinstance(modules, list) or not modules:
        raise ValueError("module contract: modules must be a non-empty list")
    for module in modules:
        missing = [field for field in REQUIRED_FIELDS if not module.get(field)]
        if missing:
            raise ValueError("module contract: %s is missing %s" % (
                module.get("module_id", "<unknown>"), ", ".join(missing)))
        slices = module["platform_slices"]
        if not isinstance(slices, list) or not slices:
            raise ValueError("module contract: %s has no platform_slices"
                             % module["module_id"])
        names = module["native_file_names"]
        required_keys = {os_key_for(str(slice_)) for slice_ in slices}
        missing_keys = sorted(key for key in required_keys if not names.get(key))
        if missing_keys:
            raise ValueError("module contract: %s native_file_names lacks %s"
                             % (module["module_id"], ", ".join(missing_keys)))
    for token in FORBIDDEN_PATH_TOKENS:
        if token in source.read_text(encoding="utf-8"):
            raise ValueError("module contract: system library path %r is forbidden"
                             % token)
    return data


def module_by_id(module_id: str, path: Path | None = None) -> dict:
    for module in load_contract(path)["modules"]:
        if module["module_id"] == module_id:
            return module
    raise ValueError("module contract: unknown module %r" % module_id)


def os_key_for(slug: str) -> str:
    return slug.split("-", 1)[0]


def host_platform_slug() -> str:
    """Host os-arch slug; this is build-time platform detection, not a locator."""
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system not in ("windows", "darwin", "linux"):
        raise ValueError("unsupported host OS for module staging: %s" % system)
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64" if machine in (
        "x86_64", "amd64") else ""
    if not arch:
        raise ValueError("unsupported host architecture for module staging: %s"
                         % machine)
    return "%s-%s" % (system, arch)


def native_file_name(module_id: str, slug: str, path: Path | None = None) -> str:
    return module_by_id(module_id, path)["native_file_names"][os_key_for(slug)]


def stage_lib_dir(root: Path) -> Path:
    """App-owned build bundle directory.

    KylinMask's single artifact root stages every native slice under `stage/lib`,
    including Windows; Windows consumers additionally get a co-located DLL copy
    next to the executable (see scripts/e2e.py).
    """
    return root / "lib"


def clean_env(base: dict | None = None) -> dict:
    """Drop every inherited module-location variable before a dependent run."""
    env = dict(os_environ() if base is None else base)
    for key in MODULE_LOCATION_VARS:
        env.pop(key, None)
    return env


def os_environ() -> dict:
    # Kept as a function so tests can pass an explicit base without touching the
    # process environment; imported lazily to avoid a module-level side effect.
    import os
    return dict(os.environ)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def missing_module_message(module_id: str, expected: Path, slug: str) -> str:
    return ("%s_unavailable: %s not found under the app bundle at %s for %s; "
            "run `python3 scripts/build.py build --platform %s` and retry"
            % (module_id, expected.name, expected.parent, slug, slug))


def stage_modules(root: Path, slug: str, core_lib: Path,
                  stage_wrappers: bool = True) -> dict:
    """Stage the declared native module into the app-owned build bundle.

    A missing or empty core library is a hard error. The staged bytes are build
    output, never committed dependency bytes. Wrapper-local copies make runtime
    resolution package-relative instead of environment-dependent.
    """
    load_contract()
    name = native_file_name("kylinmask", slug)
    if not core_lib.is_file() or core_lib.stat().st_size == 0:
        raise FileNotFoundError(missing_module_message("kylinmask", stage_lib_dir(root) / name, slug))

    bundle = stage_lib_dir(root)
    bundle.mkdir(parents=True, exist_ok=True)
    target = bundle / name
    target.write_bytes(core_lib.read_bytes())

    # Windows thin FFI crates link the import library by name. Stage the
    # matching .dll.lib beside the DLL and every wrapper copy (OutputFolder §9:
    # still build output, never committed source).
    auxiliaries = []
    if os_key_for(slug) == "windows":
        aux_name = "kylinmask.dll.lib"
        aux_source = core_lib.with_name(aux_name)
        if aux_source.is_file():
            auxiliaries.append((aux_name, aux_source.read_bytes()))

    wrapper_targets = []
    if stage_wrappers:
        for rel in WRAPPER_NATIVE_DIRS:
            wrapper_dir = REPO_ROOT / rel
            wrapper_dir.mkdir(parents=True, exist_ok=True)
            wrapper_target = wrapper_dir / name
            wrapper_target.write_bytes(core_lib.read_bytes())
            wrapper_targets.append(wrapper_target)
            for aux_name, aux_bytes in auxiliaries:
                (wrapper_dir / aux_name).write_bytes(aux_bytes)
                wrapper_targets.append(wrapper_dir / aux_name)

    for aux_name, aux_bytes in auxiliaries:
        (bundle / aux_name).write_bytes(aux_bytes)

    return {
        "root": root,
        "bundle_dir": bundle,
        "modules": {
            "kylinmask": {
                "path": target,
                "sha256": sha256_file(target),
                "expected": target,
                "auxiliaries": [bundle / aux_name for aux_name, _ in auxiliaries],
            }
        },
        "wrapper_targets": wrapper_targets,
    }
