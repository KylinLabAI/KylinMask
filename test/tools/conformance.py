#!/usr/bin/env python3
"""conformance.py — cross-language byte-identical conformance orchestrator.

Loads test/fixtures/cases.json and asserts that a language wrapper produces
the fixture's `expected` result for every case (exact equality per case kind —
the cross-language contract). ONE orchestrator drives EVERY public language
entry point (11 total), so the offline conformance gate has a single home.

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

Two runner classes:

Per-case runners (emit one JSON array of per-case outputs; every case is
compared byte-identically here):
    python  imports wrappers/python/kylinmask directly (ctypes over libkylinmask).
    node    runs test/tools/node_runner.mjs via `node` (wrapper must be built:
            cd wrappers/node && npm install && npm run build).
    dart    runs wrappers/dart/tool/conformance_runner.dart via `dart run`
            from wrappers/dart (run `cd wrappers/dart && dart pub get` first).
    js-lite runs test/tools/jslite_runner.mjs via `node` (WASM binding over
            the Rust core; build first: `npm run build:wasm` in wrappers/js-lite).
    go      runs wrappers/go/tool/conformance_runner via
            `go run -tags kylinmask_conformance` (cgo over libkylinmask; env
            wired by scripts/local.py lib_env()).
    rust    runs wrappers/rust/examples/conformance.rs via
            `cargo run --example conformance` (thin FFI façade over the core).

Suite-backed languages (byte-identical conformance is enforced inside the
language's own suite against the SAME fixture set — the surface has no JSON
dependency or the toolchain owns the fixture reading; the orchestrator folds
the suite result into this gate):
    cpp     compiles + runs test/integration/cpp/test.cpp (embedded fixture
            copies) through scripts/local.py's compiler helper.
    java    `gradle test` in wrappers/java (FixtureConformanceTest, embedded
            fixture copies).
    kotlin  `gradle test` in wrappers/kotlin (MaskEngineTest reads
            test/fixtures/cases.json).
    swift   `swift test` in wrappers/swift (the SPM suite reads
            test/fixtures/cases.json).

Device-backed:
    arkts   the OHOS NAPI bridge runs only on an OHOS device/emulator. The
            orchestrator probes the DevEco tools and `hdc list targets`; with
            a target attached it delegates to the instrumented on-device
            fixture suite (sampleOhosArkTsTest) via scripts/e2e.py. Without
            one it reports an explicit, counted SKIP — never a silent pass.

Usage:
    python3 test/tools/conformance.py --lang python [--lang node ...]
    python3 test/tools/conformance.py --lang python --lang node --lang dart \
        --lang js-lite --lang go --lang rust          # per-case runners
    python3 test/tools/conformance.py --lang cpp --lang java --lang kotlin \
        --lang swift --lang arkts                     # suite-backed entries

Exit code 0 = no failures (skips are allowed and reported).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "test" / "fixtures" / "cases.json"

# The single build-entry helper (Engine §7.1): scripts/local.py owns the staged
# lib env (lib_env), the C++ test compiler (_cpp_build / cpp_test_bin) and the
# gradle discovery (_gradle_exe). Reusing it here keeps ONE compiler/env
# implementation instead of drifting copies inside the test tree.
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import local as _build  # noqa: E402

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


class SuiteSkip(Exception):
    """A suite-backed language that cannot run on this host, with the reason."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# Recorded next to every suite-backed result line so the single gate shows
# where the byte-identical comparison actually happened for that language.
SUITE_NOTES = {
    "cpp": "byte-identical conformance enforced inside the compiled cpp suite "
           "(embedded fixture copies — the surface has no JSON dependency)",
    "java": "byte-identical conformance enforced inside FixtureConformanceTest "
            "(embedded fixture copies — JNA adds no JSON dependency)",
    "kotlin": "byte-identical conformance enforced inside "
              "MaskEngineTest.fixtureCasesAreByteIdentical (reads "
              "test/fixtures/cases.json)",
    "swift": "byte-identical conformance enforced inside the SPM suite "
             "(reads test/fixtures/cases.json)",
    "arkts": "byte-identical conformance enforced inside the on-device hypium "
             "fixture suite (rawfile copy staged by the e2e runner)",
}


def _config_json(c: dict) -> str | None:
    if "config" in c and c["config"] is not None:
        return json.dumps(c["config"])
    return None


def _assert_abi_major_tie(fixture: dict) -> None:
    """The shared case set is TIED to the ABI major (TODO-013).

    core/include/kylinmask.h is the single source of truth for the ABI major
    (KYLINMASK_ABI_VERSION); cases.json records the major its goldens were
    reviewed against. A breaking C-ABI change that bumps the macro without a
    new, reviewed case-set version — or a drift between the two — fails the
    conformance gate closed here, before any language is compared.
    """
    header = REPO_ROOT / "core" / "include" / "kylinmask.h"
    match = re.search(r"^#define\s+KYLINMASK_ABI_VERSION\s+(\d+)\s*$",
                      header.read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        sys.exit(f"error: {header} does not define KYLINMASK_ABI_VERSION — "
                 "the ABI major must be recorded in the canonical header")
    recorded = fixture.get("abi_major")
    if not isinstance(recorded, int):
        sys.exit(f"error: {FIXTURES} does not record `abi_major` (int) — the "
                 "shared case set must be tied to the ABI major (TODO-013)")
    if recorded != int(match.group(1)):
        sys.exit(f"error: ABI-major mismatch: {header} declares "
                 f"KYLINMASK_ABI_VERSION={match.group(1)} but the shared case "
                 f"set was reviewed against abi_major={recorded}. Bump the case "
                 "set with reviewed goldens before shipping the breaking change.")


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
    runner = REPO_ROOT / "test" / "tools" / "node_runner.mjs"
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
    runner = REPO_ROOT / "test" / "tools" / "jslite_runner.mjs"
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


def run_go(cases: list[dict]) -> list:
    go = shutil.which("go")
    if not go:
        raise RuntimeError("go toolchain not found on PATH")
    # lib_env carries CGO_CFLAGS/CGO_LDFLAGS pointing at the staged core
    # (cgo honours neither LIBRARY_PATH nor LD_LIBRARY_PATH) and the DYLD/LD
    # path so the freshly linked binary finds libkylinmask at run time.
    proc = subprocess.run(
        [go, "run", "-tags", "kylinmask_conformance", "./tool/conformance_runner",
         str(FIXTURES)],
        capture_output=True,
        cwd=REPO_ROOT / "wrappers" / "go",
        env=_build.lib_env(),
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"go runner failed (exit {proc.returncode}): {stderr}")
    return json.loads(stdout)


def run_rust(cases: list[dict]) -> list:
    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError("cargo toolchain not found on PATH")
    env = _build.lib_env()
    # One artifact root (OutputFolder §9): no cargo output may escape build/,
    # and wrappers/rust ships no target/ ignore rule — always redirect.
    env["CARGO_TARGET_DIR"] = str(
        _build.BUILD_ROOT / _build.HOST_PLATFORM / _build.CONFIG / "test" / "rust-example")
    proc = subprocess.run(
        [cargo, "run", "--release", "--example", "conformance", "--", str(FIXTURES)],
        capture_output=True,
        cwd=REPO_ROOT / "wrappers" / "rust",
        env=env,
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"rust runner failed (exit {proc.returncode}): {stderr}")
    return json.loads(stdout)


RUNNERS = {
    "python": run_python, "node": run_node, "dart": run_dart,
    "js-lite": run_jslite, "go": run_go, "rust": run_rust,
}


# ── suite-backed languages ────────────────────────────────────────────────────

def suite_cpp() -> None:
    src = REPO_ROOT / "test" / "integration" / "cpp" / "test.cpp"
    out_bin = _build.cpp_test_bin("kylinmask_cpp_test")
    _build._cpp_build(
        src, out_bin,
        [REPO_ROOT / "wrappers" / "cpp" / "include", REPO_ROOT / "core" / "include"],
        _build.TARGET_RELEASE)
    _build.run([out_bin], env=_build.lib_env())


def _gradle_test(module: str) -> None:
    exe = _build._gradle_exe(module)
    if exe is None:
        raise SuiteSkip("gradle not on PATH and the module ships no wrapper")
    _build.run(exe + ["test", "-PkylinmaskLibDir=" + str(_build.TARGET_RELEASE),
                      "--no-daemon"],
               cwd=REPO_ROOT / "wrappers" / module, env=_build.lib_env())


def suite_java() -> None:
    _gradle_test("java")


def suite_kotlin() -> None:
    _gradle_test("kotlin")


def suite_swift() -> None:
    if not shutil.which("swift"):
        raise SuiteSkip("swift toolchain not on PATH")
    _build.run(["swift", "test"], cwd=REPO_ROOT / "wrappers" / "swift",
               env=_build.lib_env())


def suite_arkts() -> None:
    """The OHOS entry point: fixture conformance runs ON the device.

    The NAPI bridge is an aarch64-ohos module, so there is no host runner.
    With DevEco tools and an attached target the orchestrator delegates to the
    instrumented on-device fixture suite (sampleOhosArkTsTest) through the
    established e2e mobile path; without one the entry is an explicit SKIP.
    """
    import e2e as _e2e  # scripts/e2e.py owns the OHOS tool + device discovery

    if _e2e.ohos_tool("hdc") is None or _e2e.ohos_tool("hvigorw") is None:
        raise SuiteSkip("DevEco command line tools missing (hdc/hvigorw)")
    if not _e2e._ohos_targets():
        raise SuiteSkip("no OHOS device/emulator attached "
                        "(`hdc list targets` reported 0 targets)")
    bridge = (_build.BUILD_ROOT / "ohos-arm64" / _build.CONFIG / "pkg" / "arkts"
              / "arm64-v8a" / "libkylinmask_napi.so")
    if not bridge.is_file():
        raise SuiteSkip(f"no NAPI bridge at {bridge} — run `scripts/build.py "
                        f"build --platform ohos-arm64 --lang arkts` first")
    _build.run([sys.executable, str(REPO_ROOT / "scripts" / "e2e.py"),
                "--lang", "arkts", "--platform", "ohos-arm64", "--strict"],
               env=_build.lib_env())


SUITE_RUNNERS = {
    "cpp": suite_cpp, "java": suite_java, "kotlin": suite_kotlin,
    "swift": suite_swift, "arkts": suite_arkts,
}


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


def _run_per_case(lang: str, cases: list[dict], skippable: dict) -> tuple[int, int]:
    """Run one per-case runner; returns (failures, skips) for the language."""
    outputs = RUNNERS[lang](cases)
    if len(outputs) != len(cases):
        print(f"[{lang}] FAIL: expected {len(cases)} outputs, got {len(outputs)}")
        return len(cases), 0
    failures = skips = 0
    for c, got in zip(cases, outputs):
        verdict = compare(c, got, set(skippable))
        name = c["name"]
        if verdict == "PASS":
            print(f"[{lang}] PASS {name}")
        elif verdict == "SKIP":
            skips += 1
            reason = skippable.get(c.get("kind", "mask"), "capability")
            print(f"[{lang}] SKIP {name} (capability: {reason})")
        else:
            failures += 1
            print(f"[{lang}] FAIL {name}")
            print(f"  case:     {json.dumps(c, ensure_ascii=False)}")
            print(f"  expected: {c['expected']!r}")
            print(f"  got:      {got!r}")
    return failures, skips


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", action="append",
                        choices=sorted(RUNNERS | SUITE_RUNNERS), required=True)
    args = parser.parse_args()

    fixture = json.loads(FIXTURES.read_text(encoding="utf-8"))
    _assert_abi_major_tie(fixture)
    cases = fixture["cases"]
    failures = 0
    skipped = 0

    for lang in args.lang:
        if lang in RUNNERS:
            f, s = _run_per_case(lang, cases, SKIP_REASONS.get(lang, {}))
            failures += f
            skipped += s
        else:
            note = SUITE_NOTES.get(lang, "suite-backed")
            try:
                SUITE_RUNNERS[lang]()
                print(f"[{lang}] SUITE-PASS (suite-backed: {note})")
            except SuiteSkip as skip:
                skipped += len(cases)
                print(f"[{lang}] SKIP (all {len(cases)} fixture cases; {skip.reason})")
            except SystemExit as exc:
                # _build.run exits the process on a failed suite command; keep
                # the gate's own reporting + summary line instead.
                failures += len(cases)
                print(f"[{lang}] SUITE-FAIL (exit {exc.code})")
            except Exception as exc:
                failures += len(cases)
                print(f"[{lang}] SUITE-FAIL: {exc}")

    total = len(cases) * len(args.lang)
    print(f"\nconformance: {total - failures - skipped} passed, "
          f"{skipped} skipped, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
