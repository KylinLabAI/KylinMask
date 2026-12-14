#!/usr/bin/env python3
"""App-level end-to-end harness for the KylinMask SDK samples.

One sample app per platform × language consumes the *published* wrapper the way
a third-party integrator would. Each sample emits one NDJSON record per case
(`{"case": ..., "ok": ..., "expected": ..., "actual": ..., "err": ...}`); this
runner builds the sample, runs it, diffs the records against the machine-readable
manifest (test/integration/e2e/cases.json) and reports a JUnit summary.

This is the development/integration harness: its samples link local wrapper
sources and the staged build tree. It is NOT the consumer-side E2E suite on
published bytes — that lives in test/e2e/ and is release evidence; this harness
is not.

Usage:
    python scripts/e2e.py --lang cpp                 # host platform, all cases
    python scripts/e2e.py --lang python --case E2E-04
    python scripts/e2e.py --lang rust --nightly --junit build/e2e/report.xml
    python scripts/e2e.py --lang node --platform darwin-arm64 --strict

Exit codes: 0 pass, 1 assertion failure, 2 native load / ABI failure,
3 harness misuse (bad args, missing toolchain under --strict is 1).
"""

from __future__ import annotations

import argparse
import json
import locale
import os
import platform as _platform
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Sequence

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import module_contract as mc  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = REPO_ROOT / "test" / "integration" / "e2e" / "cases.json"
BUILD_ROOT = REPO_ROOT / "build"
BUILD_E2E = BUILD_ROOT / "e2e"

# (platform slug, language) -> sample directory under samples/.
# Platform slugs match scripts/local.py's PLATFORM_TARGETS keys.
SAMPLES = {
    ("windows-x64", "cpp"): "sampleWinCppTest",
    ("windows-x64", "rust"): "sampleWinRustTest",
    ("windows-x64", "python"): "sampleWinPythonTest",
    ("windows-x64", "go"): "sampleWinGoTest",
    ("windows-x64", "node"): "sampleWinNodeTest",
    ("windows-x64", "java"): "sampleWinJavaTest",
    ("windows-x64", "kotlin"): "sampleWinKotlinTest",
    ("darwin-arm64", "cpp"): "sampleMacCppTest",
    ("darwin-x64", "cpp"): "sampleMacCppTest",
    ("darwin-arm64", "rust"): "sampleMacRustTest",
    ("darwin-x64", "rust"): "sampleMacRustTest",
    ("darwin-arm64", "python"): "sampleMacPythonTest",
    ("darwin-x64", "python"): "sampleMacPythonTest",
    ("darwin-arm64", "node"): "sampleMacNodeTest",
    ("darwin-x64", "node"): "sampleMacNodeTest",
    ("darwin-arm64", "go"): "sampleMacGoTest",
    ("darwin-x64", "go"): "sampleMacGoTest",
    ("darwin-arm64", "js-lite"): "sampleMacJsLiteTest",
    ("darwin-x64", "js-lite"): "sampleMacJsLiteTest",
    ("darwin-arm64", "dart"): "sampleMacDartTest",
    ("darwin-x64", "dart"): "sampleMacDartTest",
    ("darwin-arm64", "java"): "sampleMacJavaTest",
    ("darwin-x64", "java"): "sampleMacJavaTest",
    ("darwin-arm64", "kotlin"): "sampleMacKotlinTest",
    ("darwin-x64", "kotlin"): "sampleMacKotlinTest",
    ("darwin-arm64", "swift"): "sampleMacSwiftTest",
    ("darwin-x64", "swift"): "sampleMacSwiftTest",
    ("linux-x64", "cpp"): "sampleLinuxCppTest",
    ("linux-x64", "rust"): "sampleLinuxRustTest",
    ("linux-x64", "python"): "sampleLinuxPythonTest",
    ("linux-x64", "node"): "sampleLinuxNodeTest",
    ("linux-x64", "go"): "sampleLinuxGoTest",
    ("linux-x64", "dart"): "sampleLinuxDartTest",
    ("linux-x64", "java"): "sampleLinuxJavaTest",
    ("linux-x64", "kotlin"): "sampleLinuxKotlinTest",
    ("ios-arm64", "swift"): "sampleIosSwiftTest",
    ("android-arm64", "kotlin"): "sampleAndroidKotlinTest",
    ("android-arm64", "dart"): "sampleAndroidDartTest",
    ("ohos-arm64", "arkts"): "sampleOhosArkTsTest",
}

# Platforms whose proof is an instrumented/on-device suite, not NDJSON emitted
# by a host-executed CLI. Each maps to the languages it can verify.
MOBILE_PLATFORMS = {
    "ios-arm64": ("swift",),
    "android-arm64": ("kotlin", "dart"),
    "ohos-arm64": ("arkts",),
}

# How the sample reaches the core: "runtime" resolves the shared library at
# startup (E2E-03/34 apply), "link" resolving at build time (those cases skip).
LOADER = {
    "cpp": "link",
    "rust": "link",
    "python": "runtime",
    "node": "runtime",
    "go": "link",
    "js-lite": "wasm",
    "dart": "runtime",
    "java": "runtime",
    "kotlin": "runtime",
    "swift": "link",
    "arkts": "runtime",
}

TOOLCHAIN = {
    "cpp": ["g++"] if not sys.platform.startswith("win") else ["cl"],
    "rust": ["cargo"],
    "python": [sys.executable],
    "node": ["node", "npm"],
    "go": ["go", "gcc"],
    "js-lite": ["node", "npm"],
    "dart": ["dart"],
    "java": ["javac", "java"],
    "kotlin": ["kotlinc"],
    "swift": ["swift"],
    "arkts": ["hvigorw", "hdc"],
}

# Capability tokens used by the manifest's `requires` lists. A case runs only
# for languages whose published wrapper exposes the API it asserts on.
CAPABILITIES = {
    "cpp": {"native-load", "version", "default-config", "create-errors",
            "error-codes", "stream", "stats", "concurrency", "c-abi",
            "raw-bytes", "desktop"},
    "rust": {"native-load", "version", "default-config", "create-errors",
             "error-codes", "stream", "stats", "concurrency", "c-abi",
             "raw-bytes", "desktop"},
    "python": {"native-load", "runtime-loader", "version", "default-config",
               "create-errors", "error-codes", "stream", "stats", "concurrency",
               "c-abi", "lib-override", "raw-bytes", "desktop"},
    # The NAPI addon links libkylinmask at build time (node-gyp `libraries`), so
    # there is no runtime core lookup to fail: `--lib` cannot make it exit 2.
    "node": {"native-load", "version", "stream", "stats",
             "concurrency", "desktop"},
    "js-lite": set(),
    "dart": {"native-load", "runtime-loader", "version", "desktop"},
    "go": {"native-load", "version", "stream", "stats", "concurrency", "c-abi",
           "desktop"},
    "java": {"native-load", "runtime-loader", "version", "default-config",
             "create-errors", "error-codes", "stream", "stats", "concurrency",
             "c-abi", "lib-override", "raw-bytes", "desktop"},
    "kotlin": {"native-load", "runtime-loader", "version", "default-config",
               "create-errors", "error-codes", "stream", "stats", "concurrency",
               "c-abi", "lib-override", "raw-bytes", "desktop"},
    "swift": {"native-load", "version", "default-config", "stream", "stats",
              "concurrency", "desktop"},
    # ArkTS: the facade surfaces failures as thrown Errors (no numeric error
    # codes), so `error-codes` is absent; everything else is reachable.
    "arkts": {"native-load", "runtime-loader", "version", "default-config",
              "stream", "stats", "concurrency", "desktop"},
}

LIB_MISSING = "__kylinmask-missing-lib__"


def host_platform() -> str:
    if sys.platform.startswith("win"):
        return "windows-x64"
    if sys.platform == "darwin":
        return "darwin-" + ("arm64" if _platform.machine() == "arm64" else "x64")
    machine = _platform.machine().lower()
    return "linux-" + ("x64" if machine in ("x86_64", "amd64") else machine)


def lib_filename(plat: str) -> str:
    if plat.startswith("windows"):
        return "kylinmask.dll"
    if plat.startswith("darwin"):
        return "libkylinmask.dylib"
    return "libkylinmask.so"


def stage_dir(args, plat: str) -> Path:
    if args.stage:
        return Path(args.stage).resolve()
    env = os.environ.get("KYLINMASK_STAGE_DIR")
    if env:
        return Path(env).resolve()
    return BUILD_ROOT / plat / "release" / "stage"


def run_env(plat: str, stage: Path, extra=None) -> dict:
    """Clean child environment: the native module comes from the staged bundle.

    Module-location variables are stripped even if the invoking shell exported
    them, so a pass proves the executable-relative bundle works.
    """
    env = mc.clean_env()
    # The Windows agent's console code page (cp936) cannot encode the emoji and
    # non-GBK text in the shared case suite; pin Python children to UTF-8 so
    # their NDJSON records survive both the console and the pipe.
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = str(REPO_ROOT / "wrappers" / "python") + os.pathsep + env.get("PYTHONPATH", "")
    if extra:
        env.update(mc.clean_env(extra))
    return env


def _stage_slice(target: Path, stage: Path, plat: str) -> Path:
    """Copy the staged native module to `target`, creating its parent dirs."""
    name = lib_filename(plat)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((stage / "lib" / name).read_bytes())
    return target


def stage_runtime_bundle(exe: Path, stage: Path, plat: str) -> Path:
    """Co-locate the staged native module with a compiled sample binary."""
    name = lib_filename(plat)
    target = exe.parent / name if plat.startswith("windows") else exe.parent / "lib" / name
    return _stage_slice(target, stage, plat)


def stage_app_bundle(bundle_dir: Path, stage: Path, plat: str) -> Path:
    """Place the staged native module in an app-owned `native/` bundle.

    Source-only samples (`dart run`) have no compiled binary for
    `stage_runtime_bundle` to sit beside, so their wrapper resolves the core
    from the app root's `native/` directory. Nothing else stages that copy:
    since the module contract stopped reading loader environment variables,
    the sample has no other channel to the core. Only samples that map to one
    platform per job may use this — `SAMPLES` pairs a darwin/x64 + arm64 dart
    cell on the same directory, so a second concurrent run on the same host
    would overwrite the slice.
    """
    return _stage_slice(bundle_dir / lib_filename(plat), stage, plat)


def app_root_bundles(sample: Path, plat: str) -> list:
    """Every directory a source-only sample resolves the core from.

    Mirrors the wrapper's app-root chain: the `native/` bundle (including its
    mobile `native/<slug>/` form) and the assembled `../lib/<slug>/` next to
    the app root. Only `native/` is staged by `stage_app_bundle`; the sibling
    is listed as the E2E-03 fallback because nothing writes it today.
    """
    return [sample / "native", sample.parent / "lib" / plat]


def _win_shim(command: list) -> str | None:
    """Command line for a Windows .bat/.cmd shim, or None for a real executable.

    Several SDK tools ship as batch shims (npm, dart, kotlinc, kotlin). They
    cannot be spawned directly, and `cmd /c` re-splits `;` inside argv — which
    would break a `-cp a.jar;b.jar` classpath. Building the line by hand and
    quoting each argument keeps it intact.
    """
    if os.name != "nt" or not command:
        return None
    if not str(command[0]).lower().endswith((".bat", ".cmd")):
        return None

    def quote(arg):
        arg = str(arg)
        if any(ch in arg for ch in ' \t;&|<>()^,='):
            return '"' + arg.replace('"', '""') + '"'
        return arg

    return " ".join(quote(a) for a in command)


def _decode(raw: bytes) -> str:
    """Decode captured sample output without trusting the host code page.

    Python children are pinned to UTF-8 via PYTHONIOENCODING, but native
    children on the Windows agent write the ANSI code page (cp936); accept
    either before falling back to replacement characters.
    """
    if not raw:
        return ""
    for enc in ("utf-8", locale.getpreferredencoding(False)):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


def invoke(cmd, env, cwd=None, check=False):
    argv = [str(c) for c in cmd]
    line = _win_shim(argv)
    r = subprocess.run(line if line else argv, env=env, cwd=str(cwd or REPO_ROOT),
                       capture_output=True, shell=bool(line))
    r = subprocess.CompletedProcess(r.args, r.returncode,
                                    _decode(r.stdout), _decode(r.stderr))
    if check and r.returncode != 0:
        sys.exit(f"error: command failed (rc={r.returncode}): {' '.join(argv)}\n"
                 f"{r.stdout[-2000:]}{r.stderr[-2000:]}")
    return r


def tool_cmd(name: str) -> list:
    """Executable prefix for a tool (invoke() handles Windows .bat/.cmd shims)."""
    return [shutil.which(name) or name]


def npm(args, env, cwd=None, check=False):
    """Run npm (a .cmd shim on Windows)."""
    return invoke(tool_cmd("npm") + list(args), env, cwd=cwd, check=check)


def log(msg):
    print(f"==> {msg}")


# ── build recipes ─────────────────────────────────────────────────────────────
def build_cpp(plat: str, sample: Path, stage: Path, no_build: bool) -> Path:
    out = BUILD_E2E / plat / "cpp"
    out.mkdir(parents=True, exist_ok=True)
    exe = out / ("sample.exe" if plat.startswith("windows") else "sample")
    if no_build and exe.exists():
        stage_runtime_bundle(exe, stage, plat)
        return exe
    src = sample / "main.cpp"
    if plat.startswith("windows"):
        # The staged import library is `kylinmask.dll.lib`; `kylinmask.lib` is the
        # staticlib and must not be linked into a cdylib consumer.
        implib = ("kylinmask.dll.lib"
                  if (stage / "lib" / "kylinmask.dll.lib").is_file() else "kylinmask.lib")
        cmd = ["cl", "/nologo", "/std:c++17", "/EHsc", "/utf-8", "/I", str(stage / "include"),
               "/I", str(REPO_ROOT / "wrappers" / "cpp" / "include"), str(src),
               f"/Fe:{exe}", "/Fo:" + str(out) + os.sep, "/link",
               "/LIBPATH:" + str(stage / "lib"), implib, "psapi.lib"]
    else:
        rpath = "@loader_path/lib" if plat.startswith("darwin") else "$ORIGIN/lib"
        cmd = ["g++", "-std=c++17", "-O2",
               "-I", str(REPO_ROOT / "wrappers" / "cpp" / "include"),
               "-I", str(stage / "include"), str(src),
               "-L", str(stage / "lib"), "-lkylinmask",
               "-Wl,-rpath," + rpath, "-o", str(exe)]
    log(" ".join(cmd))
    invoke(cmd, mc.clean_env(), cwd=out, check=True)
    stage_runtime_bundle(exe, stage, plat)
    return exe


def build_rust(plat: str, sample: Path, stage: Path, no_build: bool) -> Path:
    target = BUILD_E2E / plat / "rust"
    if not (no_build and (target / "release").is_dir()):
        # The thin Rust crate resolves the staged core from its package bundle;
        # the executable gets an executable-relative loader path baked here.
        env = run_env(plat, stage)
        env["CARGO_TARGET_DIR"] = str(target)
        if not plat.startswith("windows"):
            rpath = "@loader_path/lib" if plat.startswith("darwin") else "$ORIGIN/lib"
            env["RUSTFLAGS"] = (env.get("RUSTFLAGS", "") +
                                " -C link-arg=-Wl,-rpath," + rpath).strip()
        log(f"cargo build --release ({sample.name})")
        invoke(["cargo", "build", "--release", "--manifest-path", str(sample / "Cargo.toml")],
               env, check=True)
    if plat.startswith("windows"):
        name = "sample.exe"
    else:
        name = "sample"
    exe = target / "release" / name
    if not exe.exists():
        sys.exit(f"error: rust sample binary not found: {exe}")
    stage_runtime_bundle(exe, stage, plat)
    return exe


def build_python(plat: str, sample: Path, stage: Path, no_build: bool) -> list:
    return [sys.executable, sample / "main.py"]


def build_node(plat: str, sample: Path, stage: Path, no_build: bool) -> list:
    wrapper = REPO_ROOT / "wrappers" / "node"
    if not no_build:
        env = run_env(plat, stage)
        if not (wrapper / "node_modules").is_dir():
            npm(["ci"], env, cwd=wrapper, check=True)
        npm(["run", "build"], env, cwd=wrapper, check=True)
    return ["node", sample / "main.mjs"]


def build_go(plat: str, sample: Path, stage: Path, no_build: bool) -> Path:
    out = BUILD_E2E / plat / "go"
    out.mkdir(parents=True, exist_ok=True)
    exe = out / ("sample.exe" if plat.startswith("windows") else "sample")
    if no_build and exe.exists():
        stage_runtime_bundle(exe, stage, plat)
        return exe
    log(f"go build ({sample.name})")
    env = run_env(plat, stage)
    env["CGO_CFLAGS"] = f"-I{stage / 'include'}"
    linker = f"-L{stage / 'lib'} -lkylinmask"
    if plat.startswith("windows") and (stage / "lib" / "kylinmask.dll.lib").is_file():
        linker = f"-L{stage / 'lib'} -lkylinmask.dll"
    elif not plat.startswith("windows"):
        rpath = "@loader_path/lib" if plat.startswith("darwin") else "$ORIGIN/lib"
        linker += " -Wl,-rpath," + rpath
    env["CGO_LDFLAGS"] = linker
    invoke(["go", "build", "-o", str(exe), "."], env, cwd=sample, check=True)
    stage_runtime_bundle(exe, stage, plat)
    return exe


def build_js_lite(plat: str, sample: Path, stage: Path, no_build: bool) -> list:
    wrapper = REPO_ROOT / "wrappers" / "js-lite"
    wasm = wrapper / "lib" / "wasm" / "kylinmask_bg.wasm"
    if not (no_build and wasm.is_file()):
        if not (wrapper / "node_modules").is_dir():
            npm(["ci"], os.environ.copy(), cwd=wrapper, check=True)
        log("npm run build:wasm (js-lite)")
        npm(["run", "build:wasm"], os.environ.copy(), cwd=wrapper, check=True)
    return ["node", sample / "main.mjs"]


def build_dart(plat: str, sample: Path, stage: Path, no_build: bool) -> list:
    dart = tool_cmd("dart")
    if not (sample / ".dart_tool" / "package_config.json").is_file():
        log(f"dart pub get ({sample.name})")
        invoke(dart + ["pub", "get"], os.environ.copy(), cwd=sample, check=True)
    staged = stage_app_bundle(sample / "native", stage, plat)
    log(f"staged {staged} (app-owned bundle)")
    return dart + ["run", sample / "main.dart"]


def jna_jar() -> Path | None:
    """Locate the JNA jar used to compile/run the JVM samples.

    Resolved from $KYLINMASK_JNA_JAR, then any `jna*.jar` under build/jars or
    wrappers/java/build/libs. CI resolves it through Gradle and exports the env.
    """
    def usable(p: Path) -> bool:
        # Source/javadoc jars carry no classes and would poison the classpath.
        return "-sources" not in p.name and "-javadoc" not in p.name

    env = os.environ.get("KYLINMASK_JNA_JAR")
    if env and Path(env).is_file():
        return Path(env)
    for base in (BUILD_ROOT / "jars", REPO_ROOT / "wrappers" / "java" / "build" / "libs"):
        if base.is_dir():
            for candidate in sorted(filter(usable, base.glob("jna*.jar"))):
                return candidate
    # Last resort: the jar Gradle already resolved into its module cache. `build.py
    # build --lang java` resolves jna before the sample smoke runs, so CI finds it
    # here without a network fetch of its own. A dev machine's cache can also hold
    # `-sources`/`-javadoc` artifacts (IDE downloads), hence the filter.
    cache = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "net.java.dev.jna" / "jna"
    if cache.is_dir():
        for candidate in sorted(filter(usable, cache.rglob("jna-*.jar")), reverse=True):
            return candidate
    return None


def build_java(plat: str, sample: Path, stage: Path, no_build: bool) -> list:
    jar = jna_jar()
    out = BUILD_E2E / plat / "java"
    classes = out / "classes"
    marker = classes / "Main.class"
    if not (no_build and marker.is_file()):
        classes.mkdir(parents=True, exist_ok=True)
        sources = [sample / "Main.java"]
        # The case body is platform-neutral and lives in samples/shared/java; the
        # per-host Main.java is only an entry point.
        sources += sorted((REPO_ROOT / "samples" / "shared" / "java").rglob("*.java"))
        sources += sorted((REPO_ROOT / "wrappers" / "java" / "src" / "main" / "java").rglob("*.java"))
        # --release 17 pins the sample/wrapper bytecode to CI's temurin 17, so the
        # JVM consumers (kotlinc's compiler and the `java` runner) see one class-file
        # version everywhere instead of whatever the local JDK happens to emit.
        cmd = ["javac", "--release", "17", "-encoding", "UTF-8", "-cp", str(jar),
               "-d", str(classes)]
        cmd += [str(s) for s in sources]
        log(f"javac ({sample.name})")
        invoke(cmd, os.environ.copy(), check=True)
    cp = os.pathsep.join([str(classes), str(jar)])
    native = REPO_ROOT / "wrappers" / "java" / "native"
    return ["java", "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8",
            "-Dstderr.encoding=UTF-8", "-cp", cp,
            f"-Djna.library.path={native}",
            f"-Dkylinmask.native.dir={native}", "Main"]


def build_kotlin(plat: str, sample: Path, stage: Path, no_build: bool) -> list:
    jar = jna_jar()
    out = BUILD_E2E / plat / "kotlin"
    classes = out / "classes"
    # kotlinc CLEANS its -d directory at startup; pointing it at `classes`
    # (the javac output AND a classpath entry) wipes the compiled wrapper and
    # breaks the run with NoClassDefFoundError. Keep a separate output dir and
    # put both on the runtime classpath.
    kclasses = out / "classes-kt"
    marker = kclasses / "MainKt.class"
    wrapper = REPO_ROOT / "wrappers" / "kotlin" / "src" / "main" / "kotlin"
    if not (no_build and marker.is_file()):
        classes.mkdir(parents=True, exist_ok=True)
        java_sources = sorted((REPO_ROOT / "wrappers" / "java" / "src" / "main" / "java").rglob("*.java"))
        # --release 17: see build_java — bytecode parity with CI's temurin 17.
        invoke(["javac", "--release", "17", "-encoding", "UTF-8", "-cp", str(jar),
                "-d", str(classes)]
               + [str(s) for s in java_sources], os.environ.copy(), check=True)
        cmd = tool_cmd("kotlinc") + ["-cp", os.pathsep.join([str(classes), str(jar)])]
        cmd += [str(wrapper / "ai" / "kylinlab" / "kylinmask" / "MaskEngine.kt"),
                # Platform-neutral case body; src/Main.kt is only the entry point.
                str(REPO_ROOT / "samples" / "shared" / "kotlin" / "SampleMain.kt"),
                str(sample / "src" / "Main.kt"), "-d", str(kclasses)]
        log(f"kotlinc ({sample.name})")
        invoke(cmd, os.environ.copy(), check=True)
    cp = os.pathsep.join([str(classes), str(kclasses), str(jar)])
    native = REPO_ROOT / "wrappers" / "kotlin" / "native"
    return tool_cmd("kotlin") + ["-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8",
            "-Dstderr.encoding=UTF-8", "-cp", cp,
            f"-Djna.library.path={native}",
            f"-Dkylinmask.native.dir={native}", "MainKt"]


def build_swift(plat: str, sample: Path, stage: Path, no_build: bool) -> Path:
    binary = sample / ".build" / "release" / "sampleMacSwiftTest"
    if not (no_build and binary.is_file()):
        log(f"swift build ({sample.name})")
        invoke(["swift", "build", "-c", "release", "--package-path", str(sample)],
               run_env(plat, stage), check=True)
    if not binary.is_file():
        sys.exit(f"error: swift sample binary not found: {binary}")
    stage_runtime_bundle(binary, stage, plat)
    return binary


BUILDERS = {"cpp": build_cpp, "rust": build_rust, "python": build_python,
            "node": build_node, "go": build_go, "js-lite": build_js_lite,
            "dart": build_dart, "java": build_java, "kotlin": build_kotlin,
            "swift": build_swift}


# ── manifest / applicability ─────────────────────────────────────────────────
def load_manifest() -> dict:
    with MANIFEST.open(encoding="utf-8") as f:
        return json.load(f)


def capabilities(plat: str, lang: str) -> set:
    return CAPABILITIES.get(lang, {"native-load"})


def applicable(case: dict, caps: set) -> bool:
    return all(r in caps for r in case.get("requires", []))


# ── sample output ─────────────────────────────────────────────────────────────
def parse_ndjson(text: str) -> list:
    records = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            sys.exit(f"error: sample emitted non-JSON line: {line[:200]}")
    return records


def run_sample(cmd, env) -> tuple:
    r = invoke(cmd + ["--all"], env)
    return r.returncode, parse_ndjson(r.stdout)


def run_one(cmd, env, case_id: str) -> tuple:
    r = invoke(cmd + ["--case", case_id], env)
    return r.returncode, parse_ndjson(r.stdout)


def tool_missing(tool: str) -> bool:
    if os.path.isabs(tool):
        return not Path(tool).is_file()
    return shutil.which(tool) is None


def missing_toolchain(lang: str) -> list:
    missing = [t for t in TOOLCHAIN.get(lang, []) if tool_missing(t)]
    if lang in ("java", "kotlin") and jna_jar() is None:
        missing.append("jna.jar (set KYLINMASK_JNA_JAR)")
    return missing


def _same_path(a: str, b: str) -> bool:
    """Path equality that survives separator/abbreviation differences."""
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


_CORE_NAMES = ("libkylinmask.dylib", "libkylinmask.so", "kylinmask.dll")


def _hosts_core(directory: str) -> bool:
    """True when `directory` holds a core library file."""
    d = Path(directory)
    try:
        return any((d / name).is_file() for name in _CORE_NAMES)
    except OSError:
        return False


def hidden_env(env: dict, stage: Path) -> dict:
    """Environment with every native-loader channel pointing at nothing.

    Strips not just `<stage>/lib` but ANY search path that hosts a core library:
    scripts/local.py puts `<build>/<slug>/<config>/` on PATH (the assembly copy
    lives there), so a single fixed path would leave that back door open and the
    "must hard-fail without the native core" case would silently pass.
    """
    out = mc.clean_env(env)
    for var in ("PATH", "LIBRARY_PATH"):
        parts = [p for p in out.get(var, "").split(os.pathsep)
                 if p and not _same_path(p, str(stage / "lib")) and not _hosts_core(p)]
        if parts:
            out[var] = os.pathsep.join(parts)
        else:
            out.pop(var, None)
    return out


def resolve_fields(rec: dict) -> dict:
    """Flatten the record so manifest `checks` can name any emitted field."""
    fields = dict(rec)
    fields.setdefault("actual", "")
    return fields


def judge(case: dict, rec: dict) -> list:
    """Return a list of failure strings (empty == pass)."""
    if rec is None:
        return ["no NDJSON record for this case"]
    fails = []
    if rec.get("ok") is not True:
        fails.append(f"sample reported ok={rec.get('ok')!r}")
    fields = resolve_fields(rec)
    if "expected" in case and case["expected"] is not None:
        if fields.get("actual") != case["expected"]:
            fails.append(f"actual={fields.get('actual')!r} != expected={case['expected']!r}")
    if "code" in case and rec.get("err") != case["code"]:
        fails.append(f"err={rec.get('err')!r} != code={case['code']!r}")
    if "native-load" in case.get("requires", []):
        if not rec.get("lib") or not rec.get("version"):
            fails.append("lib/version fields empty")
    for chk in case.get("checks", []):
        field = chk["field"]
        val = fields.get(field)
        if "max" in chk:
            try:
                if float(val) > float(chk["max"]):
                    fails.append(f"{field}={val} > max={chk['max']}")
            except (TypeError, ValueError):
                fails.append(f"{field} missing or non-numeric ({val!r})")
        else:
            if str(val) != str(chk["equals"]):
                fails.append(f"{field}={val!r} != {chk['equals']!r}")
    return fails


# ── special run modes ─────────────────────────────────────────────────────────
def run_expect_exit(cmd, env, stage: Path, want: int,
                    hide: Sequence[Path] = (), guard_root: Path | None = None) -> list:
    """The core must be unreachable on *every* app-root channel for this check.

    Stripping loader environment variables is not enough once a sample owns a
    resolved bundle, so each `hide` directory is parked for the run and
    restored afterwards. Only directories under `guard_root` (default
    `samples/`) are parked: an arbitrary `--sample` directory outside that
    tree is deliberately left alone, so its E2E-03 run reports a visible
    `exit=0, expected 2` instead of renaming files the caller owns.
    Parking happens inside the `try`, so a failure part-way through still
    restores whatever was already parked.
    """
    guard_root = REPO_ROOT / "samples" if guard_root is None else Path(guard_root)
    parked: list = []
    try:
        for path in hide:
            path = Path(path)
            try:
                path.relative_to(guard_root)
            except ValueError:
                continue
            if not path.is_dir():
                continue
            stash = path.with_name(path.name + ".e2e-hidden")
            if stash.exists():
                shutil.rmtree(stash)
            path.rename(stash)
            parked.append((path, stash))
        r = invoke(cmd + ["--all", "--lib", LIB_MISSING], hidden_env(env, stage))
    finally:
        for path, stash in parked:
            try:
                if path.exists():
                    shutil.rmtree(path)
                stash.rename(path)
            except OSError as exc:  # never mask the original failure
                log(f"warning: could not restore {path}: {exc}")
    if r.returncode != want:
        tail = (r.stderr or "").strip().splitlines()
        detail = f"; stderr: {tail[-1][:200]}" if tail else ""
        return [f"exit={r.returncode}, expected {want}{detail}"]
    if parse_ndjson(r.stdout):
        return ["emitted NDJSON although native load must hard-fail"]
    return []


def run_lookup(cmd, env, stage: Path, plat: str, want: int) -> list:
    fails = []
    tmp = Path(tempfile.mkdtemp(prefix="kylinmask-libcopy-"))
    copy = tmp / lib_filename(plat)
    shutil.copy2(stage / "lib" / lib_filename(plat), copy)
    try:
        r = invoke(cmd + ["--case", "E2E-34", "--lib", str(copy)], env)
        recs = parse_ndjson(r.stdout)
        if r.returncode != 0 or not recs:
            fails.append(f"explicit --lib run failed rc={r.returncode}")
        elif recs[0].get("lib") != str(copy):
            fails.append(f"lib={recs[0].get('lib')!r} != explicit copy {str(copy)!r}")
        r2 = invoke(cmd + ["--case", "E2E-34", "--lib", LIB_MISSING], env)
        if r2.returncode != want:
            fails.append(f"unresolvable run exit={r2.returncode}, expected {want}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return fails


# ── report ───────────────────────────────────────────────────────────────────
def write_junit(path: Path, lang: str, plat: str, results: list):
    suite = ET.Element("testsuite", name=f"e2e-{plat}-{lang}",
                       tests=str(len(results)))
    failures = 0
    skipped = 0
    for case, fails, skip_reason in results:
        tc = ET.SubElement(suite, "testcase", classname=f"e2e.{case['group']}",
                           name=case["id"] + " " + case["title"])
        if skip_reason:
            skipped += 1
            ET.SubElement(tc, "skipped", message=skip_reason)
        elif fails:
            failures += 1
            ET.SubElement(tc, "failure", message="; ".join(fails))
    suite.set("failures", str(failures))
    suite.set("skipped", str(skipped))
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)
    log(f"JUnit report: {path}")


def store_stage(version: str, plat: str) -> Path:
    """Pull the published SDK package and expose it as a flat install prefix.

    Store mode is the release gate's honesty check: nothing under the repo tree
    may contribute a library, header or loader path — the sample must work exactly
    as an external consumer of the published package does.
    """
    store_root = BUILD_ROOT / "store"
    pkg = store_root / "store" / "kylinmask" / version
    if not (pkg / "lib" / plat).is_dir():
        ka = os.environ.get("KYLINARTIFACTS_DIR") or str(REPO_ROOT.parent / "KylinArtifacts")
        kyart = Path(ka) / "scripts" / "kyart.py"
        if not kyart.is_file():
            sys.exit(f"error: --store needs KylinArtifacts (set KYLINARTIFACTS_DIR); "
                     f"{kyart} not found")
        cmd = [sys.executable, str(kyart), "pull", "--product", "kylinmask",
               "--version", version, "--platform", plat, "--store", str(store_root)]
        log(f"kyart pull: kylinmask {version} {plat}")
        if subprocess.run(cmd, text=True).returncode != 0:
            sys.exit(f"error: kyart pull failed for kylinmask {version} {plat}")
    if not (pkg / "lib" / plat).is_dir():
        sys.exit(f"error: store package has no lib/{plat}: {pkg}")

    flat = BUILD_ROOT / "store-stage" / version / plat
    for sub in ("lib", "include"):
        (flat / sub).mkdir(parents=True, exist_ok=True)

    def install(src: Path, dst: Path):
        # Re-running the gate must be idempotent even when the destination is
        # locked: on Windows a DLL loaded by another process (or an AV scan)
        # cannot be unlinked or overwritten, and `rmtree` on it fails the run
        # with WinError 5. The flat prefix is keyed by version+platform, so an
        # existing file is THE same published artefact — reuse it.
        try:
            shutil.copy2(src, dst)
        except PermissionError:
            if not dst.exists():
                raise
            log(f"reuse locked stage file: {dst.name}")

    def install_tree(src: Path, dst: Path):
        # Same idempotency rule for directory bundles (the iOS tarball ships
        # `KylinMask.xcframework` as a directory, not a flat file): an existing
        # tree in the version-keyed prefix is the same published artefact.
        if dst.exists():
            log(f"reuse locked stage tree: {dst.name}")
            return
        shutil.copytree(src, dst)

    for f in (pkg / "lib" / plat).iterdir():
        if f.is_dir():
            install_tree(f, flat / "lib" / f.name)
        elif f.is_file():
            install(f, flat / "lib" / f.name)
    inc = pkg / "include"
    if inc.is_dir():
        for f in inc.iterdir():
            if f.is_file():
                install(f, flat / "include" / f.name)
    return flat


def resolve_stage(args, plat: str) -> Path:
    """The stage a runner may link against: the build tree by default, the
    artifact store in store mode (no local build-tree fallback — a store-mode
    cell must never cite development bytes as release evidence)."""
    if args.store:
        return store_stage(args.store, plat)
    return stage_dir(args, plat)


def soak_check(stage: Path, plat: str, mib: int = 100) -> list:
    """Stream a 100 MiB payload through the C ABI and assert the framing invariants.

    Harness-level on purpose: it exercises the contract every wrapper shares
    without adding a 37th case id that each sample would have to emit.
    """
    import ctypes

    libpath = stage / "lib" / lib_filename(plat)
    if plat.startswith("windows"):
        try:
            os.add_dll_directory(str(libpath.parent))
        except OSError:
            pass
    lib = ctypes.CDLL(str(libpath))
    lib.kylinmask_create.restype = ctypes.c_void_p
    lib.kylinmask_create.argtypes = [ctypes.c_char_p, ctypes.c_size_t,
                                     ctypes.POINTER(ctypes.c_int32)]
    lib.kylinmask_stream_create.restype = ctypes.c_void_p
    lib.kylinmask_stream_create.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int32)]
    for name in ("kylinmask_stream_push", "kylinmask_stream_finish"):
        getattr(lib, name).restype = ctypes.c_void_p
        getattr(lib, name).argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t] \
            if name.endswith("push") else [ctypes.c_void_p]
    lib.kylinmask_free_string.argtypes = [ctypes.c_void_p]
    lib.kylinmask_stream_destroy.argtypes = [ctypes.c_void_p]
    lib.kylinmask_destroy.argtypes = [ctypes.c_void_p]

    fails = []
    err = ctypes.c_int32(0)
    engine = lib.kylinmask_create(None, 0, ctypes.byref(err))
    if not engine:
        return [f"kylinmask_create failed (err={err.value})"]
    stream = lib.kylinmask_stream_create(engine, ctypes.byref(err))
    if not stream:
        lib.kylinmask_destroy(engine)
        return [f"kylinmask_stream_create failed (err={err.value})"]

    phone = b"13812345678"
    filler = b"a" * (1024 * 1024 - len(phone))
    block = phone + filler
    out_len = 0
    masked = 0
    try:
        for i in range(mib):
            for off in range(0, len(block), 64 * 1024):
                piece = block[off:off + 64 * 1024]
                p = lib.kylinmask_stream_push(stream, piece, len(piece))
                text = ctypes.cast(p, ctypes.c_char_p).value or b""
                out_len += len(text)
                masked += text.count(b"138****")
                lib.kylinmask_free_string(p)
        p = lib.kylinmask_stream_finish(stream)
        text = ctypes.cast(p, ctypes.c_char_p).value or b""
        out_len += len(text)
        masked += text.count(b"138****")
        lib.kylinmask_free_string(p)
    finally:
        lib.kylinmask_stream_destroy(stream)
        lib.kylinmask_destroy(engine)
    want = mib * 1024 * 1024
    if out_len != want:
        fails.append(f"streamed {out_len} bytes, expected {want}")
    if masked < mib:
        fails.append(f"masked {masked} phones, expected >= {mib}")
    return fails


def _load_report_rows(path: Path) -> list:
    if path.suffix.lower() == ".md" or not path.is_file():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("rows", [])
    except (json.JSONDecodeError, OSError):
        return []


def write_report(path: Path, plat: str, per_lang: dict, soak: list | None):
    """Emit the per-run matrix report consumed as a CI artifact.

    JSON reports merge by language: `build.py test` invokes the runner once per
    language, so each call must extend the same matrix rather than replace it.
    """
    rows = {r["language"]: r for r in
            _load_report_rows(path) if r.get("platform") == plat}
    for lang, n in per_lang.items():
        rows[lang] = {"language": lang, "platform": plat, "passed": n["passed"],
                      "failed": n["failed"], "skipped": n["skipped"], "total": n["total"]}
    rows = [rows[k] for k in sorted(rows)]
    payload = {"platform": plat, "soak": soak,
               "rows": rows,
               "totals": {k: sum(r[k] for r in rows) for k in
                          ("passed", "failed", "skipped", "total")}}
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".md":
        lines = ["| language | platform | passed | failed | skipped | total |",
                 "| --- | --- | --- | --- | --- | --- |"]
        for r in rows:
            lines.append(f"| {r['language']} | {r['platform']} | {r['passed']} | "
                         f"{r['failed']} | {r['skipped']} | {r['total']} |")
        t = payload["totals"]
        lines.append(f"| **total** | {plat} | **{t['passed']}** | {t['failed']} | "
                     f"{t['skipped']} | {t['total']} |")
        if soak is not None:
            lines.append("")
            lines.append(f"Nightly 100 MiB stream soak: {'PASS' if not soak else 'FAIL'}"
                         + ("" if not soak else " — " + "; ".join(soak)))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    log(f"matrix report: {path}")


# ── mobile platforms: instrumented suites ────────────────────────────────────
# Desktop samples emit NDJSON from a CLI. Mobile proof is an XCTest / instrumented
# suite that runs the SAME manifest on a simulator/emulator, so the runner drives
# the platform toolchain instead of the NDJSON loop below.
def mobile_skip(args, lang, plat, reason):
    """Report a deferred mobile verification (non-strict) or fail (--strict)."""
    print(f"-- skip [{lang}] {plat}: {reason}")
    cases = load_manifest()["cases"]
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
    results = [(c, [] if not args.strict else [reason], reason) for c in cases]
    if not args.strict:
        for c, _, r in results:
            print(f"SKIP {c['id']} {c['title']}: {r}")
    if args.junit:
        write_junit(Path(args.junit), lang, plat, results)
    if args.report:
        write_report(Path(args.report), plat, {lang: {
            "total": len(cases), "failed": 0 if not args.strict else len(cases),
            "skipped": 0 if args.strict else len(cases),
            "passed": 0}}, None)
    return 0 if not args.strict else 1


def mobile_results(args, manifest, failed_ids):
    """Per-case result tuples for a mobile suite that reported failing ids."""
    cases = manifest["cases"]
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
    elif not args.nightly:
        cases = [c for c in cases if not c.get("nightly")]
    results = []
    for case in cases:
        fails = [f"{case['id']} failed in the instrumented suite"] if case["id"] in failed_ids else []
        results.append((case, fails, None))
    return results


def report_mobile(args, lang, plat, results, failures, tail):
    total = len(results)
    skipped = sum(1 for _, _, r in results if r)
    print(f"\n==> [{lang}] {plat}: {total - failures - skipped}/{total} passed"
          f"{f', {skipped} skipped' if skipped else ''}")
    if failures and tail:
        print("    " + "\n    ".join(tail.splitlines()[-8:]))
    if args.junit:
        write_junit(Path(args.junit), lang, plat, results)
    sys.exit(0 if failures == 0 else 1)


def run_ios_swift(args, manifest):
    """XCTest on an iOS simulator, driven by samples/sampleIosSwiftTest.

    Inputs: the XCFramework packaged from the device + simulator static slices
    (`scripts/build.py package --platform ios-arm64`). Everything generated at
    run time goes to the system temp folder, never the repo tree.
    """
    lang = "swift"
    plat = "ios-arm64"
    sample = (Path(args.sample).resolve() if args.sample
              else REPO_ROOT / "samples" / SAMPLES[(plat, lang)])
    stage = resolve_stage(args, plat)
    xcf = stage / "lib" / "KylinMask.xcframework"
    if not xcf.is_dir():
        return mobile_skip(args, lang, plat,
                           "store package has no KylinMask.xcframework — check the "
                           "published ios-arm64 tarball" if args.store else
                           f"no XCFramework at {xcf} — package it on a macOS builder")
    missing = [t for t in ("xcodegen", "xcodebuild", "xcrun") if tool_missing(t)]
    if missing:
        return mobile_skip(args, lang, plat,
                           "Apple toolchain missing: " + ", ".join(missing))

    work = Path(tempfile.mkdtemp(prefix="kylinmask-ios-"))
    frameworks = sample / "Frameworks"
    if frameworks.exists():
        shutil.rmtree(frameworks)
    frameworks.mkdir(parents=True)
    shutil.copytree(xcf, frameworks / xcf.name)
    # Single-source inputs (gitignored in the sample): the vendored C header and
    # the profiles the case engine loads from its bundle.
    shutil.copy2(REPO_ROOT / "wrappers" / "swift" / "Sources" / "CKylinMask"
                 / "include" / "kylinmask.h",
                 sample / "Support" / "CKylinMask" / "kylinmask.h")
    resources = sample / "Resources"
    resources.mkdir(exist_ok=True)
    for name in ("lite", "logger-v1"):
        shutil.copy2(REPO_ROOT / "configs" / "profiles" / f"{name}.json",
                     resources / f"{name}.json")

    proj_dir = work / "project"
    proj_dir.mkdir()
    log(f"xcodegen generate ({sample.name})")
    gen = invoke(tool_cmd("xcodegen") + ["generate", "--spec", str(sample / "project.yml"),
                                         "--project", str(proj_dir)],
                 os.environ.copy(), check=True)
    project = proj_dir / "sampleIosSwiftTest.xcodeproj"
    if not project.is_dir():
        sys.exit(f"error: xcodegen did not generate {project}\n{gen.stderr[-2000:]}")

    destination = os.environ.get("KYLINMASK_IOS_DESTINATION",
                                 "platform=iOS Simulator,name=iPhone 15")
    log(f"xcodebuild test ({destination})")
    r = invoke(tool_cmd("xcodebuild") + [
        "test", "-project", str(project), "-scheme", "sampleIosSwiftTest",
        "-destination", destination, "-derivedDataPath", str(work / "DerivedData"),
        "CODE_SIGNING_ALLOWED=NO"], os.environ.copy())
    text = (r.stdout or "") + "\n" + (r.stderr or "")
    # The XCTest target reports one XCTFail per failing manifest id, e.g.
    # "E2E-04 ..." — collect every id mentioned on a failure line.
    fail_lines = [l for l in text.splitlines() if "failed" in l.lower() or "error:" in l.lower()]
    failed_ids = set(re.findall(r"E2E-\d{2}", "\n".join(fail_lines)))
    if r.returncode != 0 and not failed_ids:
        failed_ids = set(re.findall(r"E2E-\d{2}", text))
    results = mobile_results(args, manifest, failed_ids)
    failures = sum(1 for _, f, _ in results if f)
    report_mobile(args, lang, plat, results, failures, text)
    return 0


def _android_device_abi():
    """Measured ABI of the first attached device, or None when no adb/device."""
    if tool_missing("adb"):
        return None
    r = invoke(["adb", "shell", "getprop", "ro.product.cpu.abi"], os.environ.copy())
    if r.returncode != 0:
        return None
    abi = (r.stdout or "").strip()
    return abi or None


def _prepare_android_assets(sample, stage):
    """Copy the staged .so and the profiles the sample consumes (gitignored)."""
    so = stage / "lib" / "libkylinmask.so"
    dest = sample / "app" / "src" / "main" / "jniLibs" / "arm64-v8a" if \
        (sample / "app").is_dir() else sample / "android" / "app" / "src" / "main" / "jniLibs" / "arm64-v8a"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(so, dest / "libkylinmask.so")
    assets = sample / "app" / "src" / "main" / "assets" if \
        (sample / "app").is_dir() else sample / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name in ("lite", "logger-v1"):
        shutil.copy2(REPO_ROOT / "configs" / "profiles" / f"{name}.json",
                     assets / f"{name}.json")


def run_android_kotlin(args, manifest):
    lang, plat = "kotlin", "android-arm64"
    sample = (Path(args.sample).resolve() if args.sample
              else REPO_ROOT / "samples" / SAMPLES[(plat, lang)])
    stage = resolve_stage(args, plat)
    if not (stage / "lib" / "libkylinmask.so").is_file():
        return mobile_skip(args, lang, plat,
                           "store package has no libkylinmask.so — check the published "
                           "android-arm64 tarball" if args.store else
                           f"no libkylinmask.so at {stage} — build android-arm64 first")
    if tool_missing("gradle") and not (sample / "gradlew").exists():
        return mobile_skip(args, lang, plat, "gradle not on PATH and no gradlew in the sample")
    abi = _android_device_abi()
    if abi is None:
        return mobile_skip(args, lang, plat, "no adb device attached (adb missing or empty `adb devices`)")
    if abi != "arm64-v8a":
        return mobile_skip(args, lang, plat,
                           f"device ABI is {abi}; the published core is arm64-v8a only "
                           "(arm64 device/emulator required)")
    _prepare_android_assets(sample, stage)
    nightly = ["-Pandroid.testInstrumentationRunnerArguments.nightly=1"] if args.nightly else []
    log("gradle :app:connectedAndroidTest")
    r = invoke(tool_cmd("gradle") + [":app:connectedAndroidTest", "--no-daemon", *nightly],
               os.environ.copy(), cwd=sample)
    text = (r.stdout or "") + "\n" + (r.stderr or "")
    results_dir = sample / "app" / "build" / "outputs" / "androidTest-results" / "connected"
    failed_ids = set()
    for xml in results_dir.rglob("*.xml") if results_dir.is_dir() else []:
        try:
            root = ET.parse(xml).getroot()
        except ET.ParseError:
            continue
        for case in root.iter("testcase"):
            bad = [c for c in case if c.tag in ("failure", "error")]
            if bad:
                failed_ids |= set(re.findall(r"E2E-\d{2}", " ".join((b.text or "") for b in bad)))
    if r.returncode != 0 and not failed_ids:
        failed_ids = set(re.findall(r"E2E-\d{2}", text))
    results = mobile_results(args, manifest, failed_ids)
    report_mobile(args, lang, plat, results, sum(1 for _, f, _ in results if f), text)


def run_android_dart(args, manifest):
    lang, plat = "dart", "android-arm64"
    sample = (Path(args.sample).resolve() if args.sample
              else REPO_ROOT / "samples" / SAMPLES[(plat, lang)])
    stage = resolve_stage(args, plat)
    if not (stage / "lib" / "libkylinmask.so").is_file():
        return mobile_skip(args, lang, plat,
                           "store package has no libkylinmask.so — check the published "
                           "android-arm64 tarball" if args.store else
                           f"no libkylinmask.so at {stage} — build android-arm64 first")
    if tool_missing("flutter"):
        return mobile_skip(args, lang, plat, "flutter not on PATH")
    abi = _android_device_abi()
    if abi is None:
        return mobile_skip(args, lang, plat, "no adb device attached")
    if abi != "arm64-v8a":
        return mobile_skip(args, lang, plat,
                           f"device ABI is {abi}; the published core is arm64-v8a only")

    # Flutter app layout: android/app + assets/ at the package root.
    so_dir = sample / "android" / "app" / "src" / "main" / "jniLibs" / "arm64-v8a"
    so_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(stage / "lib" / "libkylinmask.so", so_dir / "libkylinmask.so")
    assets = sample / "assets"
    assets.mkdir(exist_ok=True)
    for name in ("lite", "logger-v1"):
        shutil.copy2(REPO_ROOT / "configs" / "profiles" / f"{name}.json",
                     assets / f"{name}.json")

    devices = invoke(["adb", "devices"], os.environ.copy())
    serial = next((l.split("\t")[0] for l in (devices.stdout or "").splitlines()[1:]
                   if l.strip().endswith("device")), None)
    define = ["--dart-define=KYLINMASK_E2E_NIGHTLY=1"] if args.nightly else []
    log("flutter test integration_test/e2e_test.dart")
    r = invoke(tool_cmd("flutter") + ["test", "integration_test/e2e_test.dart",
                                      "-d", serial or "android", *define],
               os.environ.copy(), cwd=sample)
    text = (r.stdout or "") + "\n" + (r.stderr or "")
    fail_lines = [l for l in text.splitlines() if "fail" in l.lower() or "error" in l.lower()]
    failed_ids = set(re.findall(r"E2E-\d{2}", "\n".join(fail_lines)) or re.findall(r"E2E-\d{2}", text))
    results = mobile_results(args, manifest, failed_ids)
    report_mobile(args, lang, plat, results, sum(1 for _, f, _ in results if f), text)


OHOS_BUNDLE = "ai.kylinlab.kylinmask.sample"
OHOS_MODULE = "entry"
OHOS_TEST_MODULE = "entry_test"
# DevEco Studio installs the OHOS command line tools outside PATH; the runner
# finds them here when they are not exported (override with DEVECO_STUDIO).
DEVECO_STUDIO = Path(os.environ.get(
    "DEVECO_STUDIO", r"C:\Program Files\Huawei\DevEco Studio"))


def ohos_tool(name):
    """Absolute path of an OHOS command line tool, or None.

    Checks PATH first, then the DevEco install (hvigor/hdc/ohpm all ship there
    under different subtrees). Never returns a bare name, because invoke() would
    then fail with an unhelpful "not found" on a host that simply lacks the SDK.
    """
    found = shutil.which(name)
    if found:
        return found
    for sub in (("tools", "hvigor", "bin"), ("tools", "ohpm", "bin"),
                ("sdk", "default", "openharmony", "toolchains")):
        base = DEVECO_STUDIO.joinpath(*sub)
        for ext in ("", ".exe", ".bat", ".cmd"):
            cand = base / (name + ext)
            if cand.is_file():
                return str(cand)
    return None


def _ohos_targets():
    """Attached OHOS devices/emulators, as reported by `hdc list targets`.

    A count of 0 is the skip reason recorded for the on-device suite, so this is
    measured rather than assumed.
    """
    hdc = ohos_tool("hdc")
    r = invoke([hdc, "list", "targets"], os.environ.copy())
    out = (r.stdout or "").strip()
    # `hdc list targets` prints "[Empty]" when nothing is connected.
    if not out or out.startswith("[Empty]"):
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


def run_ohos_arkts(args, manifest):
    """hypium (ohosTest) suite on an OHOS device, driven by sampleOhosArkTsTest.

    Inputs: the staged ohos-arm64 core and the NAPI bridge
    (`build/ohos-arm64/release/pkg/arkts/arm64-v8a/libkylinmask_napi.so`, built by
    `build.py build --platform ohos-arm64 --lang arkts`). Everything generated at
    run time stays under build/ or the system temp folder — never the repo tree.
    """
    lang, plat = "arkts", "ohos-arm64"
    sample = (Path(args.sample).resolve() if args.sample
              else REPO_ROOT / "samples" / SAMPLES[(plat, lang)])
    stage = resolve_stage(args, plat)
    if not (stage / "lib" / "libkylinmask.so").is_file():
        return mobile_skip(args, lang, plat,
                           "store package has no libkylinmask.so — check the published "
                           "ohos-arm64 tarball" if args.store else
                           f"no libkylinmask.so at {stage} — build ohos-arm64 first")
    bridge = (BUILD_ROOT / plat / "release" / "pkg" / "arkts" / "arm64-v8a"
              / "libkylinmask_napi.so")
    if not bridge.is_file():
        # Thin wrapper glue: even in store mode the NAPI bridge is built from
        # source (it is not part of the published core package).
        return mobile_skip(args, lang, plat,
                           f"no NAPI bridge at {bridge} — build the thin wrapper with "
                           "`build.py build --platform ohos-arm64 --lang arkts`")
    missing = [t for t in ("hvigorw", "hdc") if ohos_tool(t) is None]
    if missing:
        return mobile_skip(args, lang, plat,
                           "DevEco command line tools missing: " + ", ".join(missing))
    targets = _ohos_targets()
    if not targets:
        return mobile_skip(args, lang, plat,
                           "no OHOS device/emulator attached (`hdc list targets` "
                           "reported 0 targets; an arm64 device or emulator is required)")
    log(f"OHOS targets: {', '.join(targets)}")

    # Single-source inputs (gitignored in the sample): the NAPI bridge goes where
    # the HAP loader looks for native code; the profiles go into BOTH rawfile
    # roots — AppScope's is app-level (what the hypium suite's app context reads)
    # and entry's is module-level (what the ArkUI page reads).
    libs = sample / "entry" / "libs" / "arm64-v8a"
    libs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(bridge, libs / "libkylinmask_napi.so")
    for raw_dir in (sample / "AppScope" / "resources" / "rawfile",
                    sample / "entry" / "src" / "main" / "resources" / "rawfile"):
        raw_dir.mkdir(parents=True, exist_ok=True)
        for name in ("lite", "logger-v1"):
            shutil.copy2(REPO_ROOT / "configs" / "profiles" / f"{name}.json",
                         raw_dir / f"{name}.json")
        # The on-device fixture conformance suite (ohosTest FixtureConformance)
        # reads the same canonical case set the desktop conformance gate uses.
        (raw_dir / "fixtures").mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / "test" / "fixtures" / "cases.json",
                     raw_dir / "fixtures" / "cases.json")

    hvigor = ohos_tool("hvigorw")
    hdc = ohos_tool("hdc")
    env = os.environ.copy()
    # hypium is a devDependency of the sample (fetched from the OHPM registry); a
    # missing ohpm is not fatal — the deps may already be in oh_modules.
    ohpm = ohos_tool("ohpm")
    if ohpm:
        log("ohpm install --all")
        invoke([ohpm, "install", "--all"], env, cwd=sample)

    outputs = sample / "entry" / "build" / "default" / "outputs"
    text = ""
    haps = []
    for target in ("default", "ohosTest"):
        log(f"hvigorw assembleHap ({OHOS_MODULE}@{target})")
        r = invoke([hvigor, "assembleHap", "--mode", "module",
                    "-p", f"module={OHOS_MODULE}@{target}", "-p", "product=default",
                    "-p", "buildMode=debug", "--no-daemon"], env, cwd=sample)
        text += f"\n== {target} rc={r.returncode} ==\n" + (r.stdout or "") + (r.stderr or "")
        target_haps = sorted((outputs / target).glob("*.hap"))
        if r.returncode != 0 or not target_haps:
            # A missing HAP means nothing ran: report every scheduled case as
            # failed so a broken build can never look like a pass.
            report_mobile(args, lang, plat,
                          mobile_results(args, manifest,
                                         {c["id"] for c in manifest["cases"]}),
                          len(manifest["cases"]), text)
        haps.extend(target_haps)

    for hap in haps:
        log(f"hdc install {hap.name}")
        install = invoke([hdc, "install", "-r", str(hap)], env)
        text += "\n" + (install.stdout or "") + (install.stderr or "")

    nightly = ["-s", "nightly", "1"] if args.nightly else []
    log(f"aa test ({OHOS_TEST_MODULE} / OpenHarmonyTestRunner)")
    t = invoke([hdc, "shell", "aa", "test",
                "-b", OHOS_BUNDLE, "-m", OHOS_TEST_MODULE,
                "-s", "unittest", "OpenHarmonyTestRunner",
                "-s", "timeout", "20000", *nightly], env)
    text += "\n" + (t.stdout or "") + (t.stderr or "")
    # hypium prints one line per test with the E2E id in its name; a failing test
    # is the only place an id must be attributed, so look at failure lines first.
    fail_lines = [l for l in text.splitlines()
                  if "fail" in l.lower() or "error" in l.lower() or "assert" in l.lower()]
    failed_ids = set(re.findall(r"E2E-\d{2}", "\n".join(fail_lines))
                     or re.findall(r"E2E-\d{2}", text))
    results = mobile_results(args, manifest, failed_ids)
    report_mobile(args, lang, plat, results, sum(1 for _, f, _ in results if f), text)


def run_mobile(args, plat, manifest):
    langs = [l for l in args.lang if l in MOBILE_PLATFORMS[plat]]
    unsupported = [l for l in args.lang if l not in MOBILE_PLATFORMS[plat]]
    for lang in unsupported:
        print(f"-- skip [{lang}] {plat}: no instrumented suite for this pairing")
    if not langs:
        sys.exit(f"error: no sample for {plat} among {', '.join(args.lang)}")
    if plat == "ios-arm64":
        return run_ios_swift(args, manifest)
    if plat == "android-arm64" and "kotlin" in langs:
        return run_android_kotlin(args, manifest)
    if plat == "android-arm64" and "dart" in langs:
        return run_android_dart(args, manifest)
    if plat == "ohos-arm64" and "arkts" in langs:
        return run_ohos_arkts(args, manifest)
    return mobile_skip(args, langs[0], plat, "instrumented suite not implemented")


def main():
    # The harness prints case payloads verbatim; a cp936 console would abort the
    # report on the first non-GBK character.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--lang", nargs="+", required=True, help="sample language(s)")
    p.add_argument("--platform", default=None, help="platform slug (default: host)")
    p.add_argument("--case", action="append", default=[], help="run only this case id")
    p.add_argument("--all", action="store_true", help="run the whole (fast) profile")
    p.add_argument("--nightly", action="store_true", help="include nightly cases")
    p.add_argument("--junit", default=None, help="JUnit XML output path")
    p.add_argument("--sample", default=None, help="override the sample directory")
    p.add_argument("--stage", default=None, help="override the install prefix")
    p.add_argument("--no-build", action="store_true", help="reuse an existing sample build")
    p.add_argument("--strict", action="store_true", help="missing toolchain/sample is a failure")
    p.add_argument("--store", default=None,
                   help="store mode: pull this published version from KylinArtifacts")
    p.add_argument("--report", default=None, help="write the matrix report (.json or .md)")
    args = p.parse_args()
    if args.case and args.all:
        sys.exit("error: --case and --all are mutually exclusive")

    plat = args.platform or host_platform()
    if plat in MOBILE_PLATFORMS:
        # Instrumented suite (XCTest / connectedAndroidTest / ohosTest) — the
        # NDJSON CLI loop below cannot run on a simulator/emulator.
        sys.exit(run_mobile(args, plat, load_manifest()))
    stage = resolve_stage(args, plat)
    lib = stage / "lib" / lib_filename(plat)
    if not lib.is_file():
        sys.exit(f"error: native core not staged: {lib} — run `scripts/build.py build`, "
                 f"pass --stage, or use --store <version>")
    staged = mc.stage_modules(stage, plat, lib)
    log("staged %s (sha256 %s)" % (staged["modules"]["kylinmask"]["path"],
                                   staged["modules"]["kylinmask"]["sha256"]))

    manifest = load_manifest()
    cases = manifest["cases"]
    if args.case:
        wanted = set(args.case)
        cases = [c for c in cases if c["id"] in wanted]
        unknown = wanted - {c["id"] for c in cases}
        if unknown:
            sys.exit(f"error: unknown case id(s): {', '.join(sorted(unknown))}")
    elif not args.nightly:
        cases = [c for c in cases if not c.get("nightly")]

    results = []
    failures = 0
    per_lang = {}
    for lang in args.lang:
        lang_start = len(results)
        sample = (Path(args.sample).resolve() if args.sample
                  else REPO_ROOT / "samples" / SAMPLES.get((plat, lang), ""))
        if not sample.is_dir():
            msg = f"no sample scheduled for {plat}/{lang} (expected {sample})"
            print(f"-- skip [{lang}] — {msg}")
            if args.strict:
                results.extend((c, [msg], None) for c in cases)
                failures += len(cases)
            else:
                results.extend((c, [], msg) for c in cases)
            continue
        missing = missing_toolchain(lang)
        if missing:
            msg = f"toolchain missing: {', '.join(missing)}"
            print(f"-- skip [{lang}] — {msg}")
            if args.strict:
                results.extend((c, [msg], None) for c in cases)
                failures += len(cases)
            else:
                results.extend((c, [], msg) for c in cases)
            continue

        caps = capabilities(plat, lang)
        wanted_cases = [c for c in cases if applicable(c, caps)]
        skipped_cases = [c for c in cases if not applicable(c, caps)]

        builder = BUILDERS[lang]
        built = builder(plat, sample, stage, args.no_build)
        cmd = built if isinstance(built, list) else [str(built)]
        env = run_env(plat, stage)
        log(f"run [{lang}] {sample.name}")
        single = args.case[0] if len(args.case) == 1 else None
        if single and cases[0].get("run", {}).get("mode", "sample") == "sample":
            rc, records = run_one(cmd, env, single)
        else:
            rc, records = run_sample(cmd, env)
        if rc in (2, 3):
            sys.exit(f"error: [{lang}] sample exited {rc} (native/ABI failure or misuse)")
        by_id = {r.get("case"): r for r in records}

        for case in wanted_cases:
            mode = case.get("run", {}).get("mode", "sample")
            if mode == "expect_exit":
                fails = run_expect_exit(cmd, env, stage, case["run"]["exit"],
                                        hide=app_root_bundles(sample, plat))
            elif mode == "lookup":
                fails = run_lookup(cmd, env, stage, plat, case["run"]["exit"])
            elif mode == "all":
                ids = [r.get("case") for r in records]
                want_ids = [c["id"] for c in manifest["cases"]]
                fails = ([] if ids == want_ids
                         else [f"records/order mismatch: got {len(ids)} records, "
                               f"expected {len(want_ids)} in manifest order"])
            else:
                fails = judge(case, by_id.get(case["id"]))
            if fails:
                failures += 1
                print(f"FAIL {case['id']} {case['title']}: {'; '.join(fails)}")
            results.append((case, fails, None))
        for case in skipped_cases:
            reason = "requires: " + ", ".join(case.get("requires", []))
            results.append((case, [], f"{reason} (not supported by {lang})"))
        n = len(results) - lang_start
        per_lang[lang] = {
            "total": n,
            "failed": sum(1 for _, f, _ in results[lang_start:] if f),
            "skipped": sum(1 for _, _, r in results[lang_start:] if r),
            "passed": sum(1 for _, f, r in results[lang_start:] if not f and not r),
        }

    soak = None
    if args.nightly and not args.case:
        soak = soak_check(stage, plat)
        print(f"==> [soak] {plat}: 100 MiB stream: "
              + ("PASS" if not soak else "FAIL — " + "; ".join(soak)))
        if soak:
            failures += 1

    total = len(results)
    skipped = sum(1 for _, _, reason in results if reason)
    print(f"\n==> [{', '.join(args.lang)}] {plat}: {total - failures - skipped}/{total} passed"
          f"{f', {skipped} skipped' if skipped else ''}")
    if args.junit:
        write_junit(Path(args.junit), "+".join(args.lang), plat, results)
    if args.report:
        write_report(Path(args.report), plat, per_lang, soak)
    sys.exit(0 if failures == 0 else 1)


if __name__ == "__main__":
    main()
