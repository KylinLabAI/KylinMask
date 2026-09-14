#!/usr/bin/env python3
"""package.py — build the Rust core and stage artifacts into dist/packages/.

Cross-platform replacement for the old package.sh (Unix) and package.ps1
(Windows) twins. Run with:

    python3 scripts/package.py
    python3 scripts/package.py --target x86_64-apple-darwin   # Apple cross target

`--target <triple>` cross-compiles for that Rust target (the triple must be
installed: `rustup target add <triple>`). Artifacts are then staged from
target/<triple>/release instead of target/release.

Steps:
  1. cargo build --release (libkylinmask cdylib + staticlib).
  2. Stage the shared/static libraries and the public C/C++ headers into
     dist/packages/{lib,include}.
  3. Echo a summary of what was packaged.

All paths are resolved relative to the repo root (the parent of scripts/).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = (Path(__file__).resolve().parent.parent).resolve()
PACKAGES_DIR = REPO_ROOT / "dist" / "packages"
LIB_DIR = PACKAGES_DIR / "lib"
INCLUDE_DIR = PACKAGES_DIR / "include"

# Library artifacts cargo may produce on various platforms.
LIB_NAMES = (
    "libkylinmask.so",   # Linux shared
    "libkylinmask.dylib",  # macOS shared
    "libkylinmask.a",    # static (all platforms)
    "kylinmask.dll",     # Windows shared
    "kylinmask.lib",     # Windows import lib
)

# Public headers that must ship alongside the binaries.
HEADERS = (
    REPO_ROOT / "core" / "include" / "kylinmask.h",
    REPO_ROOT / "wrappers" / "cpp" / "include" / "kylinmask.hpp",
)


def log(msg: str) -> None:
    print(f"[package] {msg}")


def target_dir(target: str | None) -> Path:
    """cargo's output dir: target/<triple>/release when cross-compiling."""
    d = REPO_ROOT / "target"
    return d / target / "release" if target else d / "release"


def build(target: str | None = None) -> None:
    log(f"Building core (cargo build --release"
        f"{'' if target is None else ' --target ' + target})")
    cmd = ["cargo", "build", "--release",
           "--manifest-path", str(REPO_ROOT / "Cargo.toml")]
    if target:
        cmd += ["--target", target]
    subprocess.run(cmd, check=True)


def stage(target: str | None = None) -> None:
    tdir = target_dir(target)
    log(f"Staging artifacts into {PACKAGES_DIR} (from {tdir})")
    if PACKAGES_DIR.exists():
        shutil.rmtree(PACKAGES_DIR)
    LIB_DIR.mkdir(parents=True)
    INCLUDE_DIR.mkdir(parents=True)

    for name in LIB_NAMES:
        src = tdir / name
        if src.exists():
            shutil.copy2(src, LIB_DIR / name)

    for hdr in HEADERS:
        if hdr.exists():
            shutil.copy2(hdr, INCLUDE_DIR / hdr.name)
        else:
            log(f"WARNING: header not found, skipped: {hdr}")


def summarize() -> None:
    print()
    log("Summary")
    print("  libraries (dist/packages/lib):")
    for p in sorted(LIB_DIR.iterdir()):
        print(f"    {p}")
    print("  headers (dist/packages/include):")
    for p in sorted(INCLUDE_DIR.iterdir()):
        print(f"    {p}")
    log("Done.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the Rust core and stage artifacts into dist/packages/.")
    parser.add_argument("--target", default=None,
                        help="Rust target triple to cross-compile for "
                             "(e.g. x86_64-apple-darwin); default: host")
    args = parser.parse_args()

    log(f"repo root:    {REPO_ROOT}")
    log(f"packages dir: {PACKAGES_DIR}")
    build(args.target)
    stage(args.target)
    summarize()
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
