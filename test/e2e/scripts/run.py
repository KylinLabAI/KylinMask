#!/usr/bin/env python3
"""Launch the consumer E2E apps, collect their canonical result payloads.

Internal helper of the E2E suite — `scripts/build.py build --e2e` (--build-only)
and `scripts/build.py test --e2e` call into this script; it is also usable
standalone during verification. Never run by CI directly (CI YAML only calls
scripts/build.py).

Responsibilities:
  1. restore the declared SDK once per suite run: `kyart install --frozen`
     from test/e2e/kylinartifacts.lock (skippable with --skip-install);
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
                      "KYLINMASK_LIB": self.vendor() / "lib" / HOST_PLATFORM /
                                       ("libkylinmask.dylib" if HOST_OS == "darwin"
                                        else "libkylinmask.so"),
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


def install_deps(strict):
    print(f"==> kyart install --frozen ({SUITE})")
    r = sh(f"{kyart_cmd()} install --frozen", SUITE, capture=True,
           log_file=OUT_LOGS / "kyart-install.log")
    if r != 0:
        print(f"FAIL kyart install --frozen (exit {r}) — restore the committed "
              f"lock before running the matrix")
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
                    help="skip `kyart install --frozen` (deps already restored)")
    args = ap.parse_args()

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

    if not args.skip_install:
        if install_deps(args.strict) != 0:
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
