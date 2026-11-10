#!/usr/bin/env python3
"""Byte-identical conformance comparison for the consumer E2E matrix.

Internal helper of the E2E suite (invoked by `scripts/build.py test --e2e`, and
usable standalone during verification). Compares every app result file against
the golden payload in `golden/v1.json` — the comparison is over the canonical
serialization (UTF-8, sorted keys, compact separators), so formatting noise
cannot mask a value difference and a value difference cannot hide behind
formatting.

Result files follow `<app>.json` (default mode, cases C01–C06) and
`<app>.negative.json` (the C08 no-fallback run). Both must match their golden
section byte-identically.

Exit codes: 0 = all compared payloads byte-identical; 1 = a mismatch or a
missing/unreadable result file.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SUITE_ROOT = Path(__file__).resolve().parent.parent
GOLDEN = SUITE_ROOT / "golden" / "v1.json"
# The canonical header is the single ABI-major source of truth (TODO-013); the
# e2e golden must be reviewed against the same major.
HEADER = SUITE_ROOT.parent.parent / "core" / "include" / "kylinmask.h"


def abi_major_of_header() -> int:
    text = HEADER.read_text(encoding="utf-8")
    m = re.search(r"^#define\s+KYLINMASK_ABI_VERSION\s+(\d+)\s*$", text,
                  re.MULTILINE)
    if m is None:
        sys.exit(f"FAIL: {HEADER} does not define KYLINMASK_ABI_VERSION")
    return int(m.group(1))


def canonical(payload) -> str:
    """The one canonical serialization every comparison goes through."""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"FAIL {path.name}: unreadable result file ({e})")
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", action="append", required=True,
                    help="a results directory or a <app>[-negative].json file")
    ap.add_argument("--golden", type=Path, default=GOLDEN)
    args = ap.parse_args()

    golden = json.loads(args.golden.read_text(encoding="utf-8"))
    # Fail closed BEFORE comparing: a golden reviewed against a different ABI
    # major must never bless a run against the current core (TODO-013).
    recorded = golden.get("abi_major")
    current = abi_major_of_header()
    if recorded != current:
        sys.exit(f"FAIL: golden {args.golden.name} was reviewed against ABI "
                 f"major {recorded} but the core declares "
                 f"KYLINMASK_ABI_VERSION={current} — re-review and re-cut the "
                 "golden after the breaking change.")
    gold = {"default": canonical(golden["default"]),
            "negative": canonical(golden["negative"])}
    gold_sha = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in gold.items()}

    files = []
    for r in args.results:
        p = Path(r)
        if p.is_dir():
            files.extend(sorted(f for f in p.glob("*.json")
                                if not f.name.endswith(".env.json")))
        else:
            files.append(p)
    if not files:
        print("FAIL: no result files to compare")
        return 1

    bad = 0
    print(f"golden {golden['case_set']} (ABI major {golden['abi_major']}): "
          f"default={gold_sha['default'][:12]} negative={gold_sha['negative'][:12]}")
    for f in files:
        mode = "negative" if f.name.endswith(".negative.json") else "default"
        app = f.name.removesuffix(".negative.json").removesuffix(".json")
        payload = load(f)
        if payload is None:
            bad += 1
            continue
        got = canonical(payload)
        if got == gold[mode]:
            print(f"PASS {app} [{mode}] sha256={hashlib.sha256(got.encode()).hexdigest()[:12]}")
        else:
            bad += 1
            print(f"FAIL {app} [{mode}] payload differs from golden")
            g, a = json.loads(gold[mode])["results"], payload.get("results", [])
            by_id = {r.get("case_id"): r for r in a}
            for gr in g:
                ar = by_id.get(gr["case_id"])
                if ar != gr:
                    print(f"    {gr['case_id']}: golden={gr!r}")
                    print(f"    {gr['case_id']}: actual={ar!r}")
    if bad:
        print(f"\n{bad} payload(s) differ")
        return 1
    print(f"\nall {len(files)} payload(s) byte-identical to golden")
    return 0


if __name__ == "__main__":
    sys.exit(main())
