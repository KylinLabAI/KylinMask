#!/usr/bin/env python3
"""sampleWinPythonTest — Windows consumer of the published Python binding.

Runs the same case suite as the macOS sample (one source of truth). The only
Windows-specific behaviour lives in the wrapper, not here: `kylinmask` resolves
the core from `PYTHON_KYLINMASK_LIB` / `KYLINMASK_LIB` down to `kylinmask.dll`,
and hard-fails with exit 2 when nothing loadable is found.

Usage: python main.py [--case <ID>] [--all] [--config <path>] [--input <text>]
                      [--lib <path>] [--json]
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

SHARED = Path(__file__).resolve().parent.parent / "sampleMacPythonTest" / "main.py"

if not SHARED.is_file():  # pragma: no cover - only on a broken checkout
    sys.exit(f"3 harness misuse: shared suite missing at {SHARED}")

runpy.run_path(str(SHARED), run_name="__main__")
