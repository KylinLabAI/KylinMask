#!/usr/bin/env python3
"""conformance.py — cross-language byte-identical conformance orchestrator.

Loads test/fixtures/cases.json and asserts that a language wrapper produces
byte-identical output to the fixture's `expected` for every case (exact string
equality — the cross-language contract).

Usage:
    python3 test/runners/conformance.py --lang python [--lang node]

Languages:
    python  imports wrappers/python/kylinmask directly (ctypes over libkylinmask).
    node    runs test/runners/node_runner.mjs via `node` (wrapper must be built:
            cd wrappers/node && npm install && npm run build).
    dart    runs wrappers/dart/tool/conformance_runner.dart via `dart run`
            from wrappers/dart (run `cd wrappers/dart && dart pub get` first).
    js-lite runs test/runners/jslite_runner.mjs via `node` (WASM binding over
            the Rust core; build first: `npm run build:wasm` in wrappers/js-lite).

Exit code 0 = all cases byte-identical for every requested language.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "test" / "fixtures" / "cases.json"


def run_python(cases: list[dict]) -> list[str]:
    sys.path.insert(0, str(REPO_ROOT / "wrappers" / "python"))
    from kylinmask import Engine  # noqa: E402

    out = []
    for c in cases:
        eng = Engine(json.dumps(c["config"]) if "config" in c else None)
        out.append(eng.mask(c["input"]))
    return out


def run_node(cases: list[dict]) -> list[str]:
    runner = REPO_ROOT / "test" / "runners" / "node_runner.mjs"
    proc = subprocess.run(
        ["node", str(runner), str(FIXTURES)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=REPO_ROOT,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"node runner failed (exit {proc.returncode}): {proc.stderr}")
    return json.loads(proc.stdout)


def run_dart(cases: list[dict]) -> list[str]:
    dart = shutil.which("dart") or "dart"
    # On Windows `dart` is a .bat shim that CreateProcess cannot exec directly.
    if os.name == "nt" and dart.lower().endswith((".bat", ".cmd")):
        cmd = ["cmd", "/c", dart]
    else:
        cmd = [dart]
    proc = subprocess.run(
        cmd + [
            "run",
            "tool/conformance_runner.dart",
            str(FIXTURES),
        ],
        capture_output=True,
        cwd=REPO_ROOT / "wrappers" / "dart",
    )
    # Decode manually: the default text mode uses the Windows locale codec
    # (e.g. GBK) which cannot round-trip the UTF-8 fixture output.
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"dart runner failed (exit {proc.returncode}): {stderr}")
    return json.loads(stdout)


def run_jslite(cases: list[dict]) -> list[str]:
    runner = REPO_ROOT / "test" / "runners" / "jslite_runner.mjs"
    proc = subprocess.run(
        ["node", str(runner), str(FIXTURES)],
        capture_output=True,
        cwd=REPO_ROOT,
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"js-lite runner failed (exit {proc.returncode}): {stderr}")
    return json.loads(stdout)


RUNNERS = {"python": run_python, "node": run_node, "dart": run_dart, "js-lite": run_jslite}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", action="append", choices=sorted(RUNNERS), required=True)
    args = parser.parse_args()

    fixture = json.loads(FIXTURES.read_text(encoding="utf-8"))
    cases = fixture["cases"]
    failures = 0

    for lang in args.lang:
        outputs = RUNNERS[lang](cases)
        if len(outputs) != len(cases):
            print(f"[{lang}] FAIL: expected {len(cases)} outputs, got {len(outputs)}")
            failures += len(cases)
            continue
        lang_failures = 0
        for c, got in zip(cases, outputs):
            if got == c["expected"]:
                print(f"[{lang}] PASS {c['name']}")
            else:
                lang_failures += 1
                print(f"[{lang}] FAIL {c['name']}")
                print(f"  input:    {c['input']!r}")
                print(f"  expected: {c['expected']!r}")
                print(f"  got:      {got!r}")
        failures += lang_failures

    print(f"\nconformance: {len(cases) * len(args.lang) - failures} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
