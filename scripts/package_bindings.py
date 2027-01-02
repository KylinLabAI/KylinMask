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

Asset matrix (mirrors AGENTS.md "Distribution Policy": wrappers ship THIN —
no bundled core libs and no headers. The core is published as its own
`<os>-<arch>` slice and assembled at `<version>/lib/<slug>/`, which every
loader reaches at `../lib/<slug>`; `assert_thin` fails the pack otherwise.
Go remains the registry-forced source exception (thin cgo source); Rust
consumers pull the SAME thin shape as every other language — the `rust-any`
FFI crate resolves the core binary from the artifact store, never from a
git tag or this repo's source):

    language  asset                                form
    --------- ------------------------------------ -----------------------------
    cpp       (the native kylinmask-<v>-<plat>.tgz carries .h + .hpp + libs)
    rust      kylinmask-<v>-rust-any.tar.gz        thin FFI crate (extern "C" decls; core resolved
                                                   from the app-owned bundle / artifact store)
    python    kylinmask-<v>-python-any.tar.gz      ctypes package (thin)
    dart      kylinmask-<v>-dart-any.tar.gz        pub package (dart:ffi over the Rust core, thin)
    node      kylinmask-<v>-ts-any.tar.gz          npm pack (dist JS + addon source, thin); `--lang node`
    js-lite   kylinmask-<v>-wasm-any.tar.gz         npm pack (WASM binding over the Rust core; single .wasm); `--lang js-lite`
    java      kylinmask-<v>-java-any.tar.gz        JVM jar (pure Java JNA, server integration, thin); `--lang java`
    kotlin    kylinmask-<v>-kotlin-any.tar.gz      JVM jar (Kotlin facade over the Java binding, thin); `--lang kotlin`
    kotlin    kylinmask-<v>-kotlin-android-arm64.aar  Android AAR (classes.jar + jni/arm64-v8a/libkylinmask.so); `--lang kotlin`
    go        kylinmask-<v>-go-any.tar.gz           cgo source (thin)
    swift     kylinmask-<v>-swift-any.zip           thin source SwiftPM package (CKylinMask links <version>/lib/<slug>)
    arkts     kylinmask-<v>-arkts-ohos-arm64.tgz    OpenHarmony HAR (.ets facade + libs/arm64-v8a/libkylinmask_napi.so); `--lang arkts`

Every language package is thin: it carries wrapper sources only. The core libs
are pulled on demand from the assembled `<version>/lib/<slug>/` (js-lite is the
exception in kind, not in shape — it ships a single `.wasm` built from
`core/`). The Android AAR is the second exception in kind: the APK loader can
only read native code from `jniLibs`, so `kotlin-android-arm64.aar` embeds
`jni/arm64-v8a/libkylinmask.so` and deliberately skips `assert_thin`. The ArkTS
HAR is the same exception in kind (`libs/arm64-v8a/libkylinmask_napi.so`).
`js-lite` is the WASM binding, not a JS port. The native
`kylinmask-<version>-<platform>.tar.gz` tarballs (built on per-OS runners, in
build/dist/) are the core slices that are assembled into the store.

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
import json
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

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import module_contract as mc  # noqa: E402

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

LANGS = ["python", "rust", "dart", "node", "js-lite", "java", "kotlin", "go", "swift", "arkts"]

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


def prebuilt_jvm_jar(lang):
    """A pre-built JVM wrapper jar staged in build/dist/ by a builder host.

    The compiler-free packaging hub (Engine §3.1) has no JDK/Gradle, so it bundles
    `java-any` / `kotlin-any` from a jar the builder agent compiled and pushed over
    the Samba bridge. build/dist/ is that transport: `scripts/local.py` stages it as
    `<product>-<lang>.jar`, a name deliberately NOT shaped like the asset contract,
    so neither the native-tarball scan nor `publish` picks it up.
    """
    jar = OUT / f"{PRODUCT}-{lang}.jar"
    return jar if jar.is_file() else None


def jvm_jars(lang, module, release_dir, platform, version, strict):
    """Jars for a JVM language, without ever requiring a compiler on the hub.

    Order: the module's own build output -> a pre-built jar staged in build/dist/
    (the compiler-free hub path) -> a real Gradle build, which only runs when a
    JDK/Gradle is actually present (local dev / a builder host). Returns
    (jars, reason-when-empty).
    """
    src = WRAPPERS / module
    jars = sorted((src / "build" / "libs").glob("*.jar"))
    if jars:
        return jars, None
    staged = prebuilt_jvm_jar(lang)
    if staged is not None:
        print(f"==> [{lang}] using the pre-built jar staged by a builder host "
              f"({staged.name}) — the packaging runner does not compile (Engine §3.1)")
        return [staged], None
    gradlew = src / "gradlew"
    exe = [str(gradlew)] if gradlew.exists() else (
        ["gradle"] if have("gradle") else None)
    if exe is None:
        return [], (f"no pre-built jar for {lang} in {OUT} and gradlew/gradle not "
                    f"on PATH")
    # `-Pk=v` — Gradle reads a bare `-Pk v` value as a task name.
    if not (release_dir / "stage" / "lib").exists():
        stage_native(platform, version)
    run(exe + ["assemble",
               "-PkylinmaskLibDir=" + str(release_dir / "stage" / "lib"),
               "--no-daemon"],
        cwd=src, check=strict)
    jars = sorted((src / "build" / "libs").glob("*.jar"))
    if not jars:
        return [], "gradle assemble produced no jars"
    return jars, None


# The canonical native core platform slugs (the per-OS runner matrix). Used to
# tell a native core tarball (`kylinmask-<v>-<platform>.tar.gz`) apart from a
# language-binding asset (`kylinmask-<v>-<lang>-any.*`) when auto-discovering.
NATIVE_PLATFORMS = {
    "linux-x64", "darwin-x64", "darwin-arm64", "ios-arm64",
    "android-arm64", "ohos-arm64", "windows-x64",
}

# Engine §3.2 (D-ABI-007): the emulator system-image ABI follows the HOST CPU, so
# the ONE published Android AAR carries both JNI ABI directories. `android-x64`
# is the CI slice that produces the x86_64 library; it is folded in here and is
# never a publish asset of its own.
AAR_ARM64_DIR = "arm64-v8a"
AAR_X64_DIR = "x86_64"
SLICES_DIR = OUT / "slices"


def android_x64_slice(version):
    """The android-x64 CI slice package (build/dist/slices/), or None."""
    path = SLICES_DIR / f"{PRODUCT}-{version}-android-x64.slices.tar.gz"
    return path if path.is_file() else None


def fold_android_x64(dest, version):
    """Copy the x86_64 core libs into `dest` (the AAR's jni/x86_64 staging).

    Two sources, in order: the raw `build/android-x64/release/stage/lib/` tree
    (the builder that just compiled it) and the CI slice package that rode the
    bridge to the compiler-free hub. Tar member names are untrusted: only the
    basename is written into the fixed destination directory, never the path.

    Returns True when a source was present (whether or not it carried a lib) so
    the caller can tell "no slice in this workspace" from "slice is empty".
    """
    dest = Path(dest)
    present = False
    raw = REPO_ROOT / "build" / "android-x64" / "release" / "stage" / "lib"
    if raw.is_dir():
        for lib in sorted(raw.glob("*.so")):
            present = True
            if lib.resolve() != (dest / lib.name).resolve():
                shutil.copy2(lib, dest / lib.name)
    package = android_x64_slice(version)
    if package is not None:
        present = True
        with tarfile.open(package, "r:gz") as tf:
            for member in tf.getmembers():
                if not (member.isfile() and member.name.endswith(".so")
                        and "/jni/x86_64/" in "/" + member.name):
                    continue
                payload = tf.extractfile(member)
                if payload is not None:
                    (dest / Path(member.name).name).write_bytes(payload.read())
    return present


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


def native_lib_dir(native, plat):
    """The `lib/` of an extracted native core tarball, for `plat`.

    The publish contract (kylin-sdk-architecture.md §5) addresses the slice as
    `lib/<os>-<arch>/`; the coordinated migration (TODO-011) also tolerates the
    legacy flat `lib/` layout so one packaging version can read both stores.
    """
    wrapped = native / "lib" / plat
    if wrapped.is_dir():
        return wrapped
    return native / "lib"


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
        lib_src = native_lib_dir(native, plat)
        for sub, src in (("lib", lib_src), ("include", native / "include")):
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
            src_lib = native_lib_dir(native, plat)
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
    # ── thin-wrapper guard ───────────────────────────────────────────────────
    _CORE_OS = ("linux", "darwin", "windows", "macos", "win32", "android",
                "ios", "ohos", "freebsd", "netbsd", "openbsd")

    def assert_thin(self, asset_path, label):
        """A language wrapper must be THIN — no core libs, no headers.

        The core is published as its own <os>-<arch> slice and the store assembles
        it at <version>/lib/<slug>/, which the loader reaches at ../lib/<slug>. A
        wrapper that also carries lib/<os>-<arch>/ (or native/<os>-<arch>/, or
        include/) is the old fat bundle: it defeats on-demand pull (every consumer
        downloads every platform's core) and creates a second source of truth for
        the core. Fail at pack time rather than shipping it.
        """
        import tarfile as _tarfile
        import zipfile as _zipfile
        path = Path(asset_path)
        if not path.is_file():
            return
        try:
            if _zipfile.is_zipfile(path):
                with _zipfile.ZipFile(path) as zf:
                    names = zf.namelist()
            elif _tarfile.is_tarfile(path):
                with _tarfile.open(path, "r:*") as tf:
                    names = tf.getnames()
            else:
                return
        except (OSError, _tarfile.TarError, _zipfile.BadZipFile):
            return
        bad = []
        for name in names:
            parts = name.replace("\\", "/").split("/")
            # A TOP-LEVEL include/ means the wrapper bundled the core's headers
            # (the core owns them at <version>/include). A NESTED include/ is a
            # binding's own vendored header (e.g. Swift's
            # Sources/CKylinMask/include/kylinmask.h) — that is not core.
            if len(parts) > 1 and parts[0] == "include":
                bad.append(name)
                continue
            for i, part in enumerate(parts[:-1]):
                if part in ("lib", "native") and "-" in parts[i + 1] \
                        and parts[i + 1].split("-")[0] in self._CORE_OS:
                    bad.append(name)
                    break
        if bad:
            self.fail(label,
                      "wrapper is NOT thin — it embeds the core "
                      f"(e.g. {bad[0]}). The core is published as its own "
                      "<os>-<arch> slice; the wrapper must reach it at "
                      "../lib/<slug> in the assembled version directory.")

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
            # Layered model: a wrapper is THIN — it ships only its own binding
            # (source + glue), never the core. The core is published as its own
            # <os>-<arch> slice and the store assembles it at
            # <version>/lib/<slug>/, which the loader reaches at ../lib/<slug>.
            dest = self.asset_path("python-any")
            tar_tree(staging, dest)
            self.assert_thin(dest, "python-any")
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
            # (was: bundled core under native/<platform>/) — thin wrapper now.
            dest = self.asset_path("dart-any")
            tar_tree(staging, dest)
            self.assert_thin(dest, "dart-any")
        self.done("dart", dest)

    def pack_node(self):
        src = WRAPPERS / "node"
        if not (src / "package.json").is_file():
            return self.skip("node", f"{src}/package.json missing")
        prepared = OUT / f"{PRODUCT}-node"
        if prepared.is_dir():
            # Consolidated CI packaging is copy/archive only. Prefer the tree
            # compiled by a builder even when npm happens to exist on this host.
            return self._pack_node_prebuilt()
        if not have("npm"):
            return self._pack_node_prebuilt()
        # The native lib is staged under build/<platform>/release/stage/lib
        # (OutputFolder §0); node-gyp must find the import lib there, not under a
        # repo-root target/. On a packaging runner that only downloaded native
        # tarballs, extract the host platform's tarball to stage it.
        if not (self.release_dir / "stage" / "lib").exists():
            stage_native(self.platform, self.version)
        staged_lib = self.release_dir / "stage" / "lib"
        core_lib = staged_lib / mc.native_file_name("kylinmask", self.platform)
        if core_lib.is_file():
            mc.stage_modules(self.release_dir / "stage", self.platform, core_lib)
        # binding.gyp resolves the core from the wrapper's package-relative
        # native/ bundle (or ../lib/<platform> in the assembled SDK); no
        # module-location environment variable is injected here.
        node_env = mc.clean_env()
        run(["npm", "ci"], cwd=src, env=node_env, check=self.strict)
        run(["npm", "run", "build"], cwd=src, env=node_env, check=self.strict)
        # Bundle every platform's core lib into the package (lib/<platform>/ +
        # include/) so the published npm tarball is universal; the NAPI addon is
        # compiled from these at the consumer's `npm install` (package.json
        # `install` script + binding.gyp bundled-lib fallback). These dirs are
        # gitignored in wrappers/node — they are pack-time artifacts.
        # bundle_native_libs MERGES (copytree dirs_exist_ok=True), and unlike the
        # prebuilt path this one writes into the repo tree: a platform whose
        # tarball is absent this run would leave a previous run's lib/<platform>
        # in the tarball. Start empty so the bundle is exactly build/dist/.
        for sub in ("lib", "include"):
            shutil.rmtree(src / sub, ignore_errors=True)
        # (was: bundled core under lib/<platform>/ + include/) — thin wrapper now;
        # binding.gyp resolves the core from the assembled version root.
        run(["npm", "pack", "--pack-destination", str(OUT)], cwd=src,
            check=self.strict)
        packed = OUT / f"kylinlab-kylinmask-{read_version()}.tgz"
        if not packed.is_file():
            # npm flattens the scope: @kylinlab/kylinmask -> kylinlab-kylinmask;
            # fall back to a glob in case the naming differs. The glob is SCOPED to
            # THIS version's number on purpose: build/dist/ survives every clean tier
            # below `clean:all`, so an unscoped match could silently adopt a stale
            # tarball left by an earlier version and rename it to THIS version's asset.
            # Both the manifest version (which names the npm tarball) and the tag's
            # numeric core (the version this run publishes) are accepted, so a policy
            # drift between Cargo.toml and wrappers/node/package.json still resolves.
            wanted = {read_version(), self.version.lstrip("v"),
                      self.version.lstrip("v").split("-")[0]}
            cands = sorted(p for p in OUT.glob("kylinlab-*kylinmask-*.tgz")
                           if any(v and v in p.name for v in wanted))
            if not cands:
                return self.skip("node", "npm pack produced no tarball for "
                                         f"version {read_version()}")
            packed = cands[0]
        dest = self.asset_path("ts-any")
        shutil.move(str(packed), str(dest))
        self.done("node", dest)

    def _pack_node_prebuilt(self):
        """Assemble `ts-any` from the node package tree a builder host staged in
        build/dist/<product>-node/ — the compiler-free hub path (Engine §3.1).

        No npm/node is involved: the tree already carries the built `dist/`, so this
        only copies it, injects every platform's core lib + include/ and archives.
        npm's tarball root is `package/`, reproduced here so the layout is identical to
        the npm-pack path.
        """
        prepared = OUT / f"{PRODUCT}-node"
        if not prepared.is_dir():
            return self.skip("node", "npm not on PATH and no pre-built node package tree "
                                     f"({prepared.name}/) staged by a builder host")
        # Reproduce what `npm pack` would ship: package.json + README*/LICENSE* (npm's
        # always-included set) + the `files` whitelist from package.json. Copying the
        # staged tree wholesale would ship a superset (tsconfig.json, test/, …).
        wanted = ["package.json"]
        for pat in ("README", "README.*", "LICENSE", "LICENCE", "LICENSE.*", "LICENCE.*"):
            wanted += [p.name for p in sorted(prepared.glob(pat))]
        try:
            declared = json.loads((prepared / "package.json").read_text(
                encoding="utf-8")).get("files") or []
        except (OSError, ValueError):
            declared = []
        wanted += [str(item) for item in declared]
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            root = staging / "package"
            root.mkdir(parents=True)
            for entry in dict.fromkeys(wanted):     # de-dup, keep order
                src = prepared / entry
                if not src.exists():
                    continue
                dest = root / entry
                dest.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(src, dest)
                else:
                    shutil.copy2(src, dest)
            # (was: bundled core under lib/<platform>/ + include/) — thin wrapper now.
            dest = self.asset_path("ts-any")
            tar_tree(staging, dest)
            self.assert_thin(dest, "ts-any")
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
        run(["npm", "ci"], cwd=src, check=self.strict)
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
        jars, reason = jvm_jars("java", "java", self.release_dir, self.platform,
                                self.version, self.strict)
        if not jars:
            return self.skip("java", reason)
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            # (was: bundled core under lib/<platform>/ + include/) — thin wrapper now.
            for j in jars:
                shutil.copy2(j, staging / j.name)
            dest = self.asset_path("java-any")
            with tarfile.open(dest, "w:gz") as tf:
                for entry in sorted(staging.iterdir()):
                    tf.add(entry, arcname=entry.name)
        self.assert_thin(dest, "java-any")
        self.done("java", dest)

    def pack_kotlin(self):
        src = WRAPPERS / "kotlin"
        if not (src / "build.gradle.kts").is_file():
            return self.skip("kotlin", f"{src}/build.gradle.kts missing")
        jars, reason = jvm_jars("kotlin", "kotlin", self.release_dir, self.platform,
                                self.version, self.strict)
        if not jars:
            return self.skip("kotlin", reason)
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            # (was: bundled core under lib/<platform>/ + include/) — thin wrapper now.
            for j in jars:
                shutil.copy2(j, staging / j.name)
            dest = self.asset_path("kotlin-any")
            with tarfile.open(dest, "w:gz") as tf:
                for entry in sorted(staging.iterdir()):
                    tf.add(entry, arcname=entry.name)
        self.assert_thin(dest, "kotlin-any")
        self.done("kotlin", dest)
        self.pack_kotlin_android()

    def pack_kotlin_android(self):
        """Android AAR: classes.jar + AndroidManifest + jni/<abi>/libkylinmask.so.

        This is the one package that intentionally CARRIES the core archive:
        Android loads native code from the APK's jniLibs, so a thin wrapper
        cannot work there (unlike desktop, where the store assembles
        <version>/lib/<slug>/). `assert_thin` therefore does not apply — the
        embedded `.so` IS the delivery form.

        Engine §3.2: the emulator's system-image ABI follows the HOST CPU, so the
        ONE published AAR carries BOTH `jni/arm64-v8a/` (the android-arm64 device
        build) and `jni/x86_64/` (folded from the android-x64 CI slice).
        """
        lang = "kotlin-android"
        manifest = WRAPPERS / "kotlin" / "android" / "AndroidManifest.xml"
        if not manifest.is_file():
            return self.skip(lang, f"{manifest} missing")
        native = find_native_tarball(self.version, "android-arm64")
        if native is None:
            return self.skip(lang, f"no android-arm64 native tarball in {OUT} "
                                   "(build it on the Android host first)")
        jars, reason = jvm_jars("kotlin", "kotlin", self.release_dir, self.platform,
                                self.version, self.strict)
        if not jars:
            return self.skip(lang, reason)
        dest = self.asset_path("kotlin-android-arm64", "aar")
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            with tarfile.open(native, "r:gz") as tf:
                # Contract layout lib/<os>-<arch>/… (TODO-011); the legacy flat
                # lib/libkylinmask.so is tolerated while the store migrates.
                member = next((m for m in tf.getmembers()
                               if m.name in ("lib/android-arm64/libkylinmask.so",
                                             "lib/libkylinmask.so") and m.isfile()),
                              None)
                if member is None:
                    return self.skip(lang, f"{native.name} has no libkylinmask.so")
                tf.extract(member, staging)
            so = staging / member.name
            emulator = staging / AAR_X64_DIR
            emulator.mkdir(exist_ok=True)
            slice_present = fold_android_x64(emulator, self.version)
            emulator_libs = sorted(emulator.glob("*.so"))
            if not slice_present:
                print(f"-- [{lang}] no android-x64 CI slice in this workspace; the "
                      f"AAR carries the device ABI only. The CI slice gate owns "
                      f"cross-workspace coverage (Engine §3.2).")
            elif not emulator_libs:
                sys.exit(f"error: [{lang}] the android-x64 CI slice is present but "
                         f"carries no jni/{AAR_X64_DIR}/*.so — refusing to ship an "
                         f"arm64-only AAR (Engine §3.2)")
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(manifest, "AndroidManifest.xml")
                zf.write(jars[0], "classes.jar")
                zf.write(so, f"jni/{AAR_ARM64_DIR}/libkylinmask.so")
                for lib in emulator_libs:
                    zf.write(lib, f"jni/{AAR_X64_DIR}/{lib.name}")
        self.done(lang, dest)

    def pack_arkts(self):
        """ArkTS HAR: the `.ets` facade + the NAPI bridge for ohos-arm64.

        This is the second package that intentionally CARRIES the core (after the
        Android AAR): a HAP loads native code only from its own package, so the
        wrapper cannot be thin. `libs/arm64-v8a/libkylinmask_napi.so` is the NAPI
        bridge with the ohos-arm64 core linked in statically (the core has no
        SONAME, so a shared-lib link would embed a build-time path). Only the
        published ABI is included, and `assert_thin` therefore does not apply.
        """
        lang = "arkts-ohos"
        src = WRAPPERS / "arkts"
        pkg = src / "oh-package.json5"
        if not pkg.is_file():
            return self.skip(lang, f"{pkg} missing")
        so = (REPO_ROOT / "build" / "ohos-arm64" / "release" / "pkg" / "arkts"
              / "arm64-v8a" / "libkylinmask_napi.so")
        if not so.is_file():
            return self.skip(lang, f"no NAPI bridge at {so} (build it with "
                                   f"`build.py build --platform ohos-arm64 --lang arkts`)")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for item in ("build-profile.json5", "hvigorfile.ts", "hvigor",
                         "src", "native", "README.md"):
                s2 = src / item
                if not s2.exists():
                    continue
                if s2.is_dir():
                    shutil.copytree(s2, tmp / item,
                                    ignore=shutil.ignore_patterns(
                                        ".hvigor", "oh_modules", "__pycache__"))
                else:
                    shutil.copy2(s2, tmp / item)
            # The HAR version IS the release version (semver, so the `v` is dropped;
            # a `-rcN` suffix is a valid semver prerelease and stays).
            text = pkg.read_text(encoding="utf-8")
            text = re.sub(r'("version"\s*:\s*")[^"]*(")', r"\g<1>%s\g<2>"
                          % self.version.lstrip("v"), text, count=1)
            (tmp / "oh-package.json5").write_text(text, encoding="utf-8")
            libs = tmp / "libs" / "arm64-v8a"
            libs.mkdir(parents=True)
            shutil.copy2(so, libs / so.name)
            dest = self.asset_path("arkts-ohos-arm64")
            tar_tree(tmp, dest)
        self.done(lang, dest)

    # ── link-time packages (embed ALL platforms' native bits in one -any) ────
    def pack_go(self):
        if not (WRAPPERS / "go" / "go.mod").is_file():
            return self.skip("go", "wrappers/go has no go.mod")
        with tempfile.TemporaryDirectory() as staging:
            staging = Path(staging)
            shutil.copytree(WRAPPERS / "go", staging / "go",
                            ignore=shutil.ignore_patterns(".git"))
            # (was: bundled core under lib/<platform>/ + include/) — thin wrapper now.
            dest = self.asset_path("go-any")
            with tarfile.open(dest, "w:gz") as tf:
                for entry in sorted(staging.iterdir()):
                    tf.add(entry, arcname=entry.name)
            self.assert_thin(dest, "go-any")
        self.done("go", dest)

    def pack_swift(self):
        """Ship the Swift wrapper as a SOURCE SwiftPM package (thin).

        The wrapper is a SwiftPM package whose `CKylinMask` system-library target
        links `libkylinmask` from the ASSEMBLED version root
        (<version>/lib/<slug>/) and reads the headers from <version>/include, so it
        embeds NO core. The previous form — an XCFramework built from every
        platform's libkylinmask.a (lipo-merged per OS family) — was exactly the
        fat bundle the layered model removes.

        iOS is the one exception in KIND, not shape: its core slice
        (`kylinmask-<v>-ios-arm64.tar.gz`) now carries a per-platform
        `KylinMask.xcframework` assembled from the device + simulator static
        archives (scripts/local.py `package`). The Swift asset itself stays
        source-only and embeds nothing.
        """
        src = WRAPPERS / "swift"
        if not (src / "Package.swift").is_file():
            return self.skip("swift", f"{src}/Package.swift missing")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            root = tmp / "swift"
            root.mkdir(parents=True)
            # Sources only: the in-repo tests resolve fixtures via repo-relative
            # paths (../../../../test/fixtures/...), which do not exist once the
            # package is published at <version>/swift/ — shipping them would hand
            # consumers a test suite that cannot run.
            for item in ("Package.swift", "README.md", "Sources"):
                s2 = src / item
                if not s2.exists():
                    continue
                if s2.is_dir():
                    shutil.copytree(s2, root / item,
                                    ignore=shutil.ignore_patterns(
                                        ".build", ".swiftpm", "__pycache__",
                                        ".DS_Store"))
                else:
                    shutil.copy2(s2, root / item)
            # Package contents sit at the ARCHIVE ROOT, so <version>/swift/ IS the
            # SwiftPM package root (A′) — no XCFramework wrapper directory.
            dest = self.asset_path("swift-any")
            tar_tree(root, dest)
        self.assert_thin(dest, "swift-any")
        self.done("swift", dest)

    def pack_rust(self):
        """Ship the Rust wrapper as a THIN FFI crate (rust-any).

        wrappers/rust declares ONLY the C-ABI externs (no masking logic, no core
        source, no git-tag pinning): build.rs points rustc at the core library
        in the app-owned bundle, which consumers resolve from the artifact store
        (kyart pull / kyart add + install → vendor/). The
        crate version is
        stamped to the release version at pack time (same pack-time stamping as
        the ArkTS HAR), so the published asset and every other wrapper report
        the same pinned version. Sources only — tests/examples reference
        repo-relative fixtures that do not exist outside this checkout.
        """
        src = WRAPPERS / "rust"
        if not (src / "Cargo.toml").is_file():
            return self.skip("rust", f"{src}/Cargo.toml missing")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rust"
            root.mkdir(parents=True)
            for item in ("Cargo.toml", "build.rs", "src", "README.md"):
                s2 = src / item
                if not s2.exists():
                    continue
                if s2.is_dir():
                    shutil.copytree(s2, root / item)
                else:
                    shutil.copy2(s2, root / item)
            # The crate version IS the release version (semver: the `v` is
            # dropped; a `-rcN` suffix is a valid semver prerelease and stays).
            cargo = root / "Cargo.toml"
            text = cargo.read_text(encoding="utf-8")
            text = re.sub(r'^(version\s*=\s*")[^"]*(")',
                          r"\g<1>%s\g<2>" % self.version.lstrip("v"),
                          text, count=1, flags=re.MULTILINE)
            cargo.write_text(text, encoding="utf-8")
            dest = self.asset_path("rust-any")
            tar_tree(root, dest)
            self.assert_thin(dest, "rust-any")
        self.done("rust", dest)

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
    # CI passes the bare source tag (`vX.Y.Z`, no product prefix) straight
    # through; the asset version token is that tag byte-for-byte (same contract
    # as build.py resolve_version — one shape in, one shape on disk). A
    # product-prefixed value is the artifact store tag shape and is rejected
    # rather than stripped.
    if version.startswith(PRODUCT + "-v"):
        sys.exit(f"error: --version '{version}' is not a source-tag version — pass the "
                 f"bare v<version> token (the '{PRODUCT}-' prefix belongs to the artifact "
                 "store tag only)")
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

    pk = Packer(version, strict=args.strict, platform=build_platform,
                platforms=platforms)
    for lang in langs:
        print(f"\n=== package [{lang}] ===")
        if lang == "python":
            pk.pack_python()
        elif lang == "rust":
            pk.pack_rust()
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
        elif lang == "arkts":
            pk.pack_arkts()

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
