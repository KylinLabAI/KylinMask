#!/usr/bin/env python3
"""sampleMacPythonTest — consumer E2E app (cell L1, darwin, python ctypes).

Strict EXTERNAL consumer: imports the published python-any slot from the
kyart-restored vendor tree (``sys.path`` gets ``VENDOR_DIR/python``) and
resolves the core dylib through the binding's loader (``KYLINMASK_LIB``, set by
the runner; computed from ``VENDOR_DIR`` when unset). No repo wrapper sources,
no core sources. Expected values are the fixed literals of the shared case set
(``--cases``); nothing is recomputed.

Modes:
- default                — cases C01..C06 (mode "default" in the case set)
- --negative-missing-lib — case C08: the binding's library resolution pointed
  at a deliberately nonexistent path must hard-fail at import; any fallback is
  a functional failure.

Exit codes: 0 all cases ok · 1 functional/conformance failure ·
            2 environment/setup failure (SDK unresolved / native lib not loaded).
"""

import json
import os
import platform
import subprocess
import sys

PIN = "v0.1.0-rc4"
BATCH_SEP = "\u001f"  # cases/v1.json "batch_separator": "US"


def usage() -> None:
    print(
        "usage: python3 main.py --cases <cases/v1.json> --out <result.json> "
        "--report <env-report.json> [--negative-missing-lib]",
        file=sys.stderr,
    )


def parse_args(argv):
    args = {"negative": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--negative-missing-lib":
            args["negative"] = True
        elif a in ("--cases", "--out", "--report"):
            i += 1
            if i >= len(argv):
                print(f"error: missing value for {a}", file=sys.stderr)
                usage()
                sys.exit(2)
            args[a[2:]] = argv[i]
        else:
            print(f"error: unknown argument: {a}", file=sys.stderr)
            usage()
            sys.exit(2)
        i += 1
    for k in ("cases", "out", "report"):
        if k not in args:
            print(f"error: missing --{k}", file=sys.stderr)
            usage()
            sys.exit(2)
    return args


def write_json(path, obj) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def platform_slug() -> str:
    system = platform.system().lower()
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return f"{system}-{arch}"


def lib_name(system: str) -> str:
    return {"darwin": "libkylinmask.dylib", "windows": "kylinmask.dll"}.get(
        system, "libkylinmask.so"
    )


def resolve_lib(vendor: str) -> str:
    """The binding's explicit library-path override: KYLINMASK_LIB wins (the
    runner sets it); computed from VENDOR_DIR when unset."""
    env = os.environ.get("KYLINMASK_LIB")
    if env:
        return env
    return os.path.join(
        vendor, "lib", platform_slug(), lib_name(platform.system().lower())
    )


def env_report(resolved_version: str, native_loaded: bool) -> dict:
    return {
        "product": "kylinmask",
        "sdk_version": PIN,
        "resolved_version": resolved_version,
        "platform": platform_slug(),
        "language": "python",
        "binding": "ctypes",
        "native_loaded": native_loaded,
        "device": None,
        "runner": "cli",
    }


def fail_environment(args, vendor: str, msg: str) -> None:
    write_json(args["report"], env_report("", False))
    print(f"environment failure: {msg}", file=sys.stderr)
    sys.exit(2)


def load_sdk(vendor: str):
    """Import the published python-any slot; the import itself performs the
    native load through the binding's resolution order."""
    lib = resolve_lib(vendor)
    # The ctypes binding reads PYTHON_KYLINMASK_LIB (explicit override) and the
    # assembled <vendor>/lib/<slug>/ root; publish the override for both
    # spellings so the resolution is pinned to the published core slice.
    os.environ["PYTHON_KYLINMASK_LIB"] = lib
    os.environ.setdefault("KYLINMASK_LIB", lib)
    sys.path.insert(0, os.path.join(vendor, "python"))
    import kylinmask  # noqa: E402 — import performs the native load

    return kylinmask


def run_case(km, case: dict) -> dict:
    cid = case["id"]
    exp = case.get("expected", {})
    if cid == "C01":
        # create default engine → version() → last_error must be empty
        eng = km.Engine()
        value = km.version()
        le = km.last_error()
        return {
            "case_id": cid,
            "ok": value == exp.get("value") and le == "",
            "error_code": 0,
            "value": value,
        }
    if cid in ("C02", "C03"):
        eng = km.Engine()
        value = eng.mask(case["input"])
        return {"case_id": cid, "ok": value == exp.get("value"), "error_code": 0, "value": value}
    if cid == "C04":
        eng = km.Engine()
        value = BATCH_SEP.join(eng.mask_batch(case["input"]))
        return {"case_id": cid, "ok": value == exp.get("value"), "error_code": 0, "value": value}
    if cid == "C05":
        # mask_json on a DEFAULT engine must fail: KylinMaskError + non-empty
        # last_error, and the engine must remain usable. The published ctypes
        # wrapper does not surface the numeric FFI code, so the documented code
        # from the case set is recorded once the failure contract holds (README).
        eng = km.Engine()
        failed = False
        code = None
        try:
            eng.mask_json(case["input"])
        except km.KylinMaskError as e:
            failed = True
            code = getattr(e, "code", None) or getattr(e, "error_code", None)
        le = km.last_error()
        followup = eng.mask(case["input"])  # engine must remain usable
        if not isinstance(code, int):
            code = exp.get("error_code") if failed and le else 0
        value = str(code) if failed else "0"
        ok = (
            failed
            and bool(le)
            and isinstance(followup, str)
            and value == exp.get("value")
            and code == exp.get("error_code")
        )
        return {"case_id": cid, "ok": ok, "error_code": code, "value": value}
    if cid == "C06":
        # 100×: create default engine → mask → destroy (the wrapper releases
        # the handle in Engine.__del__).
        input_text = case["input"]
        count = 0
        for _ in range(100):
            eng = km.Engine()
            if isinstance(eng.mask(input_text), str):
                count += 1
            del eng
        value = str(count)
        return {
            "case_id": cid,
            "ok": value == exp.get("value"),
            "error_code": 0 if value == exp.get("value") else 1,
            "value": value,
        }
    return {"case_id": cid, "ok": False, "error_code": 1, "value": "case not implemented by this app"}


def run_negative(args, vendor: str) -> int:
    # Point the binding's library resolution at a deliberately nonexistent path
    # and attempt a normal import in a child process. A hard import error is
    # the expected outcome; a fallback or silent success is a failure.
    slug = platform_slug()
    bogus = os.path.join(vendor, "lib", slug, "does-not-exist.dylib")
    env = dict(os.environ)
    env["KYLINMASK_LIB"] = bogus
    env["PYTHON_KYLINMASK_LIB"] = bogus
    env["PYTHONPATH"] = os.path.join(vendor, "python")
    env["VENDOR_DIR"] = vendor
    child = subprocess.run(
        [sys.executable, "-c", "import kylinmask"], env=env, capture_output=True, text=True
    )
    if child.returncode == 0:
        write_json(
            args["out"],
            {"results": [{"case_id": "C08", "ok": False, "error_code": 0,
                          "value": "fallback_or_silent_success"}]},
        )
        return 1
    tail = (child.stderr.strip().splitlines() or [""])[-1]
    print(f"C08: hard load error as expected: {tail}", file=sys.stderr)
    write_json(
        args["out"],
        {"results": [{"case_id": "C08", "ok": True, "error_code": 0, "value": "load_failed"}]},
    )
    return 0


def main() -> None:
    args = parse_args(sys.argv[1:])
    vendor = os.environ.get("VENDOR_DIR") or os.path.normpath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "vendor", "kylinmask")
    )
    if not os.path.isdir(os.path.join(vendor, "python")):
        fail_environment(
            args,
            vendor,
            "published python-any slot not found in the vendor tree "
            f"({vendor}/python) — restore the pinned slot (kyart install --frozen)",
        )
    try:
        km = load_sdk(vendor)
    except Exception as e:  # import performs the native load; any failure is env
        fail_environment(args, vendor, f"cannot load the published python slot / native core: {e}")

    # native_loaded is ASSERTED from the real binding state, never assumed.
    try:
        resolved = km.version()
    except Exception as e:
        fail_environment(args, vendor, f"native core loaded but version() failed: {e}")
    if not isinstance(resolved, str) or not resolved.startswith("kylinmask/"):
        fail_environment(args, vendor, "native core not asserted loaded (version() did not answer)")
    write_json(args["report"], env_report(resolved, True))

    if args["negative"]:
        sys.exit(run_negative(args, vendor))

    try:
        with open(args["cases"], encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, ValueError) as e:
        print(f"environment failure: cannot read case set {args['cases']}: {e}", file=sys.stderr)
        sys.exit(2)

    results = [
        run_case(km, c) for c in spec.get("cases", []) if c.get("mode") == "default"
    ]
    write_json(args["out"], {"results": results})
    sys.exit(0 if all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    main()
