#!/usr/bin/env python3
"""Launch the consumer E2E apps, collect their canonical result payloads.

Internal helper of the E2E suite — `scripts/build.py build --e2e` (--build-only)
and `scripts/build.py test --e2e` call into this script; it is also usable
standalone during verification. Never run by CI directly (CI YAML only calls
scripts/build.py).

Responsibilities:
  1. keep the declared SDK restored once per suite run: `kyart install --frozen`
     from test/e2e/kylinartifacts.lock is NOT unconditional. A lock-verified
     readiness gate proves the local vendor tree already holds the locked bytes
     (store entry, slot set, sha256, link provenance) and then skips KyArt
     entirely; anything unproven — missing, wrong version, wrong sha, missing
     slot — restores. `--skip-install` is a hard no-restore override,
     `--force-install` restores even a ready tree, and both together is an
     error. A restore runs with a process-scoped empty Git credential helper so
     macOS never opens a keychain dialog; `KYLINMASK_E2E_ALLOW_GUI_CRED=1`
     opts back in for a private mirror that needs a configured helper;
  2. build + run each selected app via ITS OWN ecosystem tooling (run.py never
     inlines per-language knowledge beyond each app's command line); every
     command's combined output is logged under build/e2e/logs/ (the
     failure-artifact record);
  3. write `build/e2e/results/<app>.json` (compared payload) and
     `build/e2e/reports/<app>.json` (environment report, never compared);
  4. report every cell as PASS / FAIL / SKIP [reason] — a missing toolchain,
     device or published slot is an explicit counted skip, never a silent
     green; `--strict` turns any skip into a hard failure.

Selection: `--app <name>` (repeatable), `--platform <slug>`, `--lang <token>`,
or `--all`. `--build-only` restores deps + compiles the selected apps and never
runs them (the `build --e2e` path).
Exit codes: 0 = every selected cell passed (skips allowed without --strict);
1 = at least one failure or (with --strict) one skip.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SUITE = REPO_ROOT / "test" / "e2e"
OUT_RESULTS = REPO_ROOT / "build" / "e2e" / "results"
OUT_REPORTS = REPO_ROOT / "build" / "e2e" / "reports"
OUT_LOGS = REPO_ROOT / "build" / "e2e" / "logs"
CASES = SUITE / "cases" / "v1.json"
PIN = "v0.1.0-rc4"

HOST_OS = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}[os.uname().sysname]
HOST_ARCH = {"arm64": "arm64", "x86_64": "x64", "aarch64": "arm64"}[os.uname().machine]
HOST_PLATFORM = f"{HOST_OS}-{HOST_ARCH}"

# --lang token → the language token a cell's `language` field starts with
# (the store slot grammar cannot express `c++`, so the C/C++ cell reads
# `c/c++`; the ts-any package is consumed through Node).
LANG_ALIASES = {"cpp": "c/c++", "ts": "node"}

# -- dependency restore: lock-verified readiness + non-interactive Git -- #
MANIFEST = SUITE / "kylinartifacts.json"
LOCK = SUITE / "kylinartifacts.lock"
LOCK_LABEL = Path("test/e2e/kylinartifacts.lock").as_posix()
SLOT_INDEX = ".kyart-store.json"   # KyArt's materialized-slot index (R2)
STORE_ENTRY_PREFIX = "store"

# Git's documented way to reset a credential-helper list: an empty helper value
# at highest priority. `GIT_CONFIG_COUNT=1` also makes inherited GIT_CONFIG_*
# entries inert for this child only, so the system/user `osxkeychain` helpers
# are never consulted.
EMPTY_CRED_HELPER_ENV = {
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "credential.helper",
    "GIT_CONFIG_VALUE_0": "",
}
GUI_CRED_OPT_OUT = "KYLINMASK_E2E_ALLOW_GUI_CRED"

# Slot grammar (`.unify_package_config.md` §4.1): a wrapper slot is
# `<language>-any`, a core slot is a bare `<os>-<arch>`.
LANGUAGE_TOKENS = {"ts", "python", "rust", "go", "dart", "flutter", "kotlin",
                   "java", "swift", "c", "cplusplus", "objc", "objcplusplus",
                   "csharp", "wasm", "arkts", "data"}


def lang_selected(token, language):
    want = LANG_ALIASES.get(token, token)
    return language.split()[0] == want


def kyart_cmd() -> str:
    """The kyart entry point: $KYART, `kyart` on PATH, or the sibling
    KylinArtifacts checkout (the canonical tooling location in this
    workspace)."""
    env = os.environ.get("KYART")
    if env:
        return env
    found = shutil.which("kyart")
    if found:
        return found
    sibling = REPO_ROOT.parent / "KylinLab.OPC" / "KylinArtifacts" / "scripts" / "kyart.py"
    if sibling.is_file():
        return f"python3 {sibling}"
    sys.exit("error: kyart not found (set $KYART or put `kyart` on PATH)")


def sh(cmd, cwd, env=None, capture=False, log_file=None):
    """Run one command. With `log_file`, the combined output is tee'd into
    build/e2e/logs/ (the failure-artifact record) and echoed here."""
    e = dict(os.environ)
    if env:
        e.update({k: str(v) for k, v in env.items()})
    if log_file is not None:
        capture = True
    r = subprocess.run(cmd, cwd=cwd, env=e, shell=isinstance(cmd, str),
                       text=True, capture_output=capture)
    out, err = r.stdout or "", r.stderr or ""
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text(out + (("\n[stderr]\n" + err) if err else ""),
                            encoding="utf-8", errors="replace")
    if out:
        print(out.rstrip())
    if r.returncode != 0 and err:
        print(err.rstrip()[-2000:])
    return r.returncode


def have(tool: str) -> bool:
    return shutil.which(tool) is not None


# ── Dependency restore: lock-verified readiness gate (TODO-017) ──────────────
def kyart_store_root() -> Path:
    """The KyArt machine store root.

    Mirrors `store_root()` in KylinArtifacts `scripts/dedup.py` (same env
    override, same platform defaults) instead of importing the external tool:
    the readiness gate must decide without invoking KyArt at all.
    """
    configured = os.environ.get("KYLIN_ARTIFACTS_STORE")
    if configured:
        return Path(os.path.abspath(os.path.expanduser(configured)))
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local")
        return Path(base, "kylin", "kylinartifacts-store")
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return Path(base, "kylin", "kylinartifacts-store")


def _load_json(path):
    """Parsed JSON object, or None when the file is absent/unreadable/not an object."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def slot_language(slot):
    """The wrapper language of `ts-any`, or None for a core `<os>-<arch>` slot."""
    if not slot or slot == "any":
        return None
    first = str(slot).split("-", 1)[0]
    return first if first in LANGUAGE_TOKENS else None


def read_slot_index(version_dir):
    """KyArt's materialized-slot index (`slots` map) — {} when absent/invalid."""
    data = _load_json(Path(version_dir) / SLOT_INDEX)
    slots = data.get("slots") if data else None
    return slots if isinstance(slots, dict) else {}


def slot_present(version_dir, slot):
    """Index AND bytes: a slot entry alone is not proof (R2 self-healing rule)."""
    version_dir = Path(version_dir)
    lang = slot_language(slot)
    if lang:
        d = version_dir / lang
        return d.is_dir() and any(d.iterdir())
    if (version_dir / "include").is_dir():
        return True
    if (version_dir / "lib" / slot).is_dir():
        return True
    if not version_dir.is_dir():
        return False
    return any(p.name != SLOT_INDEX for p in version_dir.iterdir())


def _first_file(path, skip_index=False):
    """First regular file under `path` (sorted walk), or None."""
    path = Path(path)
    if path.is_file():
        return path
    if not path.is_dir():
        return None
    for name in sorted(path.iterdir(), key=lambda p: p.name):
        if skip_index and name.name == SLOT_INDEX:
            continue
        found = _first_file(name)
        if found is not None:
            return found
    return None


def _slot_anchor(version_dir, slot):
    """One file that represents the slot's bytes (hardlink provenance proof)."""
    version_dir = Path(version_dir)
    lang = slot_language(slot)
    if lang:
        return _first_file(version_dir / lang)
    for candidate in (version_dir / "include", version_dir / "lib" / slot, version_dir):
        found = _first_file(candidate, skip_index=True)
        if found is not None:
            return found
    return None


def vendor_link_proves_entry(link_path, entry_dir, slots) -> bool:
    """True when the vendor link still IS the store entry.

    softlink / junction: one directory link whose real target is exactly the
    entry dir. hardlink: a real dir mirroring the entry file-for-file, so every
    slot's anchor file must share an inode with the store's copy — a directory
    full of plain copies proves nothing and is rejected (fail closed).
    """
    link_path, entry_dir = Path(link_path), Path(entry_dir)
    if not os.path.lexists(link_path) or not entry_dir.is_dir():
        return False
    if os.path.islink(link_path):
        target = os.path.normcase(os.path.realpath(link_path))
        base = os.path.normcase(os.path.realpath(entry_dir))
        return target == base                    # a directory symlink to the entry
    if not link_path.is_dir():
        return False
    # A real directory (file-level hardlinks) or a Windows junction, whose
    # contents are the entry's own files: prove each slot's anchor by inode.
    for slot in slots:
        anchor = _slot_anchor(entry_dir, slot)
        if anchor is None:
            return False
        mirror = link_path / anchor.relative_to(entry_dir)
        try:
            if not mirror.is_file() or not os.path.samestat(os.stat(anchor),
                                                             os.stat(mirror)):
                return False
        except OSError:
            return False
    return True


def _store_entry_dir(store_root, store_entry, product, version):
    """`<store_root>/store/<product>/<version>`, or None if the lock's key disagrees."""
    parts = [p for p in str(store_entry).replace("\\", "/").split("/") if p]
    if parts != [STORE_ENTRY_PREFIX, product, version]:
        return None
    return Path(store_root).joinpath(*parts)


def dependency_readiness(suite=SUITE, host_platform=HOST_PLATFORM, store=None):
    """(ready, reason) — do the local vendor bytes prove the committed lock?

    Every check fails closed: anything the gate cannot prove means "restore",
    never "skip". Checks: manifest↔lock agreement, a host-platform proof, a
    vendor link that resolves to the exact store entry, an index that contains
    every locked slot, the locked core sha256 matching the store index, and
    real bytes behind every slot.
    """
    manifest = _load_json(Path(suite) / MANIFEST.name)
    if manifest is None:
        return False, "missing or unreadable %s" % Path(MANIFEST.name).as_posix()
    lock = _load_json(Path(suite) / LOCK.name)
    if lock is None:
        return False, "missing or unreadable %s" % Path(LOCK.name).as_posix()
    declared = [d for d in manifest.get("dependencies") or [] if isinstance(d, dict)]
    if not declared:
        return False, "%s declares no dependencies" % Path(MANIFEST.name).as_posix()
    locked = {d.get("product"): d for d in lock.get("dependencies") or []
              if isinstance(d, dict)}
    store_root = Path(store) if store else kyart_store_root()

    for dep in declared:
        product = str(dep.get("product") or "")
        entry = locked.get(product)
        if not product or entry is None:
            return False, "the lock has no entry for %r" % (product or "an unnamed product")
        version = str(entry.get("version") or "")
        pinned = str(dep.get("version") or "")
        if pinned and pinned != version:
            return False, "%s: manifest pins %s but the lock holds %s" % (product, pinned, version)
        proof = (entry.get("platforms") or {}).get(host_platform)
        if not isinstance(proof, dict):
            return False, "%s: the lock has no proof for %s" % (product, host_platform)
        locked_slots = list(proof.get("slots") or [])
        if not locked_slots:
            return False, "%s: the locked proof for %s names no slots" % (product, host_platform)
        locked_sha = str(proof.get("sha256") or "").lower()
        if not locked_sha:
            return False, "%s: the locked proof for %s carries no sha256" % (product, host_platform)

        store_entry = str(entry.get("store_entry") or "")
        if not store_entry:
            store_entry = "/".join([STORE_ENTRY_PREFIX, product, version])
        entry_dir = _store_entry_dir(store_root, store_entry, product, version)
        if entry_dir is None:
            return False, "%s: store_entry %r is not store/<product>/<version>" % (product, store_entry)
        if not entry_dir.is_dir():
            return False, "%s: store entry missing at %s" % (product, entry_dir)
        index = read_slot_index(entry_dir)
        if not index:
            return False, "%s: no usable %s in %s" % (product, SLOT_INDEX, entry_dir)
        missing_index = sorted(set(locked_slots) - set(index))
        if missing_index:
            return False, "%s: store index lacks locked slot(s) %s" % (
                product, ", ".join(missing_index))
        core = index.get(host_platform)
        index_sha = str(core.get("sha256") or "").lower() if isinstance(core, dict) else ""
        if index_sha != locked_sha:
            return False, "%s: store sha256 %s != locked %s for %s" % (
                product, index_sha or "<none>", locked_sha, host_platform)
        missing_bytes = [s for s in locked_slots if not slot_present(entry_dir, s)]
        if missing_bytes:
            return False, "%s: store bytes missing for slot(s) %s" % (
                product, ", ".join(missing_bytes))

        link = str(entry.get("link") or "")
        if not link:
            return False, "%s: the lock records no vendor link" % product
        link_path = Path(link) if os.path.isabs(link) else Path(suite) / link
        if not os.path.lexists(link_path):
            return False, "%s: vendor link missing at %s" % (product, link_path)
        if not vendor_link_proves_entry(link_path, entry_dir, locked_slots):
            return False, "%s: %s does not resolve to %s" % (product, link_path, entry_dir)
    return True, "ready"


def install_env(allow_gui_cred=None):
    """The environment for the `kyart install --frozen` child process tree.

    Default: a highest-priority empty `credential.helper`, which resets Git's
    helper list so the system and user `osxkeychain` entries are ignored for
    that process only — the public read-only restore needs no credential and
    must not open a macOS keychain dialog. `GIT_TERMINAL_PROMPT=0` still blocks
    the terminal prompt. With the documented opt-out the inherited
    configuration is left untouched, for a private mirror whose helper is
    legitimately required.
    """
    if allow_gui_cred is None:
        allow_gui_cred = os.environ.get(GUI_CRED_OPT_OUT) == "1"
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    if not allow_gui_cred:
        env.update(EMPTY_CRED_HELPER_ENV)
    return env


def dependency_action(force_install=False, skip_install=False, suite=SUITE,
                      host_platform=HOST_PLATFORM, store=None):
    """(action, reason) — 'skip' or 'install' for this run.

    --skip-install is a hard override with no readiness gate; --force-install
    always restores; otherwise readiness decides (ready -> skip, else restore).
    The conflicting combination is rejected at the CLI boundary before this.
    """
    if skip_install:
        return "skip", "--skip-install (hard override, no readiness gate)"
    if force_install:
        return "install", "--force-install (restore even when ready)"
    ready, reason = dependency_readiness(suite, host_platform, store)
    return ("skip" if ready else "install"), reason


def _annotate_log(path, meta, outcome):
    """Prepend decision context and append the outcome to an existing log."""
    path = Path(path)
    try:
        body = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    except OSError:
        body = ""
    head = "".join("[%s] %s\n" % (key, value) for key, value in meta)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(head + body + "[outcome] exit=%s\n" % outcome,
                    encoding="utf-8")


class App:
    """One matrix cell: canonical name, its platform/language, and how this
    suite builds + runs it. `runnable()` answers for THIS host; `skip_reason`
    is the recorded justification when it answers False."""

    platform = ""
    language = ""
    cell = ""
    supports_negative = True          # desktop override available

    def __init__(self):
        self.dir = SUITE / "apps" / type(self).__name__

    def log_path(self, tag):
        """Per-app failure-artifact log (build/e2e/logs/<App>.<tag>.log)."""
        return OUT_LOGS / f"{type(self).__name__}.{tag}.log"

    def vendor(self):
        return self.dir.resolve().parents[1] / "vendor" / "kylinmask"

    def runnable(self):              # pragma: no cover - overridden
        return False

    def skip_reason(self):
        return "not runnable on this host"

    def build(self):                 # pragma: no cover - overridden
        return 0

    def run(self, out_json):         # pragma: no cover - overridden
        return 1

    def execute(self, mode):
        out = OUT_RESULTS / (f"{type(self).__name__}.json" if mode == "default"
                             else f"{type(self).__name__}.negative.json")
        return self.run(out) if mode == "default" else self.run_negative(out)

    def run_negative(self, out_json):
        """Default negative run: same CLI with --negative-missing-lib."""
        return self.run(out_json, extra=["--negative-missing-lib"], tag="negative")

    def args(self, out_json, extra=()):
        return ["--cases", str(CASES), "--out", str(out_json),
                "--report", str(OUT_REPORTS / f"{type(self).__name__}.json"), *extra]


class SampleMacNodeTest(App):
    platform, language, cell = "darwin-x64 + darwin-arm64", "node (ts-any)", "P2"

    def runnable(self):
        return HOST_OS == "darwin" and have("node") and have("npm")

    def skip_reason(self):
        return "needs macOS + Node toolchain"

    def build(self):
        # The published ts-any package carries a prebuilt NAPI addon; npm runs
        # its own install lifecycle. A packaging defect (broken addon, missing
        # bundled core slice) surfaces here as the cell's environment failure.
        return sh("npm install --no-audit --no-fund", self.dir, capture=True,
                  log_file=self.log_path("build"))

    def run(self, out_json, extra=(), tag="default"):
        return sh(["node", "main.mjs", *self.args(out_json, extra)],
                  self.dir, env={"VENDOR_DIR": self.vendor()},
                  log_file=self.log_path(tag))


class SampleMacPythonTest(App):
    platform, language, cell = "darwin-x64 + darwin-arm64", "python", "L1"

    def runnable(self):
        return (HOST_OS == "darwin" and have("python3")
                and (self.vendor() / "python").is_dir())

    def skip_reason(self):
        if not (self.vendor() / "python").is_dir():
            return ("published python-any slot not restorable on this host "
                    "(offline; not in the machine store)")
        return "needs macOS + python3"

    def build(self):
        return 0                        # source-only ctypes binding

    def run(self, out_json, extra=(), tag="default"):
        return sh(["python3", "main.py", *self.args(out_json, extra)],
                  self.dir, env={
                      "VENDOR_DIR": self.vendor(),
                      "PYTHONPATH": self.vendor() / "python",
                  },
                  log_file=self.log_path(tag))


class SampleMacRustTest(App):
    platform, language, cell = "darwin-x64 + darwin-arm64", "rust", "L2"

    def runnable(self):
        return have("cargo")

    def skip_reason(self):
        return "needs cargo"

    def build(self):
        env = {"CARGO_TARGET_DIR": REPO_ROOT / "build" / "e2e" / "rust",
               "KYLINMASK_VENDOR": self.vendor(),
               "KYLINMASK_PLATFORM": HOST_PLATFORM}
        return sh("cargo build --release --offline", self.dir, env=env, capture=True,
                  log_file=self.log_path("build"))

    def run(self, out_json, extra=(), tag="default"):
        env = {"KYLINMASK_VENDOR": self.vendor(),
               "KYLINMASK_PLATFORM": HOST_PLATFORM}
        return sh([REPO_ROOT / "build" / "e2e" / "rust" / "release" / "sample-mac-rust-test",
                   *self.args(out_json, extra)], self.dir, env=env,
                  log_file=self.log_path(tag))


class SampleMacJavaTest(App):
    platform, language, cell = "darwin-x64", "java", "L3"

    def runnable(self):
        return (HOST_PLATFORM == "darwin-x64" and have("java")
                and (self.vendor() / "java").is_dir())

    def skip_reason(self):
        if not (self.vendor() / "java").is_dir():
            return ("published java-any slot not restorable on this host "
                    "(offline; not in the machine store)")
        return "needs macOS x64 + a JDK"

    def build(self):
        return 0

    def run(self, out_json, extra=(), tag="default"):
        return sh(["java", "Main.java", *self.args(out_json, extra)],
                  self.dir, env={"VENDOR_DIR": self.vendor()},
                  log_file=self.log_path(tag))


class SampleMacWasmTest(App):
    platform, language, cell = "darwin (headless browser)", "js-lite (wasm-any)", "L5"

    def runnable(self):
        return (have("node") and (self.vendor() / "wasm").is_dir()
                and (have("chromium") or have("google-chrome")
                     or Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome").exists()))

    def skip_reason(self):
        if not (self.vendor() / "wasm").is_dir():
            return ("published wasm-any slot not restorable on this host "
                    "(offline; not in the machine store)")
        return "needs a headless Chromium"

    def build(self):
        return 0

    def run(self, out_json, extra=(), tag="default"):
        return sh(["node", "main.mjs", *self.args(out_json, extra)],
                  self.dir, env={"VENDOR_DIR": self.vendor()},
                  log_file=self.log_path(tag))


class SampleWinGoTest(App):
    platform, language, cell = "windows-x64", "go (cgo)", "P1"
    supports_negative = False       # DLL load override is Windows-specific

    def runnable(self):
        return HOST_OS == "windows" and have("go")

    def skip_reason(self):
        return "needs a windows-x64 host (cgo DLL load path)"

    def build(self):
        return 0

    def run(self, out_json, extra=(), tag="default"):
        return sh(["go", "run", ".", *self.args(out_json, extra)],
                  self.dir, env={"VENDOR_DIR": self.vendor()},
                  log_file=self.log_path(tag))


class SampleLinuxCppTest(App):
    platform, language, cell = "linux-x64", "c/c++ (C ABI)", "P3"

    def runnable(self):
        return HOST_OS == "linux" and have("g++")

    def skip_reason(self):
        return "needs a linux-x64 host (public C header + .so linkage)"

    def build(self):
        return 0

    def run(self, out_json, extra=(), tag="default"):
        return sh(["./sample", *self.args(out_json, extra)],
                  self.dir, env={"VENDOR_DIR": self.vendor()},
                  log_file=self.log_path(tag))


class SampleIOSSwiftTest(App):
    platform, language, cell = "ios-arm64 (device + simulator)", "swift", "P4"
    supports_negative = False

    def runnable(self):
        return False

    def skip_reason(self):
        return "needs an iOS device/simulator + Xcode runner cell"

    def build(self):
        return 0

    def run(self, out_json, extra=(), tag="default"):
        return 2


class SampleAndroidKotlinTest(App):
    platform, language, cell = "android-arm64", "kotlin", "P5"
    supports_negative = False

    def runnable(self):
        return False

    def skip_reason(self):
        return "needs an arm64 Android emulator/device runner cell"

    def build(self):
        return 0

    def run(self, out_json, extra=(), tag="default"):
        return 2


class SampleOhosArkTSTest(App):
    platform, language, cell = "ohos-arm64", "arkts", "P6"
    supports_negative = False

    def runnable(self):
        return False

    def skip_reason(self):
        return "needs an OHOS device/DevEco runner cell (arkts wrapper slot not yet published)"

    def build(self):
        return 0

    def run(self, out_json, extra=(), tag="default"):
        return 2


class SampleAndroidDartTest(App):
    platform, language, cell = "android-arm64", "dart (Flutter)", "L4"
    supports_negative = False

    def runnable(self):
        return False

    def skip_reason(self):
        return "needs an arm64 Android emulator/device runner cell"

    def build(self):
        return 0

    def run(self, out_json, extra=(), tag="default"):
        return 2


APPS = {c.__name__: c for c in [
    SampleWinGoTest, SampleMacNodeTest, SampleLinuxCppTest, SampleIOSSwiftTest,
    SampleAndroidKotlinTest, SampleOhosArkTSTest, SampleMacPythonTest,
    SampleMacRustTest, SampleMacJavaTest, SampleAndroidDartTest,
    SampleMacWasmTest,
]}


def install_deps(reason):
    """Restore from the committed lock with a non-interactive Git credential layer."""
    log_file = OUT_LOGS / "kyart-install.log"
    allow_gui_cred = os.environ.get(GUI_CRED_OPT_OUT) == "1"
    helper_state = ("gui_cred_helper=enabled (%s=1)" % GUI_CRED_OPT_OUT
                    if allow_gui_cred else
                    "gui_cred_helper=disabled (empty credential.helper)")
    print(f"==> restoring from {LOCK_LABEL} with "
          f"kyart install --frozen ({reason})")
    print(f"==> {helper_state}; GIT_TERMINAL_PROMPT=0")
    r = sh(f"{kyart_cmd()} install --frozen", SUITE, env=install_env(allow_gui_cred),
           capture=True, log_file=log_file)
    _annotate_log(log_file,
                  [("decision", "action=install reason=%s" % reason),
                   ("credential", helper_state),
                   ("command", "kyart install --frozen")],
                  r)
    if r != 0:
        print(f"FAIL kyart install --frozen (exit {r}) — restore the committed "
              f"lock before running the matrix (log: {log_file})")
        return r
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--app", action="append", metavar="NAME",
                    help="e2e cell to select (repeatable, case-insensitive; use --list)")
    ap.add_argument("--platform", action="append",
                    help="select every app whose platform contains this slug (repeatable)")
    ap.add_argument("--lang", action="append",
                    help="select every app whose language token matches this language "
                         "(repeatable; aliases: cpp=c/c++, ts=node)")
    ap.add_argument("--all", action="store_true", help="the full 11-app matrix")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--build-only", action="store_true",
                    help="restore deps + compile the selected apps; never run them "
                         "(the `scripts/build.py build --e2e` path)")
    ap.add_argument("--strict", action="store_true",
                    help="a missing toolchain/device/slot fails the cell")
    ap.add_argument("--skip-install", action="store_true",
                    help="hard override: never run `kyart install --frozen`, no "
                         "readiness gate (deps you restored yourself)")
    ap.add_argument("--force-install", action="store_true",
                    help="always run `kyart install --frozen`, even when the vendor "
                         "tree already matches the lock")
    args = ap.parse_args()

    if args.skip_install and args.force_install:
        print("error: --skip-install and --force-install are mutually exclusive — "
              "drop one (the lock-verified readiness gate is the default)")
        return 2

    if args.list:
        for name in sorted(APPS):
            a = APPS[name]()
            print(f"{name:26s} {a.cell:3s} {a.language:16s} {a.platform}")
        return 0

    if args.all:
        selected = list(APPS)
    elif args.app:
        by_lower = {n.lower(): n for n in APPS}
        selected = []
        for a in args.app:
            name = APPS.get(a) or by_lower.get(a.lower())
            if not name:
                print(f"unknown app '{a}' (use --list)")
                return 1
            selected.append(name)
    elif args.platform:
        selected = [n for n, c in APPS.items()
                    if any(slug in c().platform for slug in args.platform)]
        if not selected:
            print(f"no app matches --platform {args.platform}")
            return 1
    elif args.lang:
        selected = [n for n, c in APPS.items()
                    if any(lang_selected(lang, c().language) for lang in args.lang)]
        if not selected:
            print(f"no app matches --lang {args.lang}")
            return 1
    else:
        ap.error("select cells with --app / --platform / --lang / --all (or --list)")

    action, reason = dependency_action(args.force_install, args.skip_install)
    if action == "skip":
        if args.skip_install:
            print("==> --skip-install: kyart install skipped by explicit override "
                  "(no readiness gate)")
        else:
            print(f"==> deps already satisfy {LOCK_LABEL}; skip kyart install")
    elif install_deps(reason) != 0:
        return 2
    OUT_RESULTS.mkdir(parents=True, exist_ok=True)
    OUT_REPORTS.mkdir(parents=True, exist_ok=True)
    OUT_LOGS.mkdir(parents=True, exist_ok=True)

    failed = skipped = passed = 0
    for name in selected:
        app = APPS[name]()
        if not app.runnable():
            skipped += 1
            print(f"skip [{name}] {app.skip_reason()}")
            continue
        print(f"==> build {name} ({app.cell} {app.language})")
        if app.build() != 0:
            failed += 1
            print(f"FAIL [{name}] build failed (exit code 2 — environment/setup; "
                  f"log: {app.log_path('build')})")
            continue
        if args.build_only:
            passed += 1
            print(f"pass [{name}] build only (not run)")
            continue
        r = app.execute("default")
        if r == 0:
            passed += 1
            print(f"pass [{name}] default mode")
        else:
            failed += 1
            print(f"FAIL [{name}] default mode exit {r} "
                  f"({'environment/setup' if r == 2 else 'functional/conformance'})")
        if app.supports_negative:
            rn = app.execute("negative")
            if rn == 0:
                passed += 1
                print(f"pass [{name}] negative mode")
            else:
                failed += 1
                print(f"FAIL [{name}] negative mode exit {rn}")

    print(f"\ncells: {passed} passed, {failed} failed, {skipped} skipped "
          f"(strict={'on' if args.strict else 'off'})")
    if failed or (args.strict and skipped):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
