#!/usr/bin/env python3
"""Same-change-set gate for the consumer E2E suite (TODO-010 / §7.1).

Any change to the masked-API contract, a wrapper's public surface or the
recorded case set must land together with the corresponding consumer-side
updates in ONE diff — never spread over consecutive commits that would let the
suite's contract and its enforcement drift apart.

Internal helper — invoked through the build entry
(`scripts/build.py test --e2e-changeset-gate <base-ref>`); CI YAML never calls
this script directly.

Change classification over `git diff --name-only <base>...HEAD` (three-dot:
only what this change set introduced, not what the branch is behind by):
  - API   : core/include/kylinmask.h, core/src/ffi.rs, or anything under a
            wrapper's public surface (wrappers/<lang>/src, lib, include,
            wrappers/<lang>/<package>/ sources) — excluding pure test files.
  - SUITE : test/e2e/cases/ or test/e2e/golden/ (the recorded case set).
  - APPS  : test/e2e/apps/ (the consumer apps).

Enforced rule:
  API touch        → SUITE touch AND APPS touch (the API change must be
                     exercised by an updated case set through updated apps).
  SUITE touch      → APPS touch (a new/altered case or golden must run
                     through an app that consumes it).
"""

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

API_PATHS = ("core/include/kylinmask.h", "core/src/ffi.rs")
API_DIRS = ("wrappers/",)
# Per-wrapper public-surface roots (sources) vs everything that is NOT a
# public surface: tests, docs, build plumbing.
WRAPPER_PUBLIC_DIRS = ("src/", "lib/", "include/", "kylinmask/")
WRAPPER_EXEMPT = ("test", "tests", "README", "docs/")


def changed_files(base):
    r = subprocess.run(["git", "diff", "--name-only", f"{base}...HEAD"],
                       cwd=REPO_ROOT, text=True, capture_output=True)
    if r.returncode != 0:
        print(f"FAIL: cannot diff against '{base}': {r.stderr.strip()}")
        sys.exit(1)
    return [line.strip() for line in r.stdout.splitlines() if line.strip()]


def is_api(path):
    if path.startswith(API_PATHS):
        return True
    if not path.startswith(API_DIRS):
        return False
    rest = path[len("wrappers/"):]
    if any(exempt in rest.lower() for exempt in WRAPPER_EXEMPT):
        return False
    return any(seg in rest for seg in WRAPPER_PUBLIC_DIRS)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", required=True,
                    help="git ref the change set is diffed against (e.g. the "
                         "previous release tag or the PR base branch)")
    args = ap.parse_args()

    files = changed_files(args.base)
    if not files:
        print(f"OK empty diff vs '{args.base}'")
        return 0

    api = sorted(f for f in files if is_api(f))
    suite = sorted(f for f in files
                   if f.startswith(("test/e2e/cases/", "test/e2e/golden/")))
    apps = sorted(f for f in files if f.startswith("test/e2e/apps/"))

    print(f"same-change-set gate vs '{args.base}': "
          f"{len(files)} files (api={len(api)}, suite={len(suite)}, apps={len(apps)})")
    for f in api:
        print(f"  api   {f}")
    for f in suite:
        print(f"  suite {f}")
    for f in apps:
        print(f"  apps  {f}")

    problems = []
    if api and not (suite and apps):
        missing = []
        if not suite:
            missing.append("test/e2e/cases/ or test/e2e/golden/ (recorded case set)")
        if not apps:
            missing.append("test/e2e/apps/ (consumer apps)")
        problems.append("public API / wrapper surface changed without the "
                        "consumer-side updates in the SAME change set: "
                        + ", ".join(missing))
    if suite and not apps:
        problems.append("case set / golden changed without any consumer app "
                        "update in the SAME change set (the new or re-frozen "
                        "cases must be exercised through an app)")
    if not problems:
        print("OK same-change-set rule satisfied")
        return 0
    for p in problems:
        print(f"FAIL {p}")
    print("\nThe consumer E2E contract (sdk-e2e-sample-app-matrix.md §7.1) "
          "requires API, case-set, golden and app updates to land together. "
          "Extend or update the apps/cases in this same diff, or split the "
          "API change so the suite change rides along.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
