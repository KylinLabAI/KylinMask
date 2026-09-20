#!/usr/bin/env python3
"""package_bindings.py — package every language wrapper as a release asset.

The KylinArtifacts release contract treats SDK languages as an ASSET dimension
of ONE release (never separate products): each language package is published as

    kylinmask-<version>-<language>-<platform>.<ext>

with `<version>` the EXACT v-prefixed tag and `<platform>` a composite
`<language>-<platform>` label (or `<language>-any` for platform-independent
packages). The CI publish loops (ci.yml / release.yml) glob `kylinmask-*.tar.gz`
and strip the `kylinmask-<version>-` prefix, so composite labels flow through
unchanged — the platform string IS the filename suffix.

Asset matrix (mirrors AGENTS.md "Distribution Policy": wrappers ship binaries —
tarball / jar / XCFramework — with Rust and Go pinned to git tags as the
registry-forced source exceptions):

    language  asset                                form
    --------- ------------------------------------ -----------------------------
    cpp       (the native kylinmask-<v>-<plat>.tgz carries .h + .hpp + libs)
    rust      (no asset — consumers pin the git tag)
    python    kylinmask-<v>-python-any.tar.gz      ctypes package + test  (all-platform core libs bundled)
    dart      kylinmask-<v>-dart-any.tar.gz        pub package (dart:ffi over Rust core; all-platform core libs bundled)
    node      kylinmask-<v>-ts-any.tar.gz          npm pack (dist JS + gyp addon src; all-platform core libs bundled); `--lang node`
    js-lite   kylinmask-<v>-wasm-any.tar.gz         npm pack (WASM binding over Rust core; single .wasm); `--lang js-lite`
    java      kylinmask-<v>-java-any.tar.gz        JVM jar (pure Java JNA, server integration; all-platform core libs bundled); `--lang java`
    kotlin    kylinmask-<v>-kotlin-any.tar.gz      JVM jar (Kotlin facade over the Java binding, Android; all-platform core libs bundled); `--lang kotlin`
    go        kylinmask-<v>-go-any.tar.gz           cgo source + include/ + lib/<platform>/ (all platforms)
    swift     kylinmask-<v>-swift-any.zip           XCFramework (darwin x64/arm64 + ios arm64); `apple-universal` is non-compliant

Every `<language>-any` package bundles the core lib for ALL
platforms/architectures under `lib/<os>-<arch>/` plus `include/` plus the thin
wrapper source — the core is written once; each language is a thin wrapper. The
wrapper resolves the right core lib for the current runtime target at load /
build time, so the SDK user needs exactly one package per language. `js-lite` is
the WASM binding (no native core lib). The native
`kylinmask-<version>-<platform>.tar.gz` tarballs (built on per-OS runners, in
build/dist/) are collected at packaging time and exploded into each `-any`
package's `lib/<platform>/` + `include/`.

Usage:
    python3 scripts/package_bindings.py                          # all languages
    python3 scripts/package_bindings.py --version v0.1.0-rc1     # exact tag
    python3 scripts/package_bindings.py --lang python --lang go  # subset
    python3 scripts/package_bindings.py --platform darwin-arm64  # native platforms built

Every step is best-effort: a missing toolchain (npm/gradle/xcodebuild/...) or a
missing native tarball SKIPS that asset with a warning; pass --strict to fail
instead (CI runners that must cover a language).

Requirements: python3.8+ stdlib; npm/gradle/swift only for their languages.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WRAPPERS = REPO_ROOT / "wrappers"
OUT = REPO_ROOT / "build" / "dist"   # delivery staging root (OutputFolder §6.1)
PRODUCT = "kylinmask"


def host_platform():
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    if sys.platform.startswith("win"):
        return f"windows-{arch}"
    if sys.platform == "darwin":
        return f"darwin-{arch}"
    return f"linux-{arch}"


# wasm32 is a build-time-only platform slug (Engine §3), so cargo's wasm output
# gets its own tree instead of a host-specific one. MUST stay identical to
# scripts/local.py:WASM_TARGET_DIR — `test` and `package` then share one cargo
# cache instead of compiling the wasm twice into two trees.
WASM_TARGET_DIR = REPO_ROOT / "build" / "wasm32"

# Redirect cargo (the js-lite wasm build) into build/ so it never writes a second
# repo-root `target/` artifact root (OutputFolder §0 / §9 — "deleting, not
# ignoring"). build-wasm.mjs honours CARGO_TARGET_DIR. This is a hard assignment,
# not setdefault: an ambient CARGO_TARGET_DIR would silently resurrect the very
# root being removed — and with the /target/ gitignore rule gone it would show up
# in git status (same policy as scripts/package.py).
os.environ["CARGO_TARGET_DIR"] = str(WASM_TARGET_DIR)

LANGS = ["python", "dart", "node", "js-lite", "java", "kotlin", "go", "swift"]

# Apple platforms an XCFramework covers (label: swift-apple-universal).
SWIFT_UNIVERSAL_PLATFORMS = ["darwin-arm64", "darwin-x64", "ios-arm64"]


def _win_cmd(cmd):
    """On Windows, CreateProcess can only launch native PE images (.exe/.com)
    directly. Build wrappers like npm (npm.cmd), gradlew (.bat / extension-less
    shell script) and gradle must go through `cmd /c` — otherwise they raise
    FileNotFoundError / OSError 193. Route any non-.exe/.com tool through
    `cmd /c` so it runs like it does in an interactive shell. A genuinely
    missing toolchain (which() -> None) is left to raise so the caller can skip
    it best-effort."""
    if not cmd:
        return cmd
    if os.name == "nt":
        exe = shutil.which(cmd[0])
        if exe:
            if exe.lower().endswith((".exe", ".com")):
                return cmd
            return ["cmd", "/c", *cmd]
    return cmd


def run(cmd, cwd=None, env=None, check=True):
    cmd = _win_cmd([str(c) for c in cmd])
    print(f"==> {' '.join(cmd)}")
    try:
        r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env)
    except (FileNotFoundError, OSError) as e:
        if check:
            sys.exit(f"error: command not found: {' '.join(cmd)} — {e}")
        print(f"-- skip (tool not launchable): {' '.join(cmd)} — {e}")
        return 1
    if check and r.returncode != 0:
        sys.exit(f"error: command failed (rc={r.returncode}): {' '.join(cmd)}")
    return r.returncode


def have(tool):
    return shutil.which(tool) is not None


def read_version():
    text = (REPO_ROOT / "Cargo.toml").read_text(encoding="utf-8")
    section = text.split("[workspace.package]", 1)[1]
    return re.search(r'^version\s*=\s*"([^"]+)"', section, re.MULTILINE).group(1)


def find_native_tarball(version, plat):
    """The built native tarball for a platform — build/dist/ is the only place
    it is ever produced (OutputFolder §6.1).

    Deliberately no repo-root / `out/` fallback: both are dead roots left over
    from the `out/ -> build/dist/` migration, and matching one first would
    silently embed a stale native lib into the go/swift assets.
    """
    tgz = OUT / f"{PRODUCT}-{version}-{plat}.tar.gz"
    return tgz if tgz.is_file() else None


# The canonical native core platform slugs (the per-OS runner matrix). Used to
# tell a native core tarball (`kylinmask-<v>-<platform>.tar.gz`) apart from a
# language-binding asset (`kylinmask-<v>-<lang>-any.*`) when auto-discovering.
NATIVE_PLATFORMS = {
    "linux-x64", "darwin-x64", "darwin-arm64", "ios-arm64",
    "android-arm64", "ohos-arm64", "windows-x64",
}


def discover_native_tarballs(version):
    """Scan build/dist/ for every native core tarball present for `version`
    (`kylinmask-<version>-<platform>.tar.gz`, platform in NATIVE_PLATFORMS).
    Returns a sorted list of (platform, path). This is how a `-any` package
    learns which core libs are actually available: it bundles ALL of them (the
    SDK "bundle all AVAILABLE core libs" rule), and an empty result is a hard
    failure upstream (a core-less SDK package is useless)."""
    found = []
    prefix = f"{PRODUCT}-{version}-"
    if not OUT.is_dir():
        return found
    for p in sorted(OUT.glob(f"{prefix}*.tar.gz")):
        suffix = p.name[len(prefix):]
        plat = suffix[: -len(".tar.gz")] if suffix.endswith(".tar.gz") else suffix
        if plat in NATIVE_PLATFORMS:
            found.append((plat, p))
    return found


def extract_native(tarball, dest):
    """Extract a native tarball into dest/ (yields dest/lib + dest/include)."""
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tarball, "r:gz") as tf:
        tf.extractall(dest)


def stage_native(plat, version):
    """Extract a built native tarball into build/<plat>/release/stage/{lib,include}
    so host-side packaging (node-gyp / gradle) can find the native lib on a runner
    that only downloaded native tarballs instead of running `package --platform`.
    Returns True if a tarball was found and extracted."""
    tgz = find_native_tarball(version, plat)
    if tgz is None:
        return False
    dest = REPO_ROOT / "build" / plat / "release" / "stage"
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        native = Path(tmp) / "native"
        extract_native(tgz, native)
        for sub in ("lib", "include"):
            src = native / sub
            if not src.exists():
                continue
            dst = dest / sub
            dst.mkdir(parents=True, exist_ok=True)
            for item in src.iterdir():
                target = dst / item.name
                if item.is_dir():
                    shutil.copytree(item, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, target)
    return True


def bundle_native_libs(staging, platforms, version, lib_subdir="lib",
                        with_include=True):
    """Explode every built native tarball into `staging/<lib_subdir>/<platform>/`
    (+ once into `staging/include/`). Returns the number of platforms embedded.

    `platforms` is the *expected* set; when None, every native core tarball
    present in build/dist/ for `version` is bundled (auto-collect — the SDK
    "bundle all AVAILABLE core libs" rule). A missing expected tarball is
    skipped; the returned count is what actually got embedded, and a caller
    treats 0 as a hard failure (never ship a core-less `-any`).
    `<lib_subdir>` defaults to `lib` (the §6.2 layout) but is `native` for dart,
    which reserves `lib/` for its own source tree."""
    if platforms is None:
        platforms = [plat for plat, _ in discover_native_tarballs(version)]
    staging = Path(staging)
    lib_root = staging / lib_subdir
    lib_root.mkdir(parents=True, exist_ok=True)
    include_dir = staging / "include"
    embedded = 0
    for plat in platforms:
        tgz = find_native_tarball(version, plat)
        if tgz is None:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp) / "native"
            extract_native(tgz, native)
            dest_lib = lib_root / plat
            dest_lib.mkdir(parents=True, exist_ok=True)
            src_lib = native / "lib"
            if src_lib.exists():
                shutil.copytree(src_lib, dest_lib, dirs_exist_ok=True)
            if with_include and not include_dir.exists() \
                    and (native / "include").exists():
                shutil.copytree(native / "include", include_dir)
        embedded += 1
    return embedded


def tar_tree(src: Path, dest: Path, arc_root: str = "."):
    """Tar a directory's visible entries at the archive root (native-asset style).
    Skips bytecode caches and editor/IDE noise."""
    skip_names = {"__pycache__", ".pytest_cache", ".mypy_cache",
                  ".DS_Store", "node_modules", ".dart_tool"}
    with tarfile.open(dest, "w:gz") as tf:
        for entry in sorted(src.rglob("*")):
            rel = entry.relative_to(src)
            if any(part in skip_names for part in rel.parts):
                continue
            if entry.name.startswith("."):
                continue
            # recursive=False: each file/dir is added individually so the
            # skip_names filter actually applies (tarfile.add recurses by default).
            tf.add(entry, arcname=arc_root.rstrip("/") + "/" + str(rel)
                   if arc_root != "." else str(rel), recursive=False)


class Packer:
    def __init__(self, version, strict=False, platform=None, platforms=None):
        self.version = version
        self.strict = strict
        # The platform THIS run packages for: build.py passes its resolved
        # --platform, which under --allow-cross is NOT the host. Never re-derive
        # it from host_platform() — that would point the linker at another arch's
        # staged libs (Engine §4.2 / ScriptContract §6.2: the slug has exactly
        # one source, the caller).
        self.platform = platform or host_platform()
        # The multi-platform set used to bundle every target's core lib into each
        # `<language>-any` package (the SDK "one package per language, all
        # platforms inside" rule). None => auto-discover every native core
        # tarball present in build/dist/ for --version (the "bundle all AVAILABLE
        # core libs" rule); the caller (CI) normally omits --platform and lets
        # the consolidated packaging step gather all available libs.
        self.platforms = platforms
        self.produced = []
        self.skipped = []
        OUT.mkdir(parents=True, exist_ok=True)

    @property
    def release_dir(self):
        """build/<platform>/release — cargo + stage root of the packaged platform."""
        return REPO_ROOT / "build" / self.platform / "release"

    def asset_path(self, label, ext="tar.gz"):
        return OUT / f"{PRODUCT}-{self.version}-{label}.{ext}"

    def skip(self, lang, reason):
        print(f"-- skip [{lang}] — {reason}")
        self.skipped.append((lang, reason))

    def done(self, lang, path):
        print(f"==> packaged {path.name}")
        self.produced.append(path)

    def fail(self, lang, reason):
        # A core-less SDK package is useless — never emit one. Always fatal
        # (NOT gated by --strict): the package cannot work for any consumer, so
        # it must not reach QA/publish even on a best-effort local run.
        sys.exit(f"error: [{lang}] {reason} — aborting "
                 f"(a core-less SDK package is useless)")

    # ── platform-independent packages: ONE `-any`, all platforms' core libs ──
    def pack_python(self):
        src = WRAPPERS / "python"
        if not src.is_dir():
            return self.skip("python", f"{src} missing")
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            # stage wrapper contents at the archive root (kylinmask/ + README + …)
            for item in src.iterdir():
                if item.name == ".git":
                    continue
                target = staging / item.name
                if item.is_dir():
                    shutil.copytree(item, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, target)
            # bundle every platform's core lib under lib/<platform>/ + include/
            # (auto-collects all native tarballs present in build/dist/).
            if bundle_native_libs(staging, self.platforms, self.version) == 0:
                return self.fail("python",
                                 "no native core tarball available for any "
                                 "platform — cannot build a working package")
            dest = self.asset_path("python-any")
            tar_tree(staging, dest)
        self.done("python", dest)

    def pack_dart(self):
        src = WRAPPERS / "dart"
        if not (src / "pubspec.yaml").is_file():
            return self.skip("dart", f"{src}/pubspec.yaml missing")
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            for item in src.iterdir():
                if item.name == ".git":
                    continue
                target = staging / item.name
                if item.is_dir():
                    shutil.copytree(item, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, target)
            # dart reserves `lib/` for source, so the bundled core libs live under
            # `native/<platform>/` instead of the usual `lib/<platform>/`.
            if bundle_native_libs(staging, self.platforms, self.version,
                                  lib_subdir="native") == 0:
                return self.fail("dart",
                                 "no native core tarball available for any "
                                 "platform — cannot build a working package")
            dest = self.asset_path("dart-any")
            tar_tree(staging, dest)
        self.done("dart", dest)

    def pack_node(self):
        src = WRAPPERS / "node"
        if not (src / "package.json").is_file():
            return self.skip("node", f"{src}/package.json missing")
        if not have("npm"):
            return self.skip("node", "npm not on PATH")
        # The native lib is staged under build/<platform>/release/stage/lib
        # (OutputFolder §0); node-gyp must find the import lib there, not under a
        # repo-root target/. On a packaging runner that only downloaded native
        # tarballs, extract the host platform's tarball to stage it.
        if not (self.release_dir / "stage" / "lib").exists():
            stage_native(self.platform, self.version)
        staged_lib = self.release_dir / "stage" / "lib"
        node_env = os.environ.copy()
        node_env["KYLINMASK_LIB_DIR"] = str(staged_lib)
        if sys.platform.startswith("win"):
            node_env["PATH"] = str(staged_lib) + os.pathsep + node_env.get("PATH", "")
        run(["npm", "install"], cwd=src, env=node_env, check=self.strict)
        run(["npm", "run", "build"], cwd=src, env=node_env, check=self.strict)
        # Bundle every platform's core lib into the package (lib/<platform>/ +
        # include/) so the published npm tarball is universal; the NAPI addon is
        # compiled from these at the consumer's `npm install` (package.json
        # `install` script + binding.gyp bundled-lib fallback). These dirs are
        # gitignored in wrappers/node — they are pack-time artifacts.
        if bundle_native_libs(src, self.platforms, self.version) == 0:
            return self.fail("node",
                             "no native core tarball available for any platform "
                             "— cannot build a working NAPI addon")
        run(["npm", "pack", "--pack-destination", str(OUT)], cwd=src,
            check=self.strict)
        packed = OUT / f"kylinlab-kylinmask-{read_version()}.tgz"
        if not packed.is_file():
            # npm flattens the scope: @kylinlab/kylinmask -> kylinlab-kylinmask;
            # fall back to a glob in case the naming differs.
            cands = sorted(OUT.glob("kylinlab-*kylinmask-*.tgz"))
            if not cands:
                return self.skip("node", "npm pack produced no tarball")
            packed = cands[0]
        dest = self.asset_path("ts-any")
        shutil.move(str(packed), str(dest))
        self.done("node", dest)

    def pack_js_lite(self):
        src = WRAPPERS / "js-lite"
        if not (src / "package.json").is_file():
            return self.skip("js-lite", f"{src}/package.json missing")
        if not have("node"):
            return self.skip("js-lite", "node not on PATH")
        # The published package embeds the Rust core compiled to WebAssembly, so
        # the wasm artifact must be built (cargo + wasm-bindgen) before packing.
        rc = run(["node", "scripts/build-wasm.mjs"], cwd=src, check=self.strict)
        if rc != 0:
            return self.skip("js-lite", "wasm build failed (cargo/wasm-bindgen missing)")
        if not have("npm"):
            return self.skip("js-lite", "npm not on PATH")
        run(["npm", "install"], cwd=src, check=self.strict)
        run(["npm", "pack", "--pack-destination", str(OUT)], cwd=src,
            check=self.strict)
        cands = sorted(OUT.glob("kylinlab-*kylinmask-lite-*.tgz"))
        if not cands:
            return self.skip("js-lite", "npm pack produced no tarball")
        dest = self.asset_path("wasm-any")
        shutil.move(str(cands[0]), str(dest))
        self.done("js-lite", dest)

    def pack_java(self):
        src = WRAPPERS / "java"
        if not (src / "build.gradle.kts").is_file():
            return self.skip("java", f"{src}/build.gradle.kts missing")
        gradlew = src / "gradlew"
        exe = [str(gradlew)] if gradlew.exists() else (
            ["gradle"] if have("gradle") else None)
        if exe is None:
            return self.skip("java", "gradlew/gradle not on PATH")
        # `-Pk=v` — Gradle reads a bare `-Pk v` value as a task name.
        if not (self.release_dir / "stage" / "lib").exists():
            stage_native(self.platform, self.version)
        run(exe + ["assemble",
                   "-PkylinmaskLibDir=" + str(self.release_dir / "stage" / "lib"),
                   "--no-daemon"],
            cwd=src, check=self.strict)
        jars = sorted((src / "build" / "libs").glob("*.jar"))
        if not jars:
            return self.skip("java", "gradle assemble produced no jars")
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            # bundle every platform's core lib under lib/<platform>/ + include/
            embedded = bundle_native_libs(staging, self.platforms, self.version)
            if embedded == 0:
                self.fail("java", "no native core tarball available for any "
                                   "platform — a jar without the core lib is useless")
            for j in jars:
                shutil.copy2(j, staging / j.name)
            dest = self.asset_path("java-any")
            with tarfile.open(dest, "w:gz") as tf:
                for entry in sorted(staging.iterdir()):
                    tf.add(entry, arcname=entry.name)
        self.done("java", dest)

    def pack_kotlin(self):
        src = WRAPPERS / "kotlin"
        if not (src / "build.gradle.kts").is_file():
            return self.skip("kotlin", f"{src}/build.gradle.kts missing")
        gradlew = src / "gradlew"
        exe = [str(gradlew)] if gradlew.exists() else (
            ["gradle"] if have("gradle") else None)
        if exe is None:
            return self.skip("kotlin", "gradlew/gradle not on PATH")
        # `-Pk=v` — Gradle reads a bare `-Pk v` value as a task name.
        if not (self.release_dir / "stage" / "lib").exists():
            stage_native(self.platform, self.version)
        run(exe + ["assemble",
                   "-PkylinmaskLibDir=" + str(self.release_dir / "stage" / "lib"),
                   "--no-daemon"],
            cwd=src, check=self.strict)
        jars = sorted((src / "build" / "libs").glob("*.jar"))
        if not jars:
            return self.skip("kotlin", "gradle assemble produced no jars")
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            # bundle every platform's core lib under lib/<platform>/ + include/
            # (the kotlin module compiles the java sources via sourceSets, so this
            # jar is self-contained for Android consumers: Kotlin facade + JNA glue)
            embedded = bundle_native_libs(staging, self.platforms, self.version)
            if embedded == 0:
                self.fail("kotlin", "no native core tarball available for any "
                                     "platform — a jar without the core lib is useless")
            for j in jars:
                shutil.copy2(j, staging / j.name)
            dest = self.asset_path("kotlin-any")
            with tarfile.open(dest, "w:gz") as tf:
                for entry in sorted(staging.iterdir()):
                    tf.add(entry, arcname=entry.name)
        self.done("kotlin", dest)

    # ── link-time packages (embed ALL platforms' native bits in one -any) ────
    def pack_go(self):
        if not (WRAPPERS / "go" / "go.mod").is_file():
            return self.skip("go", "wrappers/go has no go.mod")
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            shutil.copytree(WRAPPERS / "go", staging / "go",
                            ignore=shutil.ignore_patterns(".git"))
            lib_root = staging / "lib"
            lib_root.mkdir()
            include_dir = staging / "include"
            embedded = 0
            for plat in (self.platforms
                         or [p for p, _ in discover_native_tarballs(self.version)]):
                tgz = find_native_tarball(self.version, plat)
                if tgz is None:
                    self.skip(f"go/{plat}", f"native tarball for {plat} not built")
                    continue
                with tempfile.TemporaryDirectory() as tmp:
                    native = Path(tmp) / "native"
                    extract_native(tgz, native)
                    dest_lib = lib_root / plat
                    dest_lib.mkdir(parents=True, exist_ok=True)
                    src_lib = native / "lib"
                    if src_lib.exists():
                        shutil.copytree(src_lib, dest_lib, dirs_exist_ok=True)
                    if not include_dir.exists() and (native / "include").exists():
                        shutil.copytree(native / "include", include_dir)
                embedded += 1
            if embedded == 0:
                self.fail("go", "no native core tarball available for any "
                               "platform — a go package without the core lib "
                               "is useless")
                return
            dest = self.asset_path("go-any")
            with tarfile.open(dest, "w:gz") as tf:
                for entry in sorted(staging.iterdir()):
                    tf.add(entry, arcname=entry.name)
            self.done("go", dest)

    def pack_swift(self):
        src = WRAPPERS / "swift"
        if not (src / "Package.swift").is_file():
            return self.skip("swift", f"{src}/Package.swift missing")
        if not have("xcodebuild"):
            return self.skip("swift", "xcodebuild not on PATH (XCFramework)")
        libs = []
        for plat in SWIFT_UNIVERSAL_PLATFORMS:
            if self.platforms is not None and plat not in self.platforms:
                continue
            tgz = find_native_tarball(self.version, plat)
            if tgz is None:
                self.skip(f"swift/{plat}", f"native tarball for {plat} not built")
                continue
            libs.append((plat, tgz))
        if not libs:
            return self.fail("swift", "no Apple native tarball available — "
                                     "an XCFramework without the core lib is useless")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            args = ["xcodebuild", "-create-xcframework"]
            # xcodebuild rejects two slices of the same OS ("macos-arm64 and
            # macos-x86_64 represent two equivalent library definitions"), so
            # same-OS archs are merged into one fat lib with lipo first — one
            # -library per OS family.
            families: dict[str, list] = {}
            for plat, tgz in libs:
                families.setdefault(plat.split("-")[0], []).append((plat, tgz))
            for family, members in families.items():
                inputs = []
                for plat, tgz in members:
                    native = tmp / plat
                    extract_native(tgz, native)
                    inputs.append(str(native / "lib" / "libkylinmask.a"))
                if len(inputs) > 1 and not have("lipo"):
                    return self.skip("swift", f"lipo not on PATH (needed to "
                                              f"merge {family} slices)")
                merged = tmp / family / "lib"
                merged.mkdir(parents=True, exist_ok=True)
                out = merged / "libkylinmask.a"
                if len(inputs) == 1:
                    shutil.copy2(inputs[0], out)
                else:
                    run(["lipo", "-create", "-output", str(out), *inputs],
                        check=self.strict)
                args += ["-library", str(out),
                         "-headers", str(tmp / members[0][0] / "include")]
            xc = tmp / "KylinMask.xcframework"
            args += ["-output", str(xc)]
            run(args, check=self.strict)
            zpath = self.asset_path("swift-any", ext="zip")
            with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(xc.rglob("*")):
                    zf.write(p, p.relative_to(tmp))
            self.done("swift", zpath)

    # ── policy notes (no asset by design) ────────────────────────────────────
    @staticmethod
    def note(lang, why):
        print(f"-- note [{lang}] — {why}")


def main():
    ap = argparse.ArgumentParser(
        description="Package KylinMask language wrappers as release assets "
                    "(kylinmask-<version>-<language>-<platform>).")
    ap.add_argument("--version", default=None,
                    help="the EXACT v-prefixed tag (e.g. v0.1.0-rc1); "
                         "default: v<Cargo.toml version>")
    ap.add_argument("--lang", action="append", default=None,
                    choices=LANGS,
                    help="subset to package (repeatable; default: all)")
    ap.add_argument("--platform", action="append", default=None,
                    help="expected native platforms to bundle (repeatable; a value "
                         "may be a comma-separated list). When omitted, EVERY native "
                         "core tarball present in build/dist/ for --version is "
                         "bundled (auto-collect); a package with zero native core "
                         "libs fails. CI normally omits this and lets the "
                         "consolidated packaging step gather all available libs")
    ap.add_argument("--allow-cross", action="store_true",
                    help="accepted for CLI parity with build.py — has no effect "
                         "here (this script only packages already-built tarballs)")
    ap.add_argument("--strict", action="store_true",
                    help="fail instead of skipping an unpkgable language")
    args = ap.parse_args()

    version = args.version or f"v{read_version()}"
    if not version.startswith("v"):
        version = f"v{version}"
    langs = args.lang or LANGS
    # `--platform` is the *expected* set to bundle. When omitted, the package
    # step auto-discovers every native core tarball present in build/dist/ for
    # --version (the SDK "bundle all AVAILABLE core libs" rule) and fails if
    # none are found — never emit a core-less `-any`.
    if args.platform:
        platforms = [p for el in args.platform for p in el.split(",") if p]
    else:
        platforms = None
    # The platform being BUILT on this host — a single slug. A packaging runner
    # compiles the addon for its OWN host arch, so derive it from the host, never
    # from the multi-platform `platforms` list (which contains every target).
    build_platform = host_platform()

    Packer.note("cpp", "no separate asset — the native tarball already "
                       "carries .h + .hpp + libs")
    Packer.note("rust", "no asset — consumers pin the git tag (AGENTS.md "
                        "Distribution Policy)")

    pk = Packer(version, strict=args.strict, platform=build_platform,
                platforms=platforms)
    for lang in langs:
        print(f"\n=== package [{lang}] ===")
        if lang == "python":
            pk.pack_python()
        elif lang == "dart":
            pk.pack_dart()
        elif lang == "node":
            pk.pack_node()
        elif lang == "js-lite":
            pk.pack_js_lite()
        elif lang == "java":
            pk.pack_java()
        elif lang == "kotlin":
            pk.pack_kotlin()
        elif lang == "go":
            pk.pack_go()
        elif lang == "swift":
            pk.pack_swift()

    print("\n==> binding packaging done.")
    if pk.produced:
        print("    assets:")
        for p in pk.produced:
            print(f"      {p.name}")
    if pk.skipped:
        print("    skipped:")
        for lang, why in pk.skipped:
            print(f"      {lang}: {why}")
    if args.strict and pk.skipped:
        sys.exit("error: --strict set and some languages were skipped")


if __name__ == "__main__":
    main()
