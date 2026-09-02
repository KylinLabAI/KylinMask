#!/usr/bin/env bash
# package.sh — build the Rust core and stage artifacts into dist/packages/.
#
#   ./scripts/package.sh
#
# Steps:
#   1. cargo build --release (libkylinmask cdylib + staticlib).
#   2. Stage the shared/static libraries and the public C header into
#      dist/packages/{lib,include}.
#   3. Echo a summary of what was packaged.
#
# All paths are resolved relative to the repo root.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_DIR="$REPO_ROOT/target/release"
PACKAGES_DIR="$REPO_ROOT/dist/packages"
LIB_DIR="$PACKAGES_DIR/lib"
INCLUDE_DIR="$PACKAGES_DIR/include"

echo "[package] repo root:    $REPO_ROOT"
echo "[package] packages dir: $PACKAGES_DIR"

# 1) Build.
echo "[package] Building core (cargo build --release)"
cargo build --release --manifest-path "$REPO_ROOT/Cargo.toml"

# 2) Stage into dist/packages/{lib,include}.
echo "[package] Staging artifacts into $PACKAGES_DIR"
rm -rf "$PACKAGES_DIR"
mkdir -p "$LIB_DIR" "$INCLUDE_DIR"

shopt -s nullglob
libs=("$TARGET_DIR"/libkylinmask.so "$TARGET_DIR"/libkylinmask.dylib \
      "$TARGET_DIR"/libkylinmask.a "$TARGET_DIR"/kylinmask.dll \
      "$TARGET_DIR"/kylinmask.lib)
for lib in "${libs[@]}"; do
    [ -e "$lib" ] && cp "$lib" "$LIB_DIR/"
done
shopt -u nullglob

cp "$REPO_ROOT/core/include/kylinmask.h" "$INCLUDE_DIR/"
# C++ wrapper header — C++ consumers (e.g. KylinOCR's unified logger) include
# <kylinmask.hpp>, so the artifact must ship it alongside the C header.
cp "$REPO_ROOT/wrappers/cpp/include/kylinmask.hpp" "$INCLUDE_DIR/"

# 3) Summary.
echo
echo "[package] Summary"
echo "  libraries (dist/packages/lib):"
for lib in "$LIB_DIR"/*; do
    [ -e "$lib" ] && echo "    $lib"
done
echo "  headers (dist/packages/include):"
for hdr in "$INCLUDE_DIR"/*; do
    [ -e "$hdr" ] && echo "    $hdr"
done
echo "[package] Done."
