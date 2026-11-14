#!/usr/bin/env python3
"""package.py — build the Rust core and stage artifacts under build/.

Cross-platform replacement for the old package.sh (Unix) and package.ps1
(Windows) twins. Run with:

    python3 scripts/package.py
    python3 scripts/package.py --platform darwin-x64   # Apple cross target

`--platform <slug>` selects the target directory inside the unified artifact
root; package.py derives the Rust triple from it (the triple must be installed:
`rustup target add <triple>`). Artifacts are then staged from
build/<platform>/<triple>/release.

Steps:
  1. cargo build --release (libkylinmask cdylib + staticlib), with
     CARGO_TARGET_DIR redirected into the unified artifact root.
  2. Stage the shared/static libraries and the public C/C++ headers into
     build/<platform>/release/stage/{lib,include}.
  3. Echo a summary of what was packaged.

Unified layout (OutputFolder §0 / §2 / §5.2): `build/` is the ONE artifact root.
cargo's tree becomes `build/<platform>/<config>/`, and the install prefix is its
`stage/` subdirectory. Nothing is written outside `build/`.

All paths are resolved relative to the repo root (the parent of scripts/).
"""

from __future__ import annotations

import argparse
import os
import platform as py_platform
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = (Path(__file__).resolve().parent.parent).resolve()
BUILD_ROOT = REPO_ROOT / "build"
CONFIG = "release"

# platform slug -> Rust triple. Mirrors scripts/local.py PLATFORM_TARGETS.
#
# The `ios-sim-*` slugs are BUILD-STAGE-ONLY (Engine §3): they exist so an
# XCFramework can carry simulator slices, but they never produce a published
# native tarball of their own (`build.py` refuses to package them).
PLATFORM_TARGETS = {
    "darwin-arm64": "aarch64-apple-darwin",
    "darwin-x64": "x86_64-apple-darwin",
    "ios-arm64": "aarch64-apple-ios",
    "ios-sim-arm64": "aarch64-apple-ios-sim",
    "ios-sim-x64": "x86_64-apple-ios",
    "linux-x64": "x86_64-unknown-linux-gnu",
    "windows-x64": "x86_64-pc-windows-msvc",
    "android-arm64": "aarch64-linux-android",
    # CI slice only (Engine §3.2): x86_64 Android emulator ABI. Never published.
    "android-x64": "x86_64-linux-android",
    "ohos-arm64": "aarch64-unknown-linux-ohos",
}

# iOS ships a STATIC library. A `.dylib` is not a legal/valid App Store delivery
# form and SwiftPM cannot embed one; the device + simulator static archives are
# assembled into one XCFramework by scripts/local.py `package` (P4).
IOS_PLATFORMS = ("ios-arm64", "ios-sim-arm64", "ios-sim-x64")

# ── OHOS SDK wiring (ohos-arm64 cross builds) ────────────────────────────────
# The aarch64-unknown-linux-ohos tier-2 target needs the OpenHarmony SDK's clang
# as linker/sysroot driver. The SDK is provisioned under ~/dev-tools/ohos-sdk
# (hosts-info.md: all agent toolchains live under ~/dev-tools/); OHOS_SDK_ROOT
# overrides the location.
OHOS_TRIPLE = PLATFORM_TARGETS["ohos-arm64"]


def ohos_sdk_root() -> Path | None:
    """Locate the OpenHarmony SDK (env override first, then known installs).

    Returns the SDK root, which is either the directory holding `native/`
    (command-line SDK) or the native directory itself (DevEco Studio).
    """
    env = os.environ.get("OHOS_SDK_ROOT", "").strip()
    cands = [Path(env)] if env else []
    cands += [Path.home() / "dev-tools" / "ohos-sdk",
              Path.home() / "dev-tools" / "ohos_sdk"]
    if sys.platform.startswith("win"):
        # DevEco Studio's bundled command-line SDK.
        cands += [Path(r"C:\Program Files\Huawei\DevEco Studio\sdk\default\openharmony"),
                  Path(r"C:\Program Files\Huawei\DevEco Studio\sdk\default\openharmony\native")]
    for cand in cands:
        if not cand.is_dir():
            continue
        if any((cand / sub / "llvm" / "bin").is_dir()
               for sub in ("", "native")):
            return cand
    return None


def _ohos_llvm_bin(sdk: Path) -> Path | None:
    for cand in (sdk / "native" / "llvm" / "bin", sdk / "llvm" / "bin",
                 sdk / "toolchains" / "llvm" / "bin"):
        if cand.is_dir():
            return cand
    return None


def _ohos_sysroot(sdk: Path) -> Path | None:
    for cand in (sdk / "native" / "sysroot", sdk / "sysroot"):
        if (cand / "usr" / "include" / "node_api.h").is_file():
            return cand
    return None


def ohos_toolchain(target: str = OHOS_TRIPLE) -> dict[str, Path] | None:
    """Paths of the OHOS cross toolchain, or None when no SDK is installed.

    Keys: `ld` (the cargo linker, carrying --target/--sysroot), `cc` / `cxx`
    (plain compilers, usable directly), `ar`, `sysroot`.

    The SDK ships per-target clang wrappers that already carry the flags.
    DevEco's Windows SDK ships those only as extension-less shell scripts for
    the Unix host plus `clang.exe`, so a `.cmd` linker wrapper is generated
    under build/.cache/ (never the repo tree) — cargo can point at a launcher,
    but it cannot pass flags alongside the linker path.
    """
    sdk = ohos_sdk_root()
    if sdk is None:
        return None
    llvm = _ohos_llvm_bin(sdk)
    sysroot = _ohos_sysroot(sdk)
    if llvm is None or sysroot is None:
        sys.exit(f"error: OHOS SDK at {sdk} has no llvm/bin or sysroot — "
                 "install the native toolchain, or set OHOS_SDK_ROOT")
    exe = ".exe" if sys.platform.startswith("win") else ""
    wrapper_ext = ".cmd" if sys.platform.startswith("win") else ""
    ld = llvm / f"{target}-clang{wrapper_ext}"
    if not ld.exists() and sys.platform.startswith("win"):
        ld = _ohos_wrapper(llvm / f"clang{exe}", target, sysroot, "clang")
    if not ld.exists():
        sys.exit(f"error: OHOS linker not found: {ld} — the SDK's llvm/bin "
                 f"must carry the {target} clang wrapper")
    cc = llvm / f"clang{exe}"
    cxx = llvm / f"clang++{exe}"
    ar = llvm / f"llvm-ar{exe}"
    return {"ld": ld,
            "cc": cc if cc.exists() else ld,
            "cxx": cxx if cxx.exists() else ld,
            "ar": ar, "sysroot": sysroot}


def _ohos_wrapper(compiler: Path, target: str, sysroot: Path, name: str) -> Path:
    """(Windows) Generate a cargo-linkable wrapper adding the OHOS target flags."""
    out = BUILD_ROOT / ".cache" / "ohos-toolchain" / f"{target}-{name}.cmd"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "@echo off\r\n"
        f"\"{compiler}\" --target={target} --sysroot=\"{sysroot}\" %*\r\n",
        encoding="utf-8")
    return out


def ohos_linker_env(target: str) -> dict[str, str]:
    """Cargo/cc env pointing the cross build at the SDK's LLVM toolchain.

    AR/CC/CXX are set for the cc crate's build scripts; the linker carries the
    sysroot/--target flags itself (see ohos_toolchain).
    """
    tc = ohos_toolchain(target)
    if tc is None:
        sys.exit("error: ohos-arm64 cross build requires the OpenHarmony SDK — "
                 "install it under ~/dev-tools/ohos-sdk (or set OHOS_SDK_ROOT)")
    prefix = "CARGO_TARGET_" + target.upper().replace("-", "_")
    env = {f"{prefix}_LINKER": str(tc["ld"])}
    if tc["ar"].exists():
        env[f"{prefix}_AR"] = str(tc["ar"])
    cc_base = "CC_" + target.replace("-", "_")
    env[cc_base] = str(tc["ld"])
    env["CXX_" + target.replace("-", "_")] = str(tc["cxx"])
    return env


# ── Android NDK wiring (android-arm64 / android-x64 cross builds) ───────────
# ScriptContract §3.5 / B9: ONE wiring per ABI, derived from a per-target SET.
# The aarch64-linux-android device target and the x86_64-linux-android emulator
# slice (CI slice, never published) BOTH need their own NDK clang wrapper as the
# linker driver; sharing one NDK does not wire the second ABI. The NDK is
# anchored by ANDROID_NDK_ROOT (accepted aliases: ANDROID_NDK_HOME /
# ANDROID_NDK) and ANDROID_NDK_API picks the wrapper's API level (default 21).
#
# A missing anchor / wrapper / API level is FATAL and names both the toolchain
# path and the API level. Returning an empty environment (the pre-TODO-012
# shape) silently falls back to the host compiler and is prohibited. A caller
# that already exported that target's CARGO_TARGET_<TRIPLE>_LINKER owns a
# declared scoped prerequisite and is left untouched.
ANDROID_PLATFORM_TRIPLES = {
    "android-arm64": PLATFORM_TARGETS["android-arm64"],
    "android-x64": PLATFORM_TARGETS["android-x64"],
}
ANDROID_TRIPLES = tuple(ANDROID_PLATFORM_TRIPLES.values())


def android_linker_env(target: str) -> dict[str, str]:
    """Resolve THIS target's NDK wrappers, or fail closed at preflight (§3.5)."""
    if target not in ANDROID_TRIPLES:
        sys.exit(f"error: Android target {target} has no wiring in "
                 f"ANDROID_TRIPLES {ANDROID_TRIPLES} — every declared ABI "
                 f"needs its own linker (ScriptContract §3.5)")
    prefix = "CARGO_TARGET_" + target.upper().replace("-", "_")
    if os.environ.get(prefix + "_LINKER"):
        # A declared scoped prerequisite: the caller already wired this target.
        return {}
    api = os.environ.get("ANDROID_NDK_API", "21").strip() or "21"
    ndk = None
    for key in ("ANDROID_NDK_ROOT", "ANDROID_NDK_HOME", "ANDROID_NDK"):
        val = os.environ.get(key, "").strip()
        if val and Path(val).is_dir():
            ndk = Path(val)
            break
    if ndk is None:
        sys.exit(f"error: Android cross build for {target} needs one of "
                 f"ANDROID_NDK_ROOT / ANDROID_NDK_HOME / ANDROID_NDK: none is "
                 f"set. The toolchain path for API level {api} cannot be "
                 f"resolved — expected <ndk>/toolchains/llvm/prebuilt/<host>/bin/"
                 f"{target}{api}-clang. Export the NDK anchor in the agent "
                 f"launcher; a host-compiler fallback is prohibited "
                 f"(ScriptContract §3.5)")
    hosts = sorted((ndk / "toolchains" / "llvm" / "prebuilt").glob("*/bin"))
    if not hosts:
        sys.exit(f"error: no toolchains/llvm/prebuilt/<host>/bin under "
                 f"Android NDK {ndk} (target {target}, API level {api}) — "
                 f"expected {target}{api}-clang; fail closed before any compiler "
                 f"runs (ScriptContract §3.5)")
    llvm = hosts[0]
    exe = ".exe" if sys.platform.startswith("win") else ""
    linker = None
    for name in (f"{target}{api}-clang", f"{target}{api}-clang.cmd"):
        if (llvm / name).exists():
            linker = llvm / name
            break
    if linker is None:
        sys.exit(f"error: Android linker not found under NDK {llvm} — expected "
                 f"{target}{api}-clang (set ANDROID_NDK_API to a level the NDK ships)")
    env = {f"{prefix}_LINKER": str(linker)}
    ar = llvm / f"llvm-ar{exe}"
    if ar.exists():
        env[f"{prefix}_AR"] = str(ar)
    env["CC_" + target.replace("-", "_")] = str(linker)
    for name in (f"{target}{api}-clang++", f"{target}{api}-clang++.cmd"):
        if (llvm / name).exists():
            env["CXX_" + target.replace("-", "_")] = str(llvm / name)
            break
    return env


def preflight_cross_toolchains(platform_slug: str) -> None:
    """Fail closed for EVERY declared Android ABI before any compiler runs.

    ScriptContract §3.5: resolve the anchor, the wrapper for that triple and the
    API level, and fail naming both the toolchain path and the API level. Never
    return an empty environment and never fall back to the host compiler.
    """
    if platform_slug not in ANDROID_PLATFORM_TRIPLES:
        return
    for slug, target in ANDROID_PLATFORM_TRIPLES.items():
        # The guard names the platform/target dimension on purpose: an unscoped
        # call site would make the helper's per-target env writes look global to
        # the prerequisite-scope audit (B8). Every declared Android row is a
        # cross target that must reach its own linker.
        if slug.startswith("android") and target in ANDROID_TRIPLES:
            android_linker_env(target)
        else:
            sys.exit(f"error: Android row {slug} ({target}) has no wiring in "
                     f"ANDROID_TRIPLES {ANDROID_TRIPLES} (ScriptContract §3.5)")


# Library artifacts cargo may produce on various platforms.
LIB_NAMES = (
    "libkylinmask.so",   # Linux shared
    "libkylinmask.dylib",  # macOS shared
    "libkylinmask.a",    # static (all platforms)
    "kylinmask.dll",     # Windows shared
    "kylinmask.dll.lib", # Windows cdylib import lib (dynamic linking)
    "kylinmask.lib",     # Windows static lib
)

# Public headers that must ship alongside the binaries.
HEADERS = (
    REPO_ROOT / "core" / "include" / "kylinmask.h",
    REPO_ROOT / "wrappers" / "cpp" / "include" / "kylinmask.hpp",
)


def log(msg: str) -> None:
    print(f"[package] {msg}")


def host_platform() -> str:
    machine = py_platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    if sys.platform.startswith("win"):
        return f"windows-{arch}"
    if sys.platform == "darwin":
        return f"darwin-{arch}"
    return f"linux-{arch}"


def cargo_output_dir(platform_slug: str, target: str | None) -> Path:
    """Where cargo drops the built libs for this platform.

    CARGO_TARGET_DIR is build/<platform>; cargo appends <config>/, and an extra
    <triple>/ level when cross-compiling.
    """
    base = BUILD_ROOT / platform_slug
    return base / target / CONFIG if target else base / CONFIG


def stage_dir(platform_slug: str) -> Path:
    """Install prefix for this platform (OutputFolder §2: <platform>/<config>/stage)."""
    return BUILD_ROOT / platform_slug / CONFIG / "stage"


def build(platform_slug: str, target: str | None) -> None:
    log(f"Building core (cargo build --release"
        f"{'' if target is None else ' --target ' + target}) -> "
        f"{BUILD_ROOT / platform_slug}")
    cmd = ["cargo", "build", "--release", "--locked",
           "--manifest-path", str(REPO_ROOT / "Cargo.toml")]
    if target:
        cmd += ["--target", target]
    env = os.environ.copy()
    # The redirect is what keeps cargo from growing a second artifact root.
    env["CARGO_TARGET_DIR"] = str(BUILD_ROOT / platform_slug)
    # ScriptContract §3.5: fail closed BEFORE cargo runs, for both Android ABIs.
    preflight_cross_toolchains(platform_slug)
    if target == OHOS_TRIPLE:
        env.update(ohos_linker_env(target))
    elif target in ANDROID_TRIPLES:
        env.update(android_linker_env(target))
    subprocess.run(cmd, check=True, env=env)


def stage(platform_slug: str, target: str | None) -> Path:
    tdir = cargo_output_dir(platform_slug, target)
    sdir = stage_dir(platform_slug)
    lib_dir = sdir / "lib"
    include_dir = sdir / "include"
    log(f"Staging artifacts into {sdir} (from {tdir})")
    if sdir.exists():
        shutil.rmtree(sdir)
    lib_dir.mkdir(parents=True)
    include_dir.mkdir(parents=True)

    for name in LIB_NAMES:
        # iOS ships the static archive only (see IOS_PLATFORMS): a dylib is not a
        # valid App Store delivery form. The two libs are otherwise the same build.
        if platform_slug in IOS_PLATFORMS and name.endswith(".dylib"):
            continue
        src = tdir / name
        if src.exists():
            shutil.copy2(src, lib_dir / name)

    for hdr in HEADERS:
        if hdr.exists():
            shutil.copy2(hdr, include_dir / hdr.name)
        else:
            log(f"WARNING: header not found, skipped: {hdr}")
    return sdir


def summarize(sdir: Path) -> None:
    print()
    log("Summary")
    print(f"  libraries ({sdir / 'lib'}):")
    for p in sorted((sdir / "lib").iterdir()):
        print(f"    {p}")
    print(f"  headers ({sdir / 'include'}):")
    for p in sorted((sdir / "include").iterdir()):
        print(f"    {p}")
    log("Done.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the Rust core and stage artifacts under build/.")
    parser.add_argument("--platform", default=None,
                        help="target platform slug (e.g. darwin-x64); default: host")
    parser.add_argument("--target", default=None,
                        help="Rust target triple to cross-compile for "
                             "(e.g. x86_64-apple-darwin); default: derived from "
                             "--platform, or the host")
    args = parser.parse_args()

    platform_slug = args.platform or host_platform()
    target = args.target
    if target is None and platform_slug != host_platform():
        target = PLATFORM_TARGETS.get(platform_slug)

    log(f"repo root:    {REPO_ROOT}")
    log(f"platform:     {platform_slug}")
    build(platform_slug, target)
    sdir = stage(platform_slug, target)
    summarize(sdir)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as exc:
        log(f"cargo build failed (exit {exc.returncode})")
        sys.exit(exc.returncode)
    except KeyboardInterrupt:
        log("interrupted")
        sys.exit(130)
