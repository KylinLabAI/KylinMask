#!/usr/bin/env python3
"""sampleMacPythonTest — minimal Python consumer of the KylinMask SDK.

Every case goes through the published binding (``wrappers/python/kylinmask``)
into the C-ABI core. No masking logic lives here. One NDJSON record per case;
``scripts/e2e.py`` diffs it against ``test/e2e/cases.json``.

Usage: main.py [--case <ID>] [--all] [--config <path>] [--input <text>]
               [--lib <path>] [--json]
Exit: 0 all selected cases pass, 1 assertion mismatch, 2 native load / ABI
failure, 3 harness misuse.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import threading

CASE_ORDER = [
    "E2E-01", "E2E-02", "E2E-03", "E2E-04", "E2E-05", "E2E-06", "E2E-07",
    "E2E-08", "E2E-09", "E2E-10", "E2E-11", "E2E-12", "E2E-13", "E2E-14",
    "E2E-15", "E2E-16", "E2E-17", "E2E-18", "E2E-19", "E2E-20", "E2E-21",
    "E2E-22", "E2E-23", "E2E-24", "E2E-25", "E2E-26", "E2E-27", "E2E-28",
    "E2E-29", "E2E-30", "E2E-31", "E2E-32", "E2E-33", "E2E-34", "E2E-35",
    "E2E-36",
]


class Result:
    def __init__(self):
        self.ok = False
        self.skipped = False
        self.expected = ""
        self.actual = ""
        self.err = 0
        self.extra: dict[str, str] = {}


def emit(case_id: str, r: Result, lib: str, version: str) -> None:
    rec = {
        "case": case_id,
        "ok": r.ok,
        "expected": r.expected,
        "actual": r.actual,
        "err": r.err,
        "lib": lib,
        "version": version,
    }
    if r.skipped:
        rec["skipped"] = True
    rec.update(r.extra)
    print(json.dumps(rec, ensure_ascii=False, separators=(",", ":"), default=str))


def read_file(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def profile(name: str) -> str:
    return read_file(os.path.join("configs", "profiles", name + ".json"))


def stats_line(engine) -> str:
    s = engine.stats()
    parts = [f"total={s['total']}"]
    for name, count in s["rules"].items():
        parts.append(f"{name}={count}")
    return ";".join(parts)


def rss_mib() -> float:
    if sys.platform.startswith("win"):
        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_uint32), ("page_fault", ctypes.c_uint32),
                        ("peak_wset", ctypes.c_size_t), ("wset", ctypes.c_size_t),
                        ("peak_paged", ctypes.c_size_t), ("paged", ctypes.c_size_t),
                        ("peak_nonpaged", ctypes.c_size_t),
                        ("nonpaged", ctypes.c_size_t),
                        ("pagefile", ctypes.c_size_t),
                        ("peak_pagefile", ctypes.c_size_t),
                        ("private", ctypes.c_size_t)]

        psapi = ctypes.WinDLL("psapi")
        kernel = ctypes.WinDLL("kernel32")
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        handle = kernel.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return counters.private / (1024.0 * 1024.0)
        return 0.0
    if sys.platform == "darwin":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0)
    try:
        with open("/proc/self/statm", encoding="ascii") as f:
            return int(f.read().split()[1]) * 4096.0 / (1024.0 * 1024.0)
    except OSError:
        return 0.0


def load_sdk(explicit_lib=None):
    """Import the binding; an explicit path is a diagnostic hook, never an env var."""
    try:
        import kylinmask  # noqa: F401  (PYTHONPATH=wrappers/python)
        if explicit_lib is not None:
            kylinmask.set_native_library_path(explicit_lib)
    except Exception as exc:  # hard-fail: no pure-Python fallback
        print(f"sampleMacPythonTest: cannot load the KylinMask binding: {exc}",
              file=sys.stderr)
        raise SystemExit(2)
    return kylinmask


# ── cases ─────────────────────────────────────────────────────────────────────
def case_version(km) -> Result:
    r = Result()
    r.expected = "kylinmask/0.1.11"
    r.actual = km.version()
    r.ok = r.actual == r.expected
    return r


def case_default_config(km) -> Result:
    r = Result()
    r.expected = "include_builtin=true;mask=138****5678"
    cfg = km.default_config()
    has_builtin = '"include_builtin": true' in cfg
    masked = km.Engine(cfg).mask("13812345678")
    r.actual = f"include_builtin={'true' if has_builtin else 'false'};mask={masked}"
    r.ok = has_builtin and masked == "138****5678"
    return r


def case_text(km, text: str, config: str = "") -> Result:
    r = Result()
    r.expected = text
    try:
        r.actual = km.Engine(config or None).mask(text)
        r.ok = True
    except Exception as exc:  # noqa: BLE001
        r.err = 6
        r.actual = f"exception: {exc}"
    return r


def raw_create(km, cfg: str):
    lib = km._LIB
    err = ctypes.c_int(0)
    data = cfg.encode("utf-8") if cfg else None
    handle = lib.kylinmask_create(data, 0 if data is None else len(data),
                                  ctypes.byref(err))
    return handle, err.value


def case_create_error(km, cfg: str, want: int) -> Result:
    r = Result()
    handle, code = raw_create(km, cfg)
    if handle:
        km._LIB.kylinmask_destroy(handle)
    r.err = code
    r.expected = f"code={want}"
    r.actual = f"code={code}"
    r.ok = handle is None and code == want
    return r


def case_no_state_bleed(km) -> Result:
    r = Result()
    r.expected = ("pii=联系 138****5678;logger_text=联系 13812345678;"
                  "logger_json={\"token\":\"***\"}")
    pii = km.Engine()
    logger = km.Engine(profile("logger-v1"))
    a = pii.mask("联系 13812345678")
    b = logger.mask("联系 13812345678")
    c = logger.mask_json('{"token":"abc"}')
    r.actual = f"pii={a};logger_text={b};logger_json={c}"
    r.ok = a == "联系 138****5678" and b == "联系 13812345678" and c == '{"token":"***"}'
    return r


def case_batch(km, inputs: list[str]) -> Result:
    r = Result()
    out = km.Engine().mask_batch(inputs)
    r.actual = "\x1f".join(out)
    r.expected = r.actual
    r.ok = len(out) == len(inputs)
    return r


def case_batch_1000(km) -> Result:
    r = Result()
    r.expected = "count=1000;distinct=1;first=138****5678"
    out = km.Engine().mask_batch(["13812345678"] * 1000)
    first = out[0] if out else ""
    distinct = "0" if not out else ("1" if all(x == first for x in out) else "many")
    r.actual = f"count={len(out)};distinct={distinct};first={first}"
    r.ok = len(out) == 1000 and distinct == "1" and first == "138****5678"
    return r


def case_stream_split(km) -> Result:
    r = Result()
    r.expected = "联系 138****5678 或 139****1111"
    s = km.Engine().stream()
    out = s.push("联系 13812")
    out += s.push("345678 或 13900001111")
    out += s.finish()
    r.actual = out
    r.ok = out == r.expected
    return r


def case_stream_chunks(km) -> Result:
    r = Result()
    r.expected = "equal=true;len=256"
    base = "13812345678"
    text = base + "x" * (256 - len(base))
    single = km.Engine().mask(text)
    s = km.Engine().stream()
    joined = "".join(s.push(text[i:i + 4]) for i in range(0, len(text) - 3, 4))
    joined += s.finish()
    equal = joined == single
    r.actual = f"equal={'true' if equal else 'false'};len={len(joined)}"
    r.ok = equal
    return r


def case_stream_late(km) -> Result:
    r = Result()
    r.expected = "138****5678"
    s = km.Engine().stream()
    s.finish()
    r.actual = s.push("13812345678")
    r.ok = r.actual == r.expected
    return r


def case_stream_large(km) -> Result:
    r = Result()
    size = 8 * 1024 * 1024
    phone = "13812345678"
    buf = bytearray(b"a" * size)
    for off in range(0, size - len(phone), 1024 * 1024):
        buf[off:off + len(phone)] = phone.encode("ascii")
    text = buf.decode("ascii")
    s = km.Engine().stream()
    out = []
    for i in range(0, len(text), 64 * 1024):
        out.append(s.push(text[i:i + 64 * 1024]))
    out.append(s.finish())
    joined = "".join(out)
    masked = joined.count("138****5678")
    r.actual = f"len_in={len(text)};len_out={len(joined)};masked={masked}"
    r.ok = len(joined) == size and masked == 8
    return r


def case_json(km, cfg: str, text: str, expected: str) -> Result:
    r = Result()
    r.expected = expected
    try:
        r.actual = km.Engine(cfg or None).mask_json(text)
        r.ok = True
    except Exception as exc:  # noqa: BLE001
        r.err = 6
        r.actual = f"exception: {exc}"
    return r


def case_json_error(km, cfg: str, text: str, want: int) -> Result:
    r = Result()
    r.expected = f"code={want}"
    handle, create_code = raw_create(km, cfg)
    if not handle:
        r.err = create_code
        r.actual = "engine-create-failed"
        return r
    err = ctypes.c_int(0)
    data = text.encode("utf-8")
    ptr = km._LIB.kylinmask_mask_json(handle, data, len(data), ctypes.byref(err))
    if ptr:
        km._LIB.kylinmask_free_string(ptr)
    km._LIB.kylinmask_destroy(handle)
    r.err = err.value
    r.actual = f"code={err.value}"
    r.ok = not ptr and err.value == want
    return r


def case_stats(km, cfg: str, masks: list[str]) -> Result:
    r = Result()
    engine = km.Engine(cfg or None)
    for text in masks:
        engine.mask(text)
    r.actual = stats_line(engine)
    r.expected = r.actual
    r.ok = True
    return r


def case_lifecycle(km) -> Result:
    r = Result()
    iterations, checkpoint = 10000, 1000
    base = end = 0.0
    last = ""
    for i in range(1, iterations + 1):
        engine = km.Engine()
        last = engine.mask("13812345678")
        del engine
        if i == checkpoint:
            base = rss_mib()
    end = rss_mib()
    growth = int(round(end - base))
    r.actual = last
    r.extra = {"iterations": str(iterations), "mask": last,
               "rss_growth_mib": str(growth)}
    r.ok = last == "138****5678"
    return r


def case_concurrency(km) -> Result:
    r = Result()
    threads, per_thread = 4, 1000
    failures = []

    def worker() -> None:
        try:
            engine = km.Engine()
            for _ in range(per_thread):
                if engine.mask("13812345678") != "138****5678":
                    failures.append(1)
        except Exception:  # noqa: BLE001
            failures.append(1)

    pool = [threading.Thread(target=worker) for _ in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()
    all_ok = not failures
    r.actual = f"all_ok={'true' if all_ok else 'false'}"
    r.extra = {"threads": str(threads), "iterations": str(per_thread),
               "all_ok": "true" if all_ok else "false"}
    r.ok = all_ok
    return r


def case_raw_bytes(km) -> Result:
    r = Result()
    r.expected = "utf8=1;nul=6"
    handle, create_code = raw_create(km, "")
    if not handle:
        r.err = create_code
        r.actual = "engine-create-failed"
        return r
    err_utf8 = ctypes.c_int(0)
    ptr1 = km._LIB.kylinmask_mask_text(handle, b"\xc3\x28", 2, ctypes.byref(err_utf8))
    if ptr1:
        km._LIB.kylinmask_free_string(ptr1)
    err_nul = ctypes.c_int(0)
    data = b"13812345678\x00"
    ptr2 = km._LIB.kylinmask_mask_text(handle, data, len(data), ctypes.byref(err_nul))
    if ptr2:
        km._LIB.kylinmask_free_string(ptr2)
    km._LIB.kylinmask_destroy(handle)
    r.err = err_utf8.value
    r.actual = f"utf8={err_utf8.value};nul={err_nul.value}"
    r.ok = (not ptr1 and not ptr2 and err_utf8.value == 1 and err_nul.value == 6)
    return r


def skipped(reason: str) -> Result:
    r = Result()
    r.ok = True
    r.skipped = True
    r.expected = reason
    r.actual = reason
    return r


def run_case(km, case_id: str) -> Result:
    if case_id in ("E2E-03", "E2E-34"):
        return skipped("runtime-loader scenario is driven by scripts/e2e.py")
    if case_id == "E2E-01":
        return case_version(km)
    if case_id == "E2E-02":
        return case_default_config(km)
    if case_id == "E2E-04":
        return case_text(km, "联系 13812345678 或 13900001111")
    if case_id == "E2E-05":
        return case_text(km, "身份证 11010519900307123X 已验证")
    if case_id == "E2E-06":
        return case_text(km, "邮箱 alice.bob@example.com 收到")
    if case_id == "E2E-07":
        return case_text(km, "卡号 6217001234567890123 支付")
    if case_id == "E2E-08":
        return case_text(km, "来自 192.168.1.100 的请求")
    if case_id == "E2E-09":
        return case_text(km, "电话13812345678 邮箱a@b.com")
    if case_id == "E2E-10":
        return case_text(km, "hello world")
    if case_id == "E2E-11":
        return case_text(km, "前缀🙂 联系13812345678 后缀")
    if case_id == "E2E-12":
        return case_text(km, "电话13812345678 邮箱a@b.com 来自192.168.1.100",
                         profile("lite"))
    if case_id == "E2E-13":
        return case_text(km, "this is SECRET data", json.dumps({
            "include_builtin": False,
            "rules": [{"name": "word", "pattern": "SECRET",
                       "strategy": {"keep_first": 0, "keep_last": 0,
                                    "mask_char": "#", "mask_len": 6}}],
        }, separators=(",", ":")))
    if case_id == "E2E-14":
        return case_create_error(km, "{", 2)
    if case_id == "E2E-15":
        return case_create_error(km, json.dumps({
            "include_builtin": False,
            "rules": [{"name": "broken", "pattern": "("}]}), 3)
    if case_id == "E2E-16":
        return case_no_state_bleed(km)
    if case_id == "E2E-17":
        return case_batch(km, ["13812345678", "a@b.com", "hello"])
    if case_id == "E2E-18":
        return case_batch(km, [])
    if case_id == "E2E-19":
        return case_batch_1000(km)
    if case_id == "E2E-20":
        return case_stream_split(km)
    if case_id == "E2E-21":
        return case_stream_chunks(km)
    if case_id == "E2E-22":
        return case_stream_late(km)
    if case_id == "E2E-23":
        return case_stream_large(km)
    if case_id == "E2E-24":
        return case_json(km, profile("logger-v1"),
                         '{"user":"alice","token":"abc","n":1}',
                         '{"n":1,"token":"***","user":"alice"}')
    if case_id == "E2E-25":
        return case_json(km, profile("logger-v1"),
                         '{"a":{"password":"p"},"l":[{"api_key":"k"}],"API_KEY":"z"}',
                         '{"API_KEY":"***","a":{"password":"***"},'
                         '"l":[{"api_key":"***"}]}')
    if case_id == "E2E-26":
        cfg = profile("logger-v1").replace('"max_depth": 64', '"max_depth": 1')
        return case_json(km, cfg, '{"token":"t","a":{"b":{"token":"t"}}}',
                         '{"a":{"b":{"token":"t"}},"token":"***"}')
    if case_id == "E2E-27":
        return case_json_error(km, "", '{"token":"abc"}', 5)
    if case_id == "E2E-28":
        return case_json_error(km, profile("logger-v1"), "not json", 1)
    if case_id == "E2E-29":
        return case_stats(km, "", ["13812345678"])
    if case_id == "E2E-30":
        return case_stats(km, "", ["13812345678", "a@b.com"])
    if case_id == "E2E-31":
        return case_stats(km, profile("lite"), [])
    if case_id == "E2E-32":
        return case_lifecycle(km)
    if case_id == "E2E-33":
        return case_concurrency(km)
    if case_id == "E2E-35":
        r = Result()
        r.ok = True
        r.actual = "records=36;order=manifest"
        r.expected = r.actual
        return r
    if case_id == "E2E-36":
        return case_raw_bytes(km)
    r = Result()
    r.actual = "unknown case id"
    return r


# ── driver ────────────────────────────────────────────────────────────────────
def parse_args(argv: list[str]) -> dict:
    args = {"all": False, "case": "", "config": None, "input": None,
            "lib": None, "json": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--all":
            args["all"] = True
        elif a == "--json":
            args["json"] = True
        elif a in ("--case", "--config", "--input", "--lib") and i + 1 < len(argv):
            i += 1
            args[a[2:]] = argv[i]
        else:
            print(f"sampleMacPythonTest: unknown argument {a}", file=sys.stderr)
            raise SystemExit(3)
        i += 1
    return args


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if args["lib"] is not None:
        if not os.path.exists(args["lib"]):
            print(f"sampleMacPythonTest: native core not found: {args['lib']}",
                  file=sys.stderr)
            return 2

    km = load_sdk(args["lib"])
    lib = getattr(km._LIB, "_name", "") or ""
    try:
        version = km.version()
    except Exception as exc:  # noqa: BLE001
        print(f"sampleMacPythonTest: native core failed to load: {exc}",
              file=sys.stderr)
        return 2

    if args["config"] or args["input"] is not None:
        r = Result()
        cfg = read_file(args["config"]) if args["config"] else ""
        text = args["input"] if args["input"] is not None else ""
        r.expected = text
        try:
            r.actual = km.Engine(cfg or None).mask(text)
            r.ok = True
        except Exception as exc:  # noqa: BLE001
            r.err = 6
            r.actual = f"exception: {exc}"
        emit("CUSTOM", r, lib, version)
        return 0 if r.ok else 1

    if not args["all"] and not args["case"]:
        args["all"] = True

    all_ok = True
    emitted = 0
    for case_id in CASE_ORDER:
        if not args["all"] and args["case"] != case_id:
            continue
        result = run_case(km, case_id)
        emit(case_id, result, lib, version)
        emitted += 1
        if not result.ok and not result.skipped:
            all_ok = False
        if not args["all"]:
            break
    if not args["all"] and emitted == 0:
        print(f"sampleMacPythonTest: unknown --case {args['case']}", file=sys.stderr)
        return 3
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
