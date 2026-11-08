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
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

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
             "node", "js-lite", "java", "kotlin"]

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
    """Env that lets FFI wrappers find the freshly built native lib."""
    e = os.environ.copy()
    lib = str(TARGET_RELEASE)
    if sys.platform == "darwin":
        e["DYLD_LIBRARY_PATH"] = lib + os.pathsep + e.get("DYLD_LIBRARY_PATH", "")
        e["LIBRARY_PATH"] = lib + os.pathsep + e.get("LIBRARY_PATH", "")
    elif sys.platform.startswith("win"):
        e["PATH"] = lib + os.pathsep + e["PATH"]
    else:
        e["LD_LIBRARY_PATH"] = lib + os.pathsep + e.get("LD_LIBRARY_PATH", "")
    # Canonical staged lib dir (build/<platform>/<config>/stage/lib) for linkers
    # that ignore LIBRARY_PATH/LD_LIBRARY_PATH (e.g. MSVC via node-gyp). Wrappers
    # that need an explicit -L read this; there is deliberately NO relative
    # `target/release` fallback — build/ is the only artifact root (§9).
    e["KYLINMASK_LIB_DIR"] = str(PACKAGES / "lib")
    # cgo (wrappers/go) honours neither LIBRARY_PATH nor LD_LIBRARY_PATH: it only
    # reads CGO_CFLAGS/CGO_LDFLAGS, so the staged prefix is injected explicitly.
    # Windows links the DLL import library by name (`kylinmask.dll.lib`); the bare
    # -lkylinmask would pick the MSVC staticlib and fail on CRT symbols under mingw.
    cgo_lib = "-L" + str(PACKAGES / "lib")
    if sys.platform.startswith("win"):
        cgo_lib += " -lkylinmask.dll"
    for var, flag in (("CGO_CFLAGS", "-I" + str(PACKAGES / "include")),
                      ("CGO_LDFLAGS", cgo_lib)):
        e[var] = flag + (" " + e[var] if e.get(var) else "")
    if extra:
        e.update(extra)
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
    args += [str(src), "-L", str(lib_dir), "-lkylinmask", "-o", str(out_bin)]
    run(args)


def test_cpp():
    compiler = "cl" if sys.platform.startswith("win") and shutil.which("cl") else "g++"
    if skip("cpp", compiler):
        return
    test_cpp_src = REPO_ROOT / "wrappers" / "cpp" / "test.cpp"
    if test_cpp_src.is_file():
        test_bin = cpp_test_bin("kylinmask_cpp_test")
        _cpp_build(test_cpp_src, test_bin,
                   [REPO_ROOT / "wrappers" / "cpp" / "include", REPO_ROOT / "core" / "include"],
                   TARGET_RELEASE)
        run([test_bin], env=lib_env())
    # also exercise the in-repo example
    example = REPO_ROOT / "examples" / "cpp_with_core" / "main.cpp"
    if example.is_file():
        example_bin = cpp_test_bin("cpp_with_core")
        _cpp_build(example, example_bin, [PACKAGES / "include"], PACKAGES / "lib")
        run([example_bin], env=lib_env())


def build_python():
    print("-- [python] ctypes binding — source only, nothing to compile")


def test_python():
    if skip("python", sys.executable):
        return
    env = lib_env({"PYTHON_KYLINMASK_LIB": str(lib_path())})
    run([sys.executable, "wrappers/python/test_kylinmask.py"], env=env)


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
    if CORE_HEADER.is_file() and SWIFT_HEADER.is_file():
        if CORE_HEADER.read_bytes() != SWIFT_HEADER.read_bytes():
            shutil.copy2(CORE_HEADER, SWIFT_HEADER)
            print("-- [swift] synced vendored kylinmask.h from core/include")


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
    env = lib_env({"KYLINMASK_LIB": str(lib_path())})
    run(["dart", "test"], cwd=REPO_ROOT / "wrappers" / "dart", env=env)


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
    # `-Pk=v` — Gradle reads a bare `-Pk v` value as a task name.
    run(exe + ["assemble", "-PkylinmaskLibDir=" + str(TARGET_RELEASE), "--no-daemon"],
        cwd=REPO_ROOT / "wrappers" / "java")
    _stage_jvm_jar("java", "java")


def test_java():
    exe = _gradle_exe("java")
    if exe is None:
        print("-- skip [java] — gradlew/gradle not on PATH")
        return
    run(exe + ["test", "-PkylinmaskLibDir=" + str(TARGET_RELEASE), "--no-daemon"],
        cwd=REPO_ROOT / "wrappers" / "java")


def build_kotlin():
    exe = _gradle_exe("kotlin")
    if exe is None:
        print("-- skip [kotlin] — gradlew/gradle not on PATH")
        return
    # `-Pk=v` — Gradle reads a bare `-Pk v` value as a task name.
    run(exe + ["assemble", "-PkylinmaskLibDir=" + str(TARGET_RELEASE), "--no-daemon"],
        cwd=REPO_ROOT / "wrappers" / "kotlin")
    _stage_jvm_jar("kotlin", "kotlin")


def test_kotlin():
    exe = _gradle_exe("kotlin")
    if exe is None:
        print("-- skip [kotlin] — gradlew/gradle not on PATH")
        return
    run(exe + ["test", "-PkylinmaskLibDir=" + str(TARGET_RELEASE), "--no-daemon"],
        cwd=REPO_ROOT / "wrappers" / "kotlin")


BUILD = {
    "rust": build_rust, "cpp": build_cpp, "python": build_python, "go": build_go,
    "swift": build_swift, "dart": build_dart, "node": build_node,
    "js-lite": build_js_lite, "java": build_java, "kotlin": build_kotlin,
}
TEST = {
    "rust": test_rust, "cpp": test_cpp, "python": test_python, "go": test_go,
    "swift": test_swift, "dart": test_dart, "node": test_node,
    "js-lite": test_js_lite, "java": test_java, "kotlin": test_kotlin,
}


def sample_smoke(lang):
    """App-level E2E: build + run the published-wrapper sample for `lang`.

    The sample is an out-of-tree consumer (samples/<platform>-<lang>), so it
    catches integration defects the in-tree wrapper tests cannot — see
    scripts/e2e.py and test/e2e/cases.json.

    CI can widen the run without a second script call by exporting
    KYLINMASK_E2E_ARGS (e.g. "--nightly --report build/dist/matrix.md").
    """
    runner = REPO_ROOT / "scripts" / "e2e.py"
    if not runner.is_file():
        return
    extra = shlex.split(os.environ.get("KYLINMASK_E2E_ARGS", ""))
    print(f"\n=== sample smoke [{lang}] ===")
    run([sys.executable, str(runner), "--lang", lang] + extra, env=lib_env())


SAMPLE_TEST = {lang: (lambda l=lang: sample_smoke(l)) for lang in ALL_LANGS}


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
        unsupported = [lang for lang in langs if lang not in ("rust", "cpp", "python")]
        if unsupported:
            sys.exit("error: cross-target build only supports the native core and "
                     "source-only cpp/python wrappers; unsupported: "
                     + ", ".join(unsupported))
    # The native lib is a prerequisite for every FFI wrapper.
    build_rust(plat)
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
    print(f"\n=== test [{', '.join(langs)}] ===")
    for l in langs:
        print(f"\n=== test [{l}] ===")
        TEST[l]()
        SAMPLE_TEST[l]()
    # Cross-language conformance (byte-identical golden fixtures) for the
    # languages that opt in (AGENTS.md "Quality Bar").
    conformance = [l for l in langs if l in ("python", "node", "dart", "js-lite")]
    if conformance and have(sys.executable):
        runner = REPO_ROOT / "test" / "runners" / "conformance.py"
        if runner.is_file():
            print("\n=== cross-language conformance ===")
            env = lib_env({"PYTHON_KYLINMASK_LIB": str(lib_path()),
                           "KYLINMASK_LIB": str(lib_path())})
            run([sys.executable, str(runner)] +
                [a for l in conformance for a in ("--lang", l)], env=env)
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
    """Fail early with the fix command when the cross target is not installed."""
    r = subprocess.run(["rustup", "target", "list", "--installed"],
                       capture_output=True, text=True)
    installed = set(r.stdout.split()) if r.returncode == 0 else set()
    if triple not in installed:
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

    Missing Xcode or missing simulator slices is a WARNING, not a failure: the
    packaging engine also runs on Windows/Linux hosts where this step cannot
    execute. The macOS builder that owns iOS packaging must produce the archive
    (recorded as deferred verification in the plan).
    """
    device, sims = ios_xcframework_inputs()
    out = stage_dir_for(IOS_DEVICE) / "lib" / IOS_XCFRAMEWORK
    if device is None:
        print(f"-- [ios] no device static lib staged ({IOS_STATIC_LIB}) — "
              "XCFramework skipped")
        return None
    if not sims:
        print("-- [ios] no simulator static lib staged — XCFramework skipped "
              "(build ios-sim-arm64 / ios-sim-x64 first)")
        return None
    if not have("xcodebuild"):
        print("-- [ios] xcodebuild not on PATH — XCFramework assembly deferred "
              "to a macOS builder (see the plan's deferred-verification section)")
        return None
    cmd = ["xcodebuild", "-create-xcframework"]
    for lib, inc in [device] + sims:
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
    """
    plat = args.platform or native_platform()
    if not args.allow_cross:
        check_platform(plat)
    version = args.version or f"v{read_version()}"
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
    with tarfile.open(tgz, "w:gz") as tf:
        tf.add(staged / "lib", arcname="lib")
        tf.add(staged / "include", arcname="include")
    print(f"==> packaged {tgz.name} (in {OUT_DIR})")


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
