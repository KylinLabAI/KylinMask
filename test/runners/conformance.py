#!/usr/bin/env python3
"""conformance.py — cross-language byte-identical conformance orchestrator.

Loads test/fixtures/cases.json and asserts that a language wrapper produces
the fixture's `expected` result for every case (exact equality per case kind —
the cross-language contract).

Case kinds (missing `kind` = "mask"):
    mask    exact string           — engine.mask(input)
    batch   exact list of strings  — engine.mask_batch(inputs)
    stream  exact string           — concat(push(chunk) ... push(last), finish())
    stats   exact {total, rules}   — mask each input in order, then stats()
    json    exact string           — engine.mask_json(input) (structured config)
    error   exact "code=<N>"       — the op must fail; runners with raw C-ABI
                                   access compare the `err` out-param. Wrappers
                                   whose binding does not expose the out-param
                                   return null → an explicit, counted SKIP
                                   (never a silent pass).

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

Exit code 0 = no failures (skips are allowed and reported).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "test" / "fixtures" / "cases.json"

# Kinds a runner's wrapper cannot perform, with the justification recorded
# next to each. A runner returns null for those cases; the orchestrator turns
# the null into an explicit SKIP line so nothing passes silently.
SKIP_REASONS = {
    "node": {
        "error": "the NAPI addon does not expose the C-ABI `err` out-param",
    },
    "dart": {
        "stream": "streaming is not part of the Dart MaskEngine surface",
        "stats": "stats are not part of the Dart MaskEngine surface",
    },
    "js-lite": {
        "stream": "streaming is not in the wasm-bindgen export set",
        "stats": "stats are not in the wasm-bindgen export set",
        "error": "the wasm surface has no `err` out-param",
    },
}


def _config_json(c: dict) -> str | None:
    if "config" in c and c["config"] is not None:
        return json.dumps(c["config"])
    return None


def _native_lib() -> str | None:
    """Path to the built libkylinmask for child runners that dlopen it (dart).

    Precedence: an explicit KYLINMASK_LIB / PYTHON_KYLINMASK_LIB env var, else
    the single staged build under the artifact root (build/<platform>/release/
    stage/lib — OutputFolder §9). None → the runner is invoked as-is and fails
    with its own loader error.
    """
    for var in ("KYLINMASK_LIB", "PYTHON_KYLINMASK_LIB"):
        if os.environ.get(var):
            return os.environ[var]
    libs = sorted(p for p in REPO_ROOT.glob("build/*/release/stage/lib/libkylinmask.*")
                  if p.suffix in (".dylib", ".so"))
    return str(libs[0]) if libs else None


def run_python(cases: list[dict]) -> list:
    # The wrapper resolves its lib (PYTHON_KYLINMASK_LIB) at import; seed it
    # from the staged build when unset so the README one-liner works on a
    # fresh checkout — the same discovery the dart runner already gets.
    if not os.environ.get("PYTHON_KYLINMASK_LIB"):
        lib = _native_lib()
        if lib:
            os.environ["PYTHON_KYLINMASK_LIB"] = lib
    sys.path.insert(0, str(REPO_ROOT / "wrappers" / "python"))
    import kylinmask as _km  # noqa: E402
    from kylinmask import Engine  # noqa: E402

    # Raw C-ABI view for the `error` kind (numeric `err` out-param). A second
    # CDLL handle so the argtypes below never clash with the wrapper's own.
    raw = ctypes.CDLL(_km._LIB._name)
    raw.kylinmask_create.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_int)]
    raw.kylinmask_create.restype = ctypes.c_void_p
    raw.kylinmask_destroy.argtypes = [ctypes.c_void_p]
    raw.kylinmask_mask_json.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_int)]
    raw.kylinmask_mask_json.restype = ctypes.c_void_p
    raw.kylinmask_free_string.argtypes = [ctypes.c_void_p]

    def raw_create(payload: bytes | None, err: ctypes.c_int) -> int:
        return raw.kylinmask_create(payload, len(payload) if payload else 0, ctypes.byref(err))

    def error_code(c: dict) -> str:
        err = ctypes.c_int(-1)
        if c["op"] == "create":
            payload = c["config_raw"].encode() if "config_raw" in c else (
                json.dumps(c["config"]).encode() if c.get("config") is not None else None)
            handle = raw_create(payload, err)
        else:  # mask_json
            create_err = ctypes.c_int(-1)
            create_payload = (json.dumps(c["config"]).encode()
                              if c.get("config") is not None else None)
            handle = raw_create(create_payload, create_err)
            if not handle:
                raise RuntimeError(
                    f"case {c['name']}: engine create failed unexpectedly "
                    f"(code {create_err.value})")
            payload = c["input"].encode()
            out = raw.kylinmask_mask_json(handle, payload, len(payload), ctypes.byref(err))
            if out:
                raw.kylinmask_free_string(out)
        if handle:
            raw.kylinmask_destroy(handle)
        if err.value < 0:
            raise RuntimeError("the C-ABI did not set the err out-param")
        return f"code={err.value}"

    out = []
    for c in cases:
        kind = c.get("kind", "mask")
        if kind == "error":
            out.append(error_code(c))
            continue
        eng = Engine(_config_json(c))
        if kind == "mask":
            out.append(eng.mask(c["input"]))
        elif kind == "batch":
            out.append(eng.mask_batch(list(c["inputs"])))
        elif kind == "stream":
            s = eng.stream()
            acc = "".join(s.push(chunk) for chunk in c["chunks"])
            out.append(acc + s.finish())
        elif kind == "stats":
            for text in c["inputs"]:
                eng.mask(text)
            st = eng.stats()
            out.append({"total": st["total"], "rules": st["rules"]})
        elif kind == "json":
            out.append(eng.mask_json(c["input"]))
        else:
            raise ValueError(f"unknown case kind: {kind}")
    return out


def run_node(cases: list[dict]) -> list:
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


def run_dart(cases: list[dict]) -> list:
    dart = shutil.which("dart") or "dart"
    # On Windows `dart` is a .bat shim that CreateProcess cannot exec directly.
    if os.name == "nt" and dart.lower().endswith((".bat", ".cmd")):
        cmd = ["cmd", "/c", dart]
    else:
        cmd = [dart]
    env = dict(os.environ)
    lib = _native_lib()
    if lib:
        # The dart wrapper dlopen()s KYLINMASK_LIB (ffi_engine.dart); forward
        # the resolved path so the orchestrator works without a pre-set env.
        env["KYLINMASK_LIB"] = lib
    proc = subprocess.run(
        cmd + [
            "run",
            "tool/conformance_runner.dart",
            str(FIXTURES),
        ],
        capture_output=True,
        cwd=REPO_ROOT / "wrappers" / "dart",
        env=env,
    )
    # Decode manually: the default text mode uses the Windows locale codec
    # (e.g. GBK) which cannot round-trip the UTF-8 fixture output.
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"dart runner failed (exit {proc.returncode}): {stderr}")
    return json.loads(stdout)


def run_jslite(cases: list[dict]) -> list:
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


def compare(c: dict, got, skippable: set[str]) -> str:
    """Returns "PASS", "SKIP" or "FAIL" for one case result.

    A runner's null is a SKIP only for kinds declared in SKIP_REASONS for the
    language; any other null is a FAIL — a wrapper that regresses and returns
    null for a kind its surface supports must fail the gate, never pass
    silently.
    """
    if got is None:
        return "SKIP" if c.get("kind", "mask") in skippable else "FAIL"
    kind = c.get("kind", "mask")
    expected = c["expected"]
    if kind in ("mask", "stream", "json"):
        return "PASS" if got == expected else "FAIL"
    if kind == "batch":
        # JSON round-trip normalizes container types across runners.
        return "PASS" if json.loads(json.dumps(got)) == expected else "FAIL"
    if kind == "stats":
        return "PASS" if json.loads(json.dumps(got)) == expected else "FAIL"
    if kind == "error":
        return "PASS" if got == expected else "FAIL"
    raise ValueError(f"unknown case kind: {kind}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", action="append", choices=sorted(RUNNERS), required=True)
    args = parser.parse_args()

    fixture = json.loads(FIXTURES.read_text(encoding="utf-8"))
    cases = fixture["cases"]
    failures = 0
    skipped = 0

    for lang in args.lang:
        outputs = RUNNERS[lang](cases)
        if len(outputs) != len(cases):
            print(f"[{lang}] FAIL: expected {len(cases)} outputs, got {len(outputs)}")
            failures += len(cases)
            continue
        lang_failures = 0
        skippable = SKIP_REASONS.get(lang, {})
        for c, got in zip(cases, outputs):
            verdict = compare(c, got, set(skippable))
            name = c["name"]
            if verdict == "PASS":
                print(f"[{lang}] PASS {name}")
            elif verdict == "SKIP":
                skipped += 1
                reason = skippable.get(c.get("kind", "mask"), "capability")
                print(f"[{lang}] SKIP {name} (capability: {reason})")
            else:
                lang_failures += 1
                print(f"[{lang}] FAIL {name}")
                print(f"  case:     {json.dumps(c, ensure_ascii=False)}")
                print(f"  expected: {c['expected']!r}")
                print(f"  got:      {got!r}")
        failures += lang_failures

    total = len(cases) * len(args.lang)
    print(f"\nconformance: {total - failures - skipped} passed, {skipped} skipped, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
