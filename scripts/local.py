#!/usr/bin/env python3
"""local.py — KylinMask shared build/test/package engine.

ONE wrapper for ALL platforms × ALL languages. Used by BOTH:

  * engineers, locally:
        python scripts/local.py build            # host platform, core + 9 wrappers
        python scripts/local.py test             # per-language smoke + conformance
        python scripts/local.py clean            # wipe build/<p>/<c>/stage + build/dist (keep cargo cache)

  * CI (ci.yml `bindings`, release.yml `build-libs`) — the workflow YAML is a thin
    orchestrator that DELEGATES the actual per-language build to this script, so
    the build logic lives in exactly ONE place (no duplicated g++/npm/dart/gradle
    blocks inline in YAML). The contract entry validates the host→target matrix
    and forwards an explicit cross target here; tests always exercise host-native
    artifacts.

Language wrappers are thin glue only (AGENTS.md "Skeleton Rules"); all masking
compute is in `core/`. Each wrapper's build step uses its standard tool:

    rust    cargo build --release (+ stage via scripts/package.py)
    cpp     header-only (kylinmask.hpp) — nothing to compile
    python  ctypes source — nothing to compile
    go      cgo source — `go build ./...` to verify
    swift   SPM — `swift build` / `swift test` (vendored header auto-synced)
    dart    FFI — `dart pub get` + `dart analyze`
    node    node-gyp + tsc — `npm ci && npm run build`
    js-lite WASM over the Rust core — `npm run build:wasm` (no native lib)
    java    gradle in wrappers/java   — `gradle assemble` / `test` (its own Gradle module)
    kotlin  gradle in wrappers/kotlin — `gradle assemble` / `test` (Android facade; it also
            re-uses the wrappers/java sources via sourceSets)

Every per-language build/test step is best-effort: if a toolchain is missing on
the host it is SKIPPED with a warning (non-fatal) so the script runs anywhere.
`--strict` lives on the contract entry point `scripts/build.py` (ScriptContract
§3.4), which is also the layer that validates the host→target matrix; this engine
takes --lang / --platform and, for `build` / `package`, the `--allow-cross` switch
that the contract layer has already authorized. A CROSS target is the one place
that fails hard here instead of skipping: a missing Rust target, or a language
set that cannot be produced for that target, is a `sys.exit` — the caller asked
for something the host cannot deliver.

Build outputs stage into build/<platform>/<config>/stage/{lib,include} (native)
and build/dist/ (delivery assets). Binaries never go to git, and nothing is
written outside build/ (OutputFolder §0 / §9).
"""

from __future__ import annotations

import argparse
import os
import platform as _plat
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# This file's own directory holds the sibling toolchain modules (package.py owns
# the OHOS SDK discovery, shared with the ArkTS NAPI build). Insert it explicitly
# so the import below resolves even when this module is imported rather than run.
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import module_contract as mc  # noqa: E402

# Unified artifact root (OutputFolder §0 / §9): `build/` is the ONLY one — no
# second root (`out/` / `dist/` / `target/`) may exist. Everything below is
# derived from it.
BUILD_ROOT = REPO_ROOT / "build"
CONFIG = "release"


def _host_platform() -> str:
    machine = _plat.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    if sys.platform.startswith("win"):
        return f"windows-{arch}"
    if sys.platform == "darwin":
        return f"darwin-{arch}"
    return f"linux-{arch}"


HOST_PLATFORM = _host_platform()

# Every cargo invocation in this process — and any child that does not override
# it — must land inside build/. Without this, `cargo test --release` silently
# recreates a repo-root `target/`, i.e. a second artifact root (§9).
os.environ["CARGO_TARGET_DIR"] = str(BUILD_ROOT / HOST_PLATFORM)

# cargo: CARGO_TARGET_DIR=build/<platform>, cargo appends <config>/ (§5.2)
TARGET_RELEASE = BUILD_ROOT / HOST_PLATFORM / CONFIG
# install prefix staged by scripts/package.py (§2: <platform>/<config>/stage)
PACKAGES = TARGET_RELEASE / "stage"
# delivery staging root: output of `package`, input of `publish` (§6.1)
OUT_DIR = BUILD_ROOT / "dist"
# wasm32 is a build-time-only slug (Engine §3): cargo's wasm output gets its own
# tree. MUST stay identical to scripts/package_bindings.py:WASM_TARGET_DIR so
# `test` and `package` share one cargo cache instead of compiling wasm twice.
WASM_TARGET_DIR = BUILD_ROOT / "wasm32"


def stage_dir_for(platform_slug: str) -> Path:
    """Install prefix of `platform_slug` — differs from PACKAGES when cross-building."""
    return BUILD_ROOT / platform_slug / CONFIG / "stage"

CORE_HEADER = REPO_ROOT / "core" / "include" / "kylinmask.h"
SWIFT_HEADER = (REPO_ROOT / "wrappers" / "swift" / "Sources" /
                "CKylinMask" / "include" / "kylinmask.h")

# The language set. `java` and `kotlin` are SEPARATE Gradle modules
# (wrappers/java, wrappers/kotlin), so each needs a builder host with a Gradle
# launcher (Engine §3.1: on the woodpecker fleet BOTH are compiled on the macOS
# agent — the Windows agent has a JDK but no gradle and no committed gradlew); the
# kotlin module additionally re-uses the java sources via sourceSets, so it stays
# self-contained for Android.
ALL_LANGS = ["rust", "cpp", "python", "go", "swift", "dart",
             "node", "js-lite", "java", "kotlin", "arkts"]

PRODUCT = "kylinmask"

# platform -> Rust target triple. A non-host platform is cross-compiled with
# `cargo build --target <triple>` (scripts/package.py --target), so the staged
# libs really are for that platform instead of the host's. ohos-arm64's linker
# is wired to the OHOS SDK by scripts/package.py (see ohos_linker_env there).
PLATFORM_TARGETS = {
    "darwin-arm64": "aarch64-apple-darwin",
    "darwin-x64": "x86_64-apple-darwin",
    "ios-arm64": "aarch64-apple-ios",
    # Simulator slices: BUILD-STAGE-ONLY (they are XCFramework inputs, never a
    # published native tarball — see scripts/build.py BUILD_STAGE_ONLY).
    "ios-sim-arm64": "aarch64-apple-ios-sim",
    "ios-sim-x64": "x86_64-apple-ios",
    "linux-x64": "x86_64-unknown-linux-gnu",
    "windows-x64": "x86_64-pc-windows-msvc",
    "android-arm64": "aarch64-linux-android",
    # CI slice only (Engine §3.2): the x86_64 Android emulator's system image
    # follows the host CPU, so arm64-v8a bytes cannot be reused. Never published.
    "android-x64": "x86_64-linux-android",
    "ohos-arm64": "aarch64-unknown-linux-ohos",
}


# ── helpers ──────────────────────────────────────────────────────────────────
def run(cmd, cwd=None, env=None, check=True):
    cmd = [str(c) for c in cmd]
    if os.name == "nt":  # Windows: resolve .cmd/.exe shims for CreateProcess
        resolved = shutil.which(cmd[0])
        if resolved:
            cmd[0] = resolved
    print(f"==> {' '.join(cmd)}")
    r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env)
    if check and r.returncode != 0:
        sys.exit(f"error: command failed (rc={r.returncode}): {' '.join(cmd)}")
    return r.returncode


def have(tool: str) -> bool:
    return shutil.which(tool) is not None


def skip(lang: str, tool: str) -> bool:
    if have(tool):
        return False
    print(f"-- skip [{lang}] — '{tool}' not on PATH")
    return True


def lib_filename() -> str:
    if sys.platform.startswith("win"):
        return "kylinmask.dll"
    if sys.platform == "darwin":
        return "libkylinmask.dylib"
    return "libkylinmask.so"


def lib_path() -> Path:
    return TARGET_RELEASE / lib_filename()


def lib_env(extra=None):
    """Build-only toolchain env; no *runtime* module-location variable is injected.

    Native modules are staged into the app-owned bundle by stage_module_bundle()
    and resolved package-relatively by wrappers. cgo is the one toolchain that
    needs explicit compiler/linker flags; CGO_CFLAGS/CGO_LDFLAGS are build
    parameters, not runtime module-locator variables.

    LIBRARY_PATH is the one *link-time* search path the builder owns: the Swift
    package is deliberately thin (it carries no core and declares only
    `.linkedLibrary("kylinmask")`), so `ld` must find the staged slice at link
    time. It is exempt from the module-location ban because it never decides how
    a *loaded* module is resolved — that stays package-relative per the
    TODO-015 contract — while every runtime locator in
    `module_contract.MODULE_LOCATION_VARS` stays stripped. Windows needs no
    linker equivalent for Swift, so its behaviour is unchanged.
    """
    e = mc.clean_env()
    cgo_lib = "-L" + str(PACKAGES / "lib")
    if sys.platform.startswith("win"):
        cgo_lib += " -lkylinmask.dll"
    else:
        cgo_lib += " -Wl,-rpath," + str(PACKAGES / "lib")
        e["LIBRARY_PATH"] = str(PACKAGES / "lib") + (
            os.pathsep + e["LIBRARY_PATH"] if e.get("LIBRARY_PATH") else "")
    for var, flag in (("CGO_CFLAGS", "-I" + str(PACKAGES / "include")),
                      ("CGO_LDFLAGS", cgo_lib)):
        e[var] = flag + (" " + e[var] if e.get(var) else "")
    if extra:
        e.update(mc.clean_env(extra))
    return e


def wasm_env(extra=None):
    """Env for the js-lite wasm build.

    wasm32 is a build-time-only slug (Engine §3), so cargo's wasm output goes to
    build/wasm32 — the SAME dir scripts/package_bindings.py uses. Sharing one
    dir means `test` (which builds the wasm) and `package` reuse a single cargo
    cache instead of compiling the wasm twice into two trees (§5.7).
    """
    e = lib_env(extra)
    e["CARGO_TARGET_DIR"] = str(WASM_TARGET_DIR)
    return e


def native_platform() -> str:
    # User-visible arch token is `x64` (matches the canonical artifact name
    # <product>-<version>-<os>-<arch>.<ext> shared with CI); the contract forbids
    # `amd64` / `x86_64` on disk.
    return HOST_PLATFORM


def read_version() -> str:
    text = (REPO_ROOT / "Cargo.toml").read_text(encoding="utf-8")
    section = text.split("[workspace.package]", 1)
    if len(section) < 2:
        sys.exit("error: [workspace.package] not found in Cargo.toml")
    m = __import__("re").search(r'^version\s*=\s*"([^"]+)"', section[1], __import__("re").MULTILINE)
    if not m:
        sys.exit("error: cannot read version from [workspace.package]")
    return m.group(1)


# ── per-language build steps ──────────────────────────────────────────────────
def build_rust(platform_slug=None):
    """core + libkylinmask, staged into build/<platform>/release/stage/{lib,include}.

    package.py owns the platform→triple mapping and the CARGO_TARGET_DIR
    redirect, so no cargo output escapes build/.
    """
    platform_slug = platform_slug or HOST_PLATFORM
    cmd = [sys.executable, str(REPO_ROOT / "scripts" / "package.py"),
           "--platform", platform_slug]
    run(cmd)


def stage_slice_path(platform_slug: str) -> Path:
    """The slice `stage_module_bundle` must copy for `platform_slug`.

    The host is served from cargo's own output for the host tree (`lib_path()`),
    exactly as before. A cross target is compiled by `scripts/package.py` into
    `build/<slug>/release/stage/lib/`, so its bytes must come from there:
    reading the host slice wrote the host architecture into every cross stage
    (both `ios-sim-*` slices became the macOS core, and `lipo -create` then
    refused the identical pair), which also poisoned `ios-arm64` / `darwin-x64`
    on an arm64 runner.
    """
    if platform_slug == HOST_PLATFORM:
        return lib_path()
    return stage_dir_for(platform_slug) / "lib" / mc.native_file_name("kylinmask", platform_slug)


def stage_module_bundle(platform_slug=None):
    """Materialize the declared core into the app-owned bundle + wrapper packages.

    The source is the *target* platform's own slice (see `stage_slice_path`), so
    a cross build never overwrites its freshly built core with the host's.
    Wrapper-package copies are host artefacts, so a cross build leaves them be.
    """
    platform_slug = platform_slug or HOST_PLATFORM
    source = stage_slice_path(platform_slug)
    if not source.is_file():
        build_rust(platform_slug)
    if not source.is_file():
        raise FileNotFoundError(
            mc.missing_module_message("kylinmask", source, platform_slug))
    staged = mc.stage_modules(stage_dir_for(platform_slug), platform_slug, source,
                              stage_wrappers=platform_slug == HOST_PLATFORM)
    item = staged["modules"]["kylinmask"]
    print("==> staged %s (sha256 %s)" % (item["path"], item["sha256"]))
    return staged


def stage_binary_bundle(exe: Path):
    """Co-locate the native module with a compiled consumer binary."""
    name = mc.native_file_name("kylinmask", HOST_PLATFORM)
    source = lib_path()
    target = exe.parent / name if sys.platform.startswith("win") else exe.parent / "lib" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    return target


def test_rust():
    run(["cargo", "test", "--release"])


def build_cpp():
    # header-only wrapper; kylinmask.hpp is already staged by package.py.
    print("-- [cpp] header-only wrapper — nothing to compile (header staged by package.py)")


def cpp_test_bin(name: str) -> str:
    """Path for a compiled C++ test binary: build/<platform>/<config>/test/<name>.

    OutputFolder §0 reserves `test/` for exactly this. Writing to /tmp instead
    would put output outside build/ (§0 / §9) and is POSIX-only — plain
    `subprocess.run(["/tmp/..."])` fails outright on Windows.
    """
    out = BUILD_ROOT / HOST_PLATFORM / CONFIG / "test"
    out.mkdir(parents=True, exist_ok=True)
    return str(out / (name + (".exe" if sys.platform.startswith("win") else "")))


def _cpp_build(src, out_bin, include, lib_dir):
    """Compile+link one C++ consumer against the core lib.

    Windows MUST use MSVC when it is on PATH: cargo builds the core with the MSVC
    toolchain, and a mingw g++ link against that staticlib pulls incompatible CRT
    symbols (the MSYS2 row in CI has g++ too, so "first compiler wins" is wrong).
    """
    if sys.platform.startswith("win") and shutil.which("cl"):
        objdir = str(Path(out_bin).parent) + os.sep
        args = ["cl", "/nologo", "/utf-8", "/std:c++17", "/EHsc", f"/Fo{objdir}"]
        for d in include:
            args += ["/I", str(d)]
        args += [str(src), "/link", f"/LIBPATH:{lib_dir}", "kylinmask.lib",
                 # A Rust staticlib carries no #pragma comment(lib) directives, so
                 # the MSVC consumer must name the Windows import libs it uses.
                 "ws2_32.lib", "advapi32.lib", "userenv.lib", "bcrypt.lib",
                 "ntdll.lib", "kernel32.lib", f"/OUT:{out_bin}"]
        run(args)
        return
    args = ["g++", "-std=c++17"]
    for d in include:
        args += ["-I", str(d)]
    rpath = "@loader_path/lib" if sys.platform == "darwin" else "$ORIGIN/lib"
    args += [str(src), "-L", str(lib_dir), "-lkylinmask",
             "-Wl,-rpath," + rpath, "-o", str(out_bin)]
    run(args)


def test_cpp():
    compiler = "cl" if sys.platform.startswith("win") and shutil.which("cl") else "g++"
    if skip("cpp", compiler):
        return
    test_cpp_src = REPO_ROOT / "test" / "integration" / "cpp" / "test.cpp"
    if test_cpp_src.is_file():
        test_bin = Path(cpp_test_bin("kylinmask_cpp_test"))
        _cpp_build(test_cpp_src, test_bin,
                   [REPO_ROOT / "wrappers" / "cpp" / "include", REPO_ROOT / "core" / "include"],
                   TARGET_RELEASE)
        stage_binary_bundle(test_bin)
        run([test_bin], env=lib_env())
    # also exercise the in-repo example
    example = REPO_ROOT / "examples" / "cpp_with_core" / "main.cpp"
    if example.is_file():
        example_bin = Path(cpp_test_bin("cpp_with_core"))
        _cpp_build(example, example_bin, [PACKAGES / "include"], PACKAGES / "lib")
        stage_binary_bundle(example_bin)
        run([example_bin], env=lib_env())


def build_python():
    print("-- [python] ctypes binding — source only, nothing to compile")


def test_python():
    if skip("python", sys.executable):
        return
    run([sys.executable, "test/integration/python/test_kylinmask.py"], env=lib_env())


def build_go():
    if skip("go", "go"):
        return
    if not (REPO_ROOT / "wrappers" / "go" / "go.mod").is_file():
        # The go wrapper is cgo source consumed elsewhere; without a module here
        # `go build ./...` errors. Skip (best-effort) rather than fail the build.
        print("-- skip [go] — wrappers/go has no go.mod (not a buildable module here)")
        return
    run(["go", "build", "./..."], cwd=REPO_ROOT / "wrappers" / "go", env=lib_env())


def test_go():
    if skip("go", "go"):
        return
    if not (REPO_ROOT / "wrappers" / "go" / "go.mod").is_file():
        print("-- skip [go] — wrappers/go has no go.mod (not a buildable module here)")
        return
    run(["go", "test", "./..."], cwd=REPO_ROOT / "wrappers" / "go", env=lib_env())


def sync_swift_header():
    """Keep the vendored SwiftPM header a BYTE-MIRROR of the canonical header.

    core/include/kylinmask.h is the single contract for the C ABI (TODO-013);
    wrappers/swift keeps a build-managed copy only because SwiftPM cannot reach
    outside its package root. A failed or partial copy must never produce a
    divergent contract, so the readback is verified and any mismatch fails.
    """
    if not CORE_HEADER.is_file():
        sys.exit(f"error: canonical header missing: {CORE_HEADER}")
    target = SWIFT_HEADER
    if not target.is_file() or CORE_HEADER.read_bytes() != target.read_bytes():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CORE_HEADER, target)
        if target.read_bytes() != CORE_HEADER.read_bytes():
            sys.exit(f"error: vendored header copy failed to converge: {target}")
        print("-- [swift] synced vendored kylinmask.h from core/include "
              "(byte-mirror verified)")


def build_swift():
    sync_swift_header()
    if skip("swift", "swift"):
        return
    run(["swift", "build"], cwd=REPO_ROOT / "wrappers" / "swift", env=lib_env())


def test_swift():
    if skip("swift", "swift"):
        return
    run(["swift", "test"], cwd=REPO_ROOT / "wrappers" / "swift", env=lib_env())


def build_dart():
    if skip("dart", "dart"):
        return
    run(["dart", "pub", "get"], cwd=REPO_ROOT / "wrappers" / "dart")
    run(["dart", "analyze"], cwd=REPO_ROOT / "wrappers" / "dart", check=False)


def test_dart():
    if skip("dart", "dart"):
        return
    run(["dart", "test"], cwd=REPO_ROOT / "wrappers" / "dart", env=lib_env())


def _stage_node_tree():
    """Stage the publishable node package tree into build/dist/<product>-node/.

    `pack_node` cannot run on the compiler-free hub (Engine §3.1): it needs npm, and
    `npm run build` triggers a node-gyp compile. So a builder host builds the tree here
    and the hub only copies it, injects every platform's core lib + include/ and
    archives it. node_modules / node-gyp's build/ are local build state; lib/ +
    include/ are produced per-platform by the hub's bundle step, so they are excluded.
    """
    src = REPO_ROOT / "wrappers" / "node"

    def _ignore(directory, names):
        drop = {"node_modules", ".git", "build"}
        if Path(directory) == src:
            drop |= {"lib", "include"}
        return [n for n in names if n in drop]

    dest = OUT_DIR / (PRODUCT + "-node")
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, ignore=_ignore)
    print("==> staged %s/ (pre-built node package tree for the hub)" % dest.name)


def build_node():
    if skip("node", "npm"):
        return
    run(["npm", "ci"], cwd=REPO_ROOT / "wrappers" / "node", env=lib_env())
    run(["npm", "run", "build"], cwd=REPO_ROOT / "wrappers" / "node", env=lib_env())
    if sys.platform.startswith("win"):
        # Windows app-local DLL search: the DLL must sit beside the .node addon.
        addon_dir = REPO_ROOT / "wrappers" / "node" / "build" / "Release"
        addon_dir.mkdir(parents=True, exist_ok=True)
        dll = addon_dir / "kylinmask.dll"
        dll.write_bytes(lib_path().read_bytes())
        print("==> staged %s (app-local DLL)" % dll)
    _stage_node_tree()


def test_node():
    if skip("node", "npm"):
        return
    run(["node", "test/kylinmask.test.js"],
        cwd=REPO_ROOT / "wrappers" / "node", env=lib_env())


def build_js_lite():
    if skip("js-lite", "npm"):
        return
    run(["npm", "ci"], cwd=REPO_ROOT / "wrappers" / "js-lite")


def test_js_lite():
    if skip("js-lite", "npm"):
        return
    run(["npm", "test"], cwd=REPO_ROOT / "wrappers" / "js-lite", env=wasm_env())


def _gradle_exe(module):
    """The `gradlew` of one JVM wrapper module, else a `gradle` on PATH, else None."""
    gradlew = REPO_ROOT / "wrappers" / module / "gradlew"
    if gradlew.exists():
        return [str(gradlew)]
    if have("gradle"):
        return ["gradle"]
    return None


def _stage_jvm_jar(lang, module):
    """Copy the compiled jar into build/dist/ so it can ride the bridge to the
    compiler-free hub (Engine §3.1), which only copies + archives.

    The name is deliberately NOT the asset contract
    (<product>-<version>-<platform>.<ext>): `publish`'s `<product>-<version>-`
    prefix glob and package_bindings' native-tarball scan both ignore it, so it is
    never published as an asset — it is transport for the hub's `-any` assembly.
    """
    libs = sorted((REPO_ROOT / "wrappers" / module / "build" / "libs").glob("*.jar"))
    if not libs:
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dest = OUT_DIR / ("%s-%s.jar" % (PRODUCT, lang))
    shutil.copy2(libs[-1], dest)
    print("==> staged %s (pre-built JVM wrapper for the hub)" % dest.name)


def build_java():
    exe = _gradle_exe("java")
    if exe is None:
        print("-- skip [java] — gradlew/gradle not on PATH")
        return
    # Native resolution is package-relative: module_contract staged the core into
    # wrappers/<lang>/native before this build, so no path property is needed.
    run(exe + ["assemble", "--no-daemon"],
        cwd=REPO_ROOT / "wrappers" / "java")
    _stage_jvm_jar("java", "java")


def test_java():
    exe = _gradle_exe("java")
    if exe is None:
        print("-- skip [java] — gradlew/gradle not on PATH")
        return
    run(exe + ["test", "--no-daemon"],
        cwd=REPO_ROOT / "wrappers" / "java")


def build_kotlin():
    exe = _gradle_exe("kotlin")
    if exe is None:
        print("-- skip [kotlin] — gradlew/gradle not on PATH")
        return
    # Native resolution is package-relative: module_contract staged the core into
    # wrappers/<lang>/native before this build, so no path property is needed.
    run(exe + ["assemble", "--no-daemon"],
        cwd=REPO_ROOT / "wrappers" / "kotlin")
    _stage_jvm_jar("kotlin", "kotlin")


def test_kotlin():
    exe = _gradle_exe("kotlin")
    if exe is None:
        print("-- skip [kotlin] — gradlew/gradle not on PATH")
        return
    run(exe + ["test", "--no-daemon"],
        cwd=REPO_ROOT / "wrappers" / "kotlin")


# ── OHOS / ArkTS (P6) ───────────────────────────────────────────────────────
# The ArkTS wrapper is two artifacts, not one: the `.ets` facade (source that
# ships in the HAR, nothing to compile here) and the NAPI bridge, a real
# aarch64-ohos shared object linked against the OHOS core. The bridge is staged
# under the platform's OWN pkg/ tree, NOT stage/lib: stage/ is the core install
# prefix that becomes the published native tarball, and a binding must never ride
# inside the core slice (AGENTS.md "Distribution Policy").
ARKTS_PLATFORM = "ohos-arm64"
ARKTS_SRC = REPO_ROOT / "wrappers" / "arkts"
ARKTS_NAPI_SRC = ARKTS_SRC / "native" / "kylinmask_napi.c"
ARKTS_NAPI_LIB = "libkylinmask_napi.so"
ARKTS_NAPI_ABI = "arm64-v8a"


def arkts_napi_dir(platform_slug=ARKTS_PLATFORM) -> Path:
    """Where build_arkts() stages the bridge, in the HAR's own `libs/<abi>` shape."""
    return BUILD_ROOT / platform_slug / CONFIG / "pkg" / "arkts" / ARKTS_NAPI_ABI


def _ohos_toolchain():
    """OHOS cross toolchain; scripts/package.py is the ONE SDK locator."""
    from package import ohos_toolchain
    return ohos_toolchain(PLATFORM_TARGETS[ARKTS_PLATFORM])


def build_arkts():
    """Compile the NAPI bridge for ohos-arm64 against the staged OHOS core.

    A host without the OHOS SDK (or without the `ohos-arm64` core) SKIPS — the
    bridge only runs on an OHOS device, so its absence is never a masking defect
    here (the plan records the deferred on-device proof).
    """
    print("-- [arkts] .ets facade is source (ships in the HAR); compiling the NAPI bridge")
    if not ARKTS_NAPI_SRC.is_file():
        sys.exit(f"error: missing NAPI bridge source {ARKTS_NAPI_SRC}")
    tc = _ohos_toolchain()
    if tc is None:
        print("-- skip [arkts] — OpenHarmony SDK not found (set OHOS_SDK_ROOT, or "
              "install DevEco Studio)")
        return
    stage = stage_dir_for(ARKTS_PLATFORM)
    # The static archive, not the .so: the core carries no SONAME, so linking the
    # shared lib would embed a build-time path in DT_NEEDED.
    core_static = stage / "lib" / "libkylinmask.a"
    if not core_static.is_file():
        print(f"-- skip [arkts] — no {ARKTS_PLATFORM} core staged at {core_static}; "
              f"run `scripts/build.py build --platform {ARKTS_PLATFORM} --lang rust` first")
        return
    sysroot = tc["sysroot"]
    # OHOS loads NAPI via libace_napi.z.so; it is resolved from the sysroot per-ABI
    # dir (never by bare `-lace_napi.z`, which clang mis-parses).
    napi_runtime = sysroot / "usr" / "lib" / "aarch64-linux-ohos" / "libace_napi.z.so"
    if not napi_runtime.is_file():
        sys.exit(f"error: OHOS NAPI runtime not found: {napi_runtime}")
    out_dir = arkts_napi_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / ARKTS_NAPI_LIB
    run([tc["cc"],
         "--target=" + PLATFORM_TARGETS[ARKTS_PLATFORM],
         "--sysroot=" + str(sysroot),
         "-shared", "-fPIC", "-O2", "-Wall", "-Wextra",
         "-I", str(stage / "include"),
         "-I", str(sysroot / "usr" / "include"),
         str(ARKTS_NAPI_SRC),
         str(core_static),
         str(napi_runtime),
         "-o", str(out)])
    print(f"==> staged {out.relative_to(REPO_ROOT)}")


def test_arkts():
    """No host-side test exists: the bridge is an aarch64 OHOS module.

    Its proof is the on-device `ohosTest` suite in samples/sampleOhosArkTsTest,
    driven by `scripts/build.py test --platform ohos-arm64 --lang arkts`.
    """
    print("-- skip [arkts] — the NAPI bridge runs only on an OHOS device; the suite "
          "is `build.py test --platform ohos-arm64 --lang arkts`")


BUILD = {
    "rust": build_rust, "cpp": build_cpp, "python": build_python, "go": build_go,
    "swift": build_swift, "dart": build_dart, "node": build_node,
    "js-lite": build_js_lite, "java": build_java, "kotlin": build_kotlin,
    "arkts": build_arkts,
}
TEST = {
    "rust": test_rust, "cpp": test_cpp, "python": test_python, "go": test_go,
    "swift": test_swift, "dart": test_dart, "node": test_node,
    "js-lite": test_js_lite, "java": test_java, "kotlin": test_kotlin,
    "arkts": test_arkts,
}


def sample_smoke(lang, e2e_args=""):
    """App-level E2E: build + run the published-wrapper sample for `lang`.

    The sample is an out-of-tree consumer (samples/<platform>-<lang>), so it
    catches integration defects the in-tree wrapper tests cannot — see
    scripts/e2e.py and test/integration/e2e/cases.json.

    Profile extras arrive as the `test --e2e-args` option (forwarded by
    scripts/build.py run_step) — never an environment side channel.
    """
    runner = REPO_ROOT / "scripts" / "e2e.py"
    if not runner.is_file():
        return
    print(f"\n=== sample smoke [{lang}] ===")
    # lib_env() — the sample build is a *fresh link* too: a Swift sample relinks
    # against -lkylinmask, so the child needs the staged slice on the link-time
    # search path (runtime resolution stays package-relative; e2e.py's own
    # hidden_env strips LIBRARY_PATH for the "must hard-fail without the core" cases).
    run([sys.executable, str(runner), "--lang", lang] + shlex.split(e2e_args or ""),
        env=lib_env())


# ArkTS has no host sample: the only sample is the on-device OHOS suite, which
# scripts/e2e.py drives through its mobile path. Running it here would just
# report "no sample scheduled" for every case on a dev host.
SAMPLE_LANGS = [lang for lang in ALL_LANGS if lang != "arkts"]


# ── commands ──────────────────────────────────────────────────────────────────
def resolve_langs(spec):
    if not spec or "all" in spec:
        return list(ALL_LANGS)
    unknown = [l for l in spec if l not in ALL_LANGS]
    if unknown:
        sys.exit(f"error: unknown --lang: {unknown} (known: {ALL_LANGS})")
    return list(spec)


def check_platform(plat):
    if plat and plat != native_platform():
        sys.exit(
            f"error: --platform {plat} cannot be built on host "
            f"{native_platform()}. Cross-platform builds are done by CI per runner "
            f"(the matrix runs this script on the matching OS/arch).")


def cmd_build(args):
    langs = resolve_langs(args.lang)
    plat = args.platform or native_platform()
    if not args.allow_cross:
        check_platform(plat)
    if plat != HOST_PLATFORM:
        triple = rust_target(plat)
        ensure_rust_target(triple)
        unsupported = [lang for lang in langs
                       if lang not in ("rust", "cpp", "python", "arkts")]
        if unsupported:
            sys.exit("error: cross-target build only supports the native core, the "
                     "source-only cpp/python wrappers and the arkts NAPI bridge; "
                     "unsupported: " + ", ".join(unsupported))
    # The native lib is a prerequisite for every FFI wrapper. Stage it into the
    # app-owned bundle and each wrapper package before any wrapper is built.
    build_rust(plat)
    stage_module_bundle(plat)
    for l in langs:
        if l == "rust":
            continue
        print(f"\n=== build [{l}] ===")
        BUILD[l]()
    print("\n==> build done.")


def cmd_test(args):
    langs = resolve_langs(args.lang)
    # Every test links/runs against the HOST core lib (cpp links it, python/dart/
    # conformance dlopen it). A fresh CI workspace has no build/ state, and
    # `cargo test` does NOT produce the cdylib — so build the host core first
    # when it is missing (no-op on dev machines with a warm build/).
    if not lib_path().exists():
        print("=== test prerequisite: host core lib missing — building (rust) ===")
        build_rust()
    stage_module_bundle()
    print(f"\n=== test [{', '.join(langs)}] ===")
    for l in langs:
        print(f"\n=== test [{l}] ===")
        TEST[l]()
        if l in SAMPLE_LANGS:
            sample_smoke(l, getattr(args, "e2e_args", ""))
    # Cross-language conformance (byte-identical golden fixtures) for the
    # languages with a per-case runner in test/tools (AGENTS.md "Quality Bar").
    # Suite-backed languages (cpp/java/kotlin/swift) enforce the same fixture
    # set inside their own suites; arkts runs on an OHOS device via the e2e path.
    conformance = [l for l in langs
                   if l in ("python", "node", "dart", "js-lite", "go", "rust")]
    if conformance and have(sys.executable):
        runner = REPO_ROOT / "test" / "tools" / "conformance.py"
        if runner.is_file():
            print("\n=== cross-language conformance ===")
            run([sys.executable, str(runner)] +
                [a for l in conformance for a in ("--lang", l)], env=mc.clean_env())
    print("\n==> test done.")


def cmd_clean(args):
    for p in (PACKAGES, *OUT_DIR.glob(f"{PRODUCT}-*"),
              REPO_ROOT / "wrappers" / "node" / "build",
              REPO_ROOT / "wrappers" / "node" / "dist",
              REPO_ROOT / "wrappers" / "node" / "lib",
              REPO_ROOT / "wrappers" / "node" / "include",
              REPO_ROOT / "wrappers" / "java" / "build",
              REPO_ROOT / "wrappers" / "kotlin" / "build",
              REPO_ROOT / "wrappers" / "dart" / ".dart_tool",
              REPO_ROOT / "wrappers" / "dart" / "pubspec.lock",
              REPO_ROOT / "wrappers" / "js-lite" / "lib" / "wasm",
              REPO_ROOT / "wrappers" / "swift" / ".build",
              REPO_ROOT / "wrappers" / "java" / ".gradle",
              REPO_ROOT / "wrappers" / "kotlin" / ".gradle",
              REPO_ROOT / "wrappers" / "kotlin" / ".kotlin",
              REPO_ROOT / "wrappers" / "kotlin" / "bin"):
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    # Same triple layer build.py's default clean drops: cargo inserts a
    # <triple>/ level when cross-compiling (incl. wasm32), so build/<p>/<config>
    # is not the only tree holding this config. .cache is skipped — no clean tier
    # below `clean:cache`/`clean:all` may clear it (OutputFolder §6.2).
    if BUILD_ROOT.is_dir():
        for pdir in sorted(BUILD_ROOT.iterdir()):
            if not pdir.is_dir() or pdir.name == ".cache":
                continue
            for sub in sorted(pdir.iterdir()):
                if sub.is_dir() and (sub / CONFIG).is_dir():
                    shutil.rmtree(sub / CONFIG)
    print(f"==> removed {PACKAGES} + {OUT_DIR}/{PRODUCT}-* "
          "+ build/<p>/<triple>/<config> cross layers + wrapper build caches "
          "(build/.cache and the host cargo tree under build/ kept).")


def rust_target(plat):
    """Rust triple for `plat`; None when it is the host (cargo's default dir)."""
    if plat == native_platform():
        return None
    triple = PLATFORM_TARGETS.get(plat)
    if triple is None:
        sys.exit(f"error: no Rust target triple known for --platform {plat} "
                 f"(known: {', '.join(sorted(PLATFORM_TARGETS))})")
    return triple


def ensure_rust_target(triple):
    """Fail early with the fix command when the cross target is not installed.

    Probe rustc rather than `rustup target list --installed`: on the Windows
    agent that subcommand prints nothing (exit 0) even with the target present,
    while rustc resolves the std libdir correctly.
    """
    r = subprocess.run(["rustc", "--print", "target-libdir", "--target", triple],
                       capture_output=True, text=True)
    libdir = r.stdout.strip() if r.returncode == 0 else ""
    if not libdir or not os.path.isdir(libdir):
        sys.exit(f"error: Rust target {triple} is not installed — run "
                 f"`rustup target add {triple}`")


# ── iOS delivery form (P4) ───────────────────────────────────────────────────
# iOS consumers must link a static archive; a dylib is neither embeddable nor
# App-Store valid. The device archive plus the simulator archives are wrapped in
# ONE XCFramework, which is the slice published for `ios-arm64`.
IOS_DEVICE = "ios-arm64"
IOS_SIM_PLATFORMS = (("ios-sim-arm64", "ios-arm64-simulator"),
                     ("ios-sim-x64", "ios-x86_64-simulator"))
IOS_STATIC_LIB = "libkylinmask.a"
IOS_XCFRAMEWORK = "KylinMask.xcframework"


def ios_xcframework_inputs():
    """(device_input, [sim_inputs]) as (static lib, headers dir) pairs.

    A simulator slice contributes only when its own `build --platform` ran; a
    macOS builder builds ios-arm64 + at least one ios-sim-* before packaging.
    """
    device = stage_dir_for(IOS_DEVICE)
    dev_lib = device / "lib" / IOS_STATIC_LIB
    sims = []
    for slug, _label in IOS_SIM_PLATFORMS:
        sim = stage_dir_for(slug)
        sim_lib = sim / "lib" / IOS_STATIC_LIB
        if sim_lib.is_file():
            sims.append((sim_lib, sim / "include"))
    device_input = (dev_lib, device / "include") if dev_lib.is_file() else None
    return device_input, sims


def assemble_ios_xcframework(dry_run=False):
    """Build `KylinMask.xcframework` from the staged device/simulator static libs.

    The delivered iOS slice MUST carry the device+simulator framework (TODO-012:
    the simulator build is the entry point for consumer device testing), so on
    the owning macOS builder (darwin host) a missing device lib, a missing
    simulator slice or a missing xcodebuild FAILS the packaging instead of
    silently shipping a device-only framework. Non-macOS hosts (which can never
    run this step) keep the warning-and-skip behaviour — they don't own iOS.
    """
    device, sims = ios_xcframework_inputs()
    out = stage_dir_for(IOS_DEVICE) / "lib" / IOS_XCFRAMEWORK
    owns_ios = sys.platform == "darwin"

    def fail_or_skip(msg):
        # The macOS builder OWNS iOS packaging: fail closed. Other hosts (which
        # can never run this step) keep the warning-and-skip behaviour.
        if owns_ios:
            sys.exit(f"error: [ios] {msg}")
        print(f"-- [ios] {msg} — XCFramework skipped")

    if device is None:
        fail_or_skip(f"no device static lib staged ({IOS_STATIC_LIB}) — run "
                     "`build --platform ios-arm64` first")
    if owns_ios:
        # EVERY simulator slice is required, not merely one: the delivered
        # framework must cover device + arm64-sim + x64-sim, so a partial set
        # fails the build with the missing slug named (TODO-012).
        missing = [slug for slug, _label in IOS_SIM_PLATFORMS
                   if not (stage_dir_for(slug) / "lib" / IOS_STATIC_LIB).is_file()]
        if missing:
            fail_or_skip("simulator slice(s) not staged: " + ", ".join(missing)
                         + " — the delivered XCFramework must carry device + "
                           "both simulator slices (build them first)")
    elif not sims:
        fail_or_skip("no simulator static lib staged — the published iOS slice "
                     "must carry the device+simulator XCFramework (build "
                     "ios-sim-arm64 / ios-sim-x64 first)")
    if not have("xcodebuild"):
        fail_or_skip("xcodebuild not on PATH — XCFramework assembly cannot run")
    inputs = [device] + sims
    if len(sims) > 1:
        # Xcode 26's `xcodebuild -create-xcframework` keys a slice on
        # platform+variant, not on arch, so two separate simulator libraries
        # fail with "Both 'ios-arm64-simulator' and 'ios-x86_64-simulator'
        # represent two equivalent library definitions" (rc=70). Merge them
        # into ONE fat simulator archive first — the canonical
        # `ios-arm64_x86_64-simulator` slice — and hand xcodebuild a single
        # simulator library. The fat archive is a build-stage input, so it
        # lives beside `stage/` (never inside it, where `package` would ship it).
        if not have("lipo"):
            fail_or_skip("lipo not on PATH — simulator slices cannot be merged "
                         "into one XCFramework library")
        fat = stage_dir_for(IOS_DEVICE).parent / "xcframework-input" / IOS_STATIC_LIB
        merge = (["lipo", "-create"] + [str(lib) for lib, _ in sims]
                 + ["-output", str(fat)])
        print(f"==> {' '.join(merge)}")
        if not dry_run:
            fat.parent.mkdir(parents=True, exist_ok=True)
            if fat.exists():
                fat.unlink()
            r = subprocess.run(merge)
            if r.returncode != 0:
                sys.exit(f"error: lipo -create failed (rc={r.returncode})")
        inputs = [device, (fat, sims[0][1])]

    cmd = ["xcodebuild", "-create-xcframework"]
    for lib, inc in inputs:
        cmd += ["-library", str(lib), "-headers", str(inc)]
    cmd += ["-output", str(out)]
    print(f"==> {' '.join(cmd)}")
    if dry_run:
        return out
    if out.exists():
        shutil.rmtree(out)
    r = subprocess.run(cmd)
    if r.returncode != 0:
        sys.exit(f"error: xcodebuild -create-xcframework failed (rc={r.returncode})")
    return out


def cmd_package(args):
    """Archive an already-built install prefix as
    `kylinmask-<version>-<platform>.tar.gz` in build/dist/.

    ScriptContract §2.4 requires `build` to run first; package never compiles.

    In-package layout is the publish contract (kylin-sdk-architecture.md §5):
    a platform-addressed `lib/<os>-<arch>/` (NEVER flat `lib/`), `include/`,
    `LICENSE`, `README.md` and a `<product>.json` manifest listing every file
    with its sha256 — and NO outer wrapper directory after extraction.
    """
    plat = args.platform or native_platform()
    if not args.allow_cross:
        check_platform(plat)
    version = args.version or f"v{read_version()}"
    # Same contract as build.py resolve_version: the source tag IS the version
    # (`v<version>`, no product prefix), so the asset version token is the tag
    # byte-for-byte. A product-prefixed value is the KylinArtifacts store tag
    # shape and is rejected here rather than stripped (a direct engine call can
    # never mint a double-prefixed asset name).
    if version.startswith(f"{PRODUCT}-v"):
        sys.exit(f"error: --version '{version}' is not a source-tag version — pass the "
                 f"bare v<version> token (the '{PRODUCT}-' prefix belongs to the artifact "
                 "store tag only)")
    if not version.startswith("v"):
        version = f"v{version}"
    staged = stage_dir_for(plat)
    if not (staged / "include" / "kylinmask.h").is_file():
        sys.exit(f"error: header not staged: {staged / 'include' / 'kylinmask.h'} — "
                 "run `scripts/build.py build` for this platform first")
    lib_dir = staged / "lib"
    if not lib_dir.is_dir() or not any(lib_dir.iterdir()):
        sys.exit(f"error: no libraries staged under {lib_dir} — "
                 "run `scripts/build.py build` for this platform first")
    # iOS delivery form (P4): replace the loose static archive with the
    # XCFramework that carries the device + simulator slices. The archive itself
    # stays in lib/ (SwiftPM `-l kylinmask` consumers still resolve it).
    if plat == IOS_DEVICE:
        assemble_ios_xcframework(dry_run=getattr(args, "dry_run", False))
    # build/ is gitignored, so it is absent on a fresh checkout / after a clean.
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tgz = OUT_DIR / f"{PRODUCT}-{version}-{plat}.tar.gz"
    if getattr(args, "dry_run", False):
        print(f"==> [dry-run] would package {tgz.name} (in {OUT_DIR})")
        return
    import hashlib
    import json
    with tempfile.TemporaryDirectory() as tmp:
        # Stage the CONTRACT layout in a scratch payload, then tar it at the
        # archive root (no outer directory). lib/ is re-addressed per platform;
        # include/ stays at the root; LICENSE + README.md ride along; the
        # product manifest lists every other file with its sha256.
        payload = Path(tmp) / "payload"
        (payload / "lib" / plat).mkdir(parents=True)
        shutil.copytree(lib_dir, payload / "lib" / plat, dirs_exist_ok=True)
        shutil.copytree(staged / "include", payload / "include")
        for root_file in ("LICENSE", "README.md"):
            src = REPO_ROOT / root_file
            if src.is_file():
                shutil.copy2(src, payload / root_file)
        entries = sorted(p for p in payload.rglob("*") if p.is_file())
        manifest = {
            "product": PRODUCT,
            "version": version,
            "platforms": [plat],
            "files": [
                # Archive members always use `/`; a Windows builder's native
                # separators made validate_release_assets reject every entry.
                {"path": p.relative_to(payload).as_posix(),
                 "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                for p in entries
            ],
        }
        (payload / f"{PRODUCT}.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        with tarfile.open(tgz, "w:gz") as tf:
            for entry in sorted(payload.iterdir()):
                tf.add(entry, arcname=entry.name)
    print(f"==> packaged {tgz.name} (in {OUT_DIR}) "
          f"[lib/{plat}/ + include/ + LICENSE + README.md + {PRODUCT}.json]")


def main():
    p = argparse.ArgumentParser(
        description="KylinMask shared build/test/package engine (all platforms × all languages).")
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("build", help="build core + wrappers for a selected platform")
    pb.add_argument("--lang", nargs="+", default=["all"],
                    help="subset of: " + " ".join(ALL_LANGS) + " (default: all)")
    pb.add_argument("--platform", default=None,
                    help="target platform (default: host-native)")
    pb.add_argument("--allow-cross", action="store_true",
                    help="allow a non-host target already validated by scripts/build.py")
    pb.set_defaults(func=cmd_build)

    pt = sub.add_parser("test", help="run per-language smoke + cross-language conformance")
    pt.add_argument("--lang", nargs="+", default=["all"],
                    help="subset of: " + " ".join(ALL_LANGS) + " (default: all)")
    pt.add_argument("--e2e-args", default="",
                    help="profile extras forwarded to the sample-smoke e2e runner "
                         "(set by scripts/build.py test --e2e-args; never an env var)")
    pt.set_defaults(func=cmd_test)

    sub.add_parser("clean", help="wipe build/dist/ staging + wrapper build caches").set_defaults(func=cmd_clean)

    pp = sub.add_parser("package", help="archive an already-built native asset as kylinmask-<version>-<platform>.tar.gz")
    pp.add_argument("--platform", default=None,
                    help="platform string for the asset name (default: host)")
    pp.add_argument("--allow-cross", action="store_true",
                    help="allow a non-host --platform (Apple cross targets on a "
                         "macOS runner/host: darwin-x64, ios-arm64); the "
                         "toolchain/SDK must still be installed")
    pp.add_argument("--version", default=None,
                    help="version for the asset name, the EXACT v-prefixed tag "
                         "in CI (e.g. v0.1.0-rc1); default: v<Cargo.toml version>")
    pp.add_argument("--dry-run", action="store_true",
                    help="print the packaging commands (incl. the iOS "
                         "XCFramework assembly) without writing the archive")
    pp.set_defaults(func=cmd_package)


    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
