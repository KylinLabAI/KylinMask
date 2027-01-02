#!/usr/bin/env python3
"""validate_release_assets.py — release-asset contract gate (TODO-011).

Validates every `kylinmask-<version>-*` asset staged in build/dist/ against the
publish contract (kylin-sdk-architecture.md §3–§7, unified-build-publish-engine.md
§11–§14) BEFORE anything is pushed:

  * byte-identical asset names — `<product>-<version>-[<language>-]<platform>.<ext>`
    with the version token v-prefixed and platform tokens drawn ONLY from the
    documented set (`x64` normalization: `amd64` / `x86_64` never appear on disk);
  * the single-asset 2 GiB limit — fail-closed (each platform is already its own
    slice; a slice that still exceeds the limit must shrink, not split ad hoc);
  * core slices (`kylinmask-<v>-<platform>.tar.gz`) — the documented in-package
    layout (`lib/<os>-<arch>/`, `include/`, `LICENSE`, `README.md`,
    `<product>.json`, no outer wrapper dir) and a fail-closed sha256 round-trip:
    every `files[]` entry must match the archive byte-for-byte and every archive
    file (except `<product>.json` itself) must be listed — additive-only manifest,
    no silent extras;
  * thin wrappers — no bundled core (`include/` at the archive root, or
    `lib|native/<os>-<arch>/` embeds), except the two documented platform-bound
    exceptions (kotlin-android-arm64 AAR, arkts-ohos-arm64 HAR), which MUST carry
    the core instead;
  * `--roundtrip` — the producer→consumer regression: extract a core slice and
    load it like a consumer (ctypes, `kylinmask_version()`), fail-closed.

Usage:
    python3 scripts/validate_release_assets.py --version v0.1.0-rc4
    python3 scripts/validate_release_assets.py --version v0.1.0-rc4 --roundtrip

Exit 0 = every asset conforms; non-zero = first violation class printed loudly.
`build.py package` and `build.py publish` run this gate automatically (fail-closed).
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import platform
import re
import sys
import tarfile
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DIST = REPO_ROOT / "build" / "dist"
PRODUCT = "kylinmask"

VERSION_TOKEN_RE = re.compile(r"^v\d+(?:\.\d+)*(?:-rc\d+)?$")

# Core-slice platform slugs (the ONLY native platform tokens on disk; arch is
# always the user-facing `x64`/`arm64`, never `amd64`/`x86_64`).
CORE_PLATFORMS = {
    "darwin-arm64", "darwin-x64", "linux-x64", "windows-x64",
    "ios-arm64", "android-arm64", "ohos-arm64",
}

# Thin-wrapper labels (platform-independent `-any` default) + the documented
# platform-bound exceptions that carry the core (Android APK jniLibs / HAR libs).
WRAPPER_LABELS = {
    "python-any", "rust-any", "dart-any", "ts-any", "wasm-any",
    "java-any", "kotlin-any", "go-any", "swift-any",
}
CORE_CARRYING_WRAPPERS = {"kotlin-android-arm64", "arkts-ohos-arm64"}
WRAPPER_EXTENSIONS = {"tar.gz", "aar"}

ASSET_RE = re.compile(
    r"^%s-(?P<version>v\d+(?:\.\d+)*(?:-rc\d+)?)-(?P<label>[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)"
    r"\.(?P<ext>tar\.gz|tgz|zip|aar)$" % PRODUCT)

CORE_TOP_LEVEL = {"lib", "include", "LICENSE", "README.md", PRODUCT + ".json"}
FORBIDDEN_ARCH_TOKENS = re.compile(r"(?:^|-)(?:amd64|x86_64|x86-64)(?:-|$|\.)")

SIZE_LIMIT = 2 * 1024 * 1024 * 1024  # single-asset 2 GiB (Engine §11)

_ERRORS: list[str] = []


def error(msg: str):
    _ERRORS.append(msg)
    print("  ERROR: " + msg)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_core_slice(path: Path, version: str, plat: str):
    """Layout + fail-closed sha256 manifest check for one native core slice."""
    with tarfile.open(path, "r:gz") as tf:
        members = tf.getmembers()
        names = [m.name for m in members if m.name.strip()]
        top = {n.replace("\\", "/").split("/")[0] for n in names}
        unexpected = top - CORE_TOP_LEVEL
        if unexpected:
            error("%s: unexpected top-level entries %s — the documented layout is "
                  "lib/<os>-<arch>/ + include/ + LICENSE + README.md + %s.json, no "
                  "outer wrapper dir" % (path.name, sorted(unexpected), PRODUCT))
        if "lib/" + plat not in {n.rstrip("/") for n in names} and \
                not any(n.startswith("lib/" + plat + "/") for n in names):
            error("%s: no platform-addressed lib/%s/ directory (bare version tags of "
                  "the old flat-lib layout are not publishable)" % (path.name, plat))
        if not any(n == "include/kylinmask.h" for n in names):
            error("%s: include/kylinmask.h missing" % path.name)
        manifest_name = PRODUCT + ".json"
        if manifest_name not in names:
            error("%s: %s missing" % (path.name, manifest_name))
            return
        raw = tf.extractfile(manifest_name)
        if raw is None:
            error("%s: %s is not a regular file" % (path.name, manifest_name))
            return
        try:
            manifest = json.loads(raw.read().decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            error("%s: %s is not valid JSON (%s)" % (path.name, manifest_name, exc))
            return
        for key in ("product", "version", "platforms", "files"):
            if key not in manifest:
                error("%s: manifest key '%s' missing (additive-only schema: these "
                      "four are required)" % (path.name, key))
        if manifest.get("product") != PRODUCT:
            error("%s: manifest product %r != %r" % (path.name, manifest.get("product"), PRODUCT))
        if manifest.get("version") != version:
            error("%s: manifest version %r != asset version token %r (byte-identical "
                  "guarantee)" % (path.name, manifest.get("version"), version))
        if manifest.get("platforms") != [plat]:
            error("%s: manifest platforms %r != [%r] (byte-identical guarantee)"
                  % (path.name, manifest.get("platforms"), plat))
        listed = {}
        for entry in manifest.get("files", []) or []:
            if not isinstance(entry, dict) or "path" not in entry or "sha256" not in entry:
                error("%s: manifest files[] entry without path/sha256: %r"
                      % (path.name, entry))
                continue
            listed[entry["path"]] = entry["sha256"]
        actual = {}
        for m in members:
            name = m.name.replace("\\", "/")
            if name.endswith("/") or m.isdir():
                continue
            if name == manifest_name:
                continue
            if not m.isfile():
                error("%s: non-regular archive member %r" % (path.name, name))
                continue
            data = tf.extractfile(m).read()
            actual[name] = hashlib.sha256(data).hexdigest()
        for path_, digest in sorted(actual.items()):
            if path_ not in listed:
                error("%s: archive file %s is NOT listed in %s (additive-only "
                      "manifest — no unlisted files)" % (path.name, path_, manifest_name))
            elif listed[path_] != digest:
                error("%s: sha256 mismatch for %s (manifest %s != actual %s)"
                      % (path.name, path_, listed[path_], digest))
        for path_ in sorted(listed):
            if path_ not in actual:
                error("%s: manifest lists %s but it is not in the archive"
                      % (path.name, path_))


def validate_thin_wrapper(path: Path, label: str):
    """A `-any` wrapper must be thin; the two platform-bound exceptions must not."""
    if label in CORE_CARRYING_WRAPPERS:
        if path.suffix == ".aar":
            import zipfile
            with zipfile.ZipFile(path) as zf:
                if "jni/arm64-v8a/libkylinmask.so" not in zf.namelist():
                    error("%s: platform-bound wrapper without jni/arm64-v8a/libkylinmask.so"
                          % path.name)
            return
        # arkts HAR (tgz): must embed libs/arm64-v8a/libkylinmask_napi.so
        with tarfile.open(path, "r:*") as tf:
            if not any(n.startswith("libs/arm64-v8a/") for n in tf.getnames()):
                error("%s: platform-bound wrapper without libs/arm64-v8a/ core"
                      % path.name)
        return
    core_os = ("linux", "darwin", "windows", "macos", "win32", "android",
               "ios", "ohos", "freebsd")
    if tarfile.is_tarfile(path):
        with tarfile.open(path, "r:*") as tf:
            names = tf.getnames()
    elif path.suffix == ".zip":
        import zipfile
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
    else:
        return
    for name in names:
        parts = name.replace("\\", "/").split("/")
        if len(parts) > 1 and parts[0] == "include":
            error("%s: wrapper is NOT thin — top-level include/ embeds the core "
                  "headers (%s)" % (path.name, name))
            return
        for i, part in enumerate(parts[:-1]):
            if part in ("lib", "native") and "-" in parts[i + 1] \
                    and parts[i + 1].split("-")[0] in core_os:
                error("%s: wrapper is NOT thin — embeds the core (%s)"
                      % (path.name, name))
                return


def roundtrip(path: Path, plat: str):
    """Producer→consumer regression: load the packaged core like a consumer."""
    host = platform.machine().lower()
    host_plat = ("darwin-" + ("arm64" if host in ("arm64", "aarch64") else "x64")
                 if sys.platform == "darwin" else
                 "windows-x64" if sys.platform.startswith("win") else "linux-x64")
    if plat != host_plat:
        print("  roundtrip: skip %s (not the host platform %s)" % (plat, host_plat))
        return
    libname = ("libkylinmask.dylib" if sys.platform == "darwin"
               else "kylinmask.dll" if sys.platform.startswith("win")
               else "libkylinmask.so")
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(path, "r:gz") as tf:
            tf.extractall(tmp)
        lib = Path(tmp) / "lib" / plat / libname
        if not lib.is_file():
            error("%s: roundtrip cannot find lib/%s/%s" % (path.name, plat, libname))
            return
        core = ctypes.CDLL(str(lib))
        core.kylinmask_version.restype = ctypes.c_char_p
        ver = core.kylinmask_version()
        if not ver:
            error("%s: roundtrip loaded the core but kylinmask_version() is empty"
                  % path.name)
            return
        print("  roundtrip: %s -> core %s (loaded from lib/%s/, fail-closed manifest "
              "verified above)" % (path.name, ver.decode(), plat))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dist", default=str(DIST),
                    help="asset staging root (default: build/dist)")
    ap.add_argument("--version", default=None,
                    help="validate ONLY this version's assets (v-prefixed token)")
    ap.add_argument("--roundtrip", action="store_true",
                    help="producer→consumer regression: extract + ctypes-load the "
                         "host platform's core slice")
    args = ap.parse_args()

    dist = Path(args.dist)
    if not dist.is_dir():
        sys.exit("error: no asset staging root at %s — run `package` first" % dist)
    assets = sorted(p for p in dist.iterdir()
                    if p.is_file() and p.name.startswith(PRODUCT + "-")
                    and (args.version is None or ASSET_RE.match(p.name)
                         and ASSET_RE.match(p.name).group("version") == args.version))
    if not assets:
        sys.exit("error: no %s-* asset%s in %s" % (
            PRODUCT, " for " + args.version if args.version else "", dist))
    if args.version:
        # A file scoped to THIS version that still fails the name contract must
        # not escape the gate silently (e.g. a product- or double-prefixed
        # `kylinmask-kylinmask-v...` asset from an unsanitized direct call).
        for stray in sorted(p for p in dist.iterdir()
                            if p.is_file()
                            and p.name.startswith(PRODUCT + "-" + args.version + "-")):
            if stray not in assets:
                error("%s: name does not match the asset contract "
                      "<product>-<version>-[<language>-]<platform>.<ext>" % stray.name)

    print("validating %d release asset(s) in %s" % (len(assets), dist))
    seen = set()
    for path in assets:
        m = ASSET_RE.match(path.name)
        print("- %s" % path.name)
        if m is None:
            error("%s: name does not match the asset contract "
                  "<product>-<version>-[<language>-]<platform>.<ext>" % path.name)
            continue
        version, label, ext = m.group("version"), m.group("label"), m.group("ext")
        if FORBIDDEN_ARCH_TOKENS.search(label):
            error("%s: forbidden arch token (the contract normalizes to x64/arm64)"
                  % path.name)
        if version != args.version:
            error("%s: asset version token %r != requested %r" % (path.name, version, args.version))
        size = path.stat().st_size
        if size > SIZE_LIMIT:
            error("%s: %d bytes exceeds the single-asset 2 GiB limit — each platform "
                  "is already its own slice; shrink the slice instead of splitting"
                  % (path.name, size))
        key = (version, label)
        if key in seen:
            error("%s: duplicate asset label for %s" % (path.name, version))
        seen.add(key)
        if label in CORE_PLATFORMS:
            if ext != "tar.gz":
                error("%s: core slice must be .tar.gz" % path.name)
                continue
            validate_core_slice(path, version, label)
            if args.roundtrip:
                roundtrip(path, label)
        elif label in WRAPPER_LABELS or label in CORE_CARRYING_WRAPPERS:
            if ext not in WRAPPER_EXTENSIONS:
                error("%s: wrapper asset extension .%s not in the contract set %s"
                      % (path.name, ext, sorted(WRAPPER_EXTENSIONS)))
                continue
            validate_thin_wrapper(path, label)
        else:
            error("%s: label '%s' is not a documented core platform or wrapper "
                  "label (byte-identical naming contract)" % (path.name, label))

    if _ERRORS:
        sys.exit("error: %d contract violation(s) across %d asset(s)"
                 % (len(_ERRORS), len(assets)))
    print("OK all %d asset(s) conform to the publish contract" % len(assets))


if __name__ == "__main__":
    main()
