#!/usr/bin/env python3
"""Build, pack and publish KylinMask native artifacts to KylinArtifacts.

KylinMask is a commercial closed-source SDK with exactly TWO distribution
destinations, and it is NOT published to any language registry
(crates.io / PyPI / npm / pub.dev / Maven Central / Go proxy):

  1. KylinArtifacts (product `kylinmask`)  <- THIS SCRIPT
     Native lib + C header for Kylin INTERNAL apps. Consumed via
     `kyart.py pull --product kylinmask --version <v> --platform <os-arch>`.
  2. `KylinMask-SDK` repo Releases (GitHub KylinLabAI, Gitee mirror)
     Binary assets for EXTERNAL / licensed consumers. Uploaded as release
     assets by the release flow, not by this script.

Per kylinartifacts-adoption-plan.md §P4, publishes one artifact:
  `kylinmask` — cdylib + import lib + C header, per platform
                (windows-amd64 first; full matrix later via CI)

The single source of truth for the version is `[workspace.package] version`
in Cargo.toml (the same version the release tag v<ver> pins — Rust consumers
pin these tags).

Packaging runs scripts/package.py (cross-platform) to
stage build/<platform>/release/stage/{lib,include}, then tars them as
`kylinmask-<version>-<platform>.tar.gz` in build/dist/.

The KylinArtifacts tooling directory is resolved per plan §3.4:
  --kylinartifacts-dir flag -> $KYLIN_OPC_DIR/KylinArtifacts

Usage:
  python scripts/publish.py                # build + pack + publish
  python scripts/publish.py --dry-run      # build + pack, print publish cmd
  python scripts/publish.py --skip-build   # pack existing stage/ only
  python scripts/publish.py --version v0.1.0-rc1   # pre-release publish
                                                   # (auto --release-type non-official)

Requirements: cargo (Rust toolchain) for the build; gitee push credentials in
the system git config for the manifest push (publish step).
"""

import argparse
import os
import platform as pyplatform
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_ROOT = REPO_ROOT / "build"
DIST_DIR = BUILD_ROOT / "dist"      # delivery staging root (OutputFolder §6.1)
PRODUCT = "kylinmask"


def run(cmd, cwd=None):
    cmd = list(cmd)
    if os.name == "nt":
        # Windows: cargo/pwsh may be .cmd/.exe shims; CreateProcess needs the path.
        resolved = shutil.which(cmd[0])
        if resolved:
            cmd[0] = resolved
    print(f"==> {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd)
    if result.returncode != 0:
        sys.exit(f"error: command failed (rc={result.returncode}): {' '.join(cmd)}")


def resolve_kyart(cli_dir):
    if cli_dir:
        return Path(cli_dir) / "scripts" / "kyart.py"
    opc = os.environ.get("KYLIN_OPC_DIR")
    if opc:
        candidate = Path(opc).expanduser() / "KylinArtifacts" / "scripts" / "kyart.py"
        if candidate.is_file():
            return candidate
    sys.exit("error: cannot locate KylinArtifacts tooling — set KYLIN_OPC_DIR "
             "or pass --kylinartifacts-dir")


def read_version():
    """Single source of truth: [workspace.package] version in Cargo.toml."""
    text = (REPO_ROOT / "Cargo.toml").read_text(encoding="utf-8")
    section = text.split("[workspace.package]", 1)
    if len(section) < 2:
        sys.exit("error: [workspace.package] not found in Cargo.toml")
    m = re.search(r'^version\s*=\s*"([^"]+)"', section[1], re.MULTILINE)
    if not m:
        sys.exit("error: cannot read version from [workspace.package]")
    return m.group(1)


def native_platform():
    """Host -> canonical platform label (os-x64 / os-arm64). KylinArtifacts publish.py normalize_platform stores the arch token CANONICALLY as x64: amd64/x86_64 are accepted as input aliases but never stored, so the manifest platform is always the canonical x64 spelling."""
    machine = pyplatform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    if sys.platform.startswith("win"):
        return f"windows-{arch}"
    if sys.platform == "darwin":
        return f"darwin-{arch}"
    return f"linux-{arch}"


def build_and_pack(version, plat):
    """Run the package script, then tar the install prefix -> build/dist/.

    package.py stages into build/<platform>/<config>/stage/{lib,include}
    (OutputFolder §2); the tarball is the delivery asset in build/dist/ (§6.1).
    """
    run([sys.executable, str(REPO_ROOT / "scripts" / "package.py"),
         "--platform", plat])

    staged = BUILD_ROOT / plat / "release" / "stage"
    if not (staged / "include" / "kylinmask.h").is_file():
        sys.exit(f"error: header not staged: {staged / 'include' / 'kylinmask.h'}")
    libs = sorted(p.name for p in (staged / "lib").iterdir())
    if not libs:
        sys.exit(f"error: no libraries staged under {staged / 'lib'}")

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    tgz = DIST_DIR / f"{PRODUCT}-{version}-{plat}.tar.gz"
    with tarfile.open(tgz, "w:gz") as tf:
        tf.add(staged / "lib", arcname="lib")
        tf.add(staged / "include", arcname="include")
    print(f"==> packed {tgz.name} (libs: {', '.join(libs)})")
    return tgz


def main():
    parser = argparse.ArgumentParser(
        description="Publish KylinMask native artifacts to KylinArtifacts.")
    parser.add_argument("--dry-run", action="store_true",
                        help="build + pack only; print the publish command")
    parser.add_argument("--skip-build", action="store_true",
                        help="pack the existing build/<platform>/release/stage "
                             "staging only")
    parser.add_argument("--kylinartifacts-dir", default=None,
                        help="explicit path to the KylinArtifacts checkout")
    parser.add_argument("--version", default=None,
                        help="override the published version (the EXACT "
                             "v-prefixed tag, e.g. v0.1.0-rc1 for a local "
                             "pre-release publish); default: v<Cargo.toml version>")
    args = parser.parse_args()

    # KylinArtifacts naming contract: <version> is the EXACT v-prefixed tag.
    version = args.version or f"v{read_version()}"
    if not version.startswith("v"):
        version = f"v{version}"
    # Release-type contract (same rule as the CI publish job): pass
    # --release-type non-official iff the version ends in -rcN. KylinArtifacts
    # REJECTS an -rc version under the default official type.
    has_rc = bool(re.search(r"-rc\d+$", version))
    plat = native_platform()
    print(f"==> publishing KylinMask {version} (platform: {plat})")

    kyart = resolve_kyart(args.kylinartifacts_dir)
    if not args.skip_build:
        tgz = build_and_pack(version, plat)
    else:
        tgz = DIST_DIR / f"{PRODUCT}-{version}-{plat}.tar.gz"
        if not tgz.is_file():
            sys.exit(f"error: --skip-build but tarball missing: {tgz}")

    cmd = [sys.executable, str(kyart), "publish",
           "--product", PRODUCT, "--version", version,
           "--platform", plat, "--file", str(tgz)]
    if has_rc:
        cmd += ["--release-type", "non-official"]
    if args.dry_run:
        print(f"==> dry-run, would run:\n  {' '.join(cmd)}")
        return
    run(cmd)
    print(f"==> published {PRODUCT} {version} ({plat})")


if __name__ == "__main__":
    main()
