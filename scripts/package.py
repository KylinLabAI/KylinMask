#!/usr/bin/env python3
"""package.py — build the Rust core and stage artifacts into dist/packages/.

Cross-platform replacement for the old package.sh (Unix) and package.ps1
(Windows) twins. Run with:

    python3 scripts/package.py

Steps:
  1. cargo build --release (libkylinmask cdylib + staticlib).
  2. Stage the shared/static libraries and the public C/C++ headers into
     dist/packages/{lib,include}.
  3. Echo a summary of what was packaged.

All paths are resolved relative to the repo root (the parent of scripts/).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = (Path(__file__).resolve().parent.parent).resolve()
TARGET_DIR = REPO_ROOT / "target" / "release"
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


def build() -> None:
    log("Building core (cargo build --release)")
    subprocess.run(
        ["cargo", "build", "--release", "--manifest-path", str(REPO_ROOT / "Cargo.toml")],
        check=True,
    )


def stage() -> None:
    log(f"Staging artifacts into {PACKAGES_DIR}")
    if PACKAGES_DIR.exists():
        shutil.rmtree(PACKAGES_DIR)
    LIB_DIR.mkdir(parents=True)
    INCLUDE_DIR.mkdir(parents=True)

    for name in LIB_NAMES:
        src = TARGET_DIR / name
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
    log(f"repo root:    {REPO_ROOT}")
    log(f"packages dir: {PACKAGES_DIR}")
    build()
    stage()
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
