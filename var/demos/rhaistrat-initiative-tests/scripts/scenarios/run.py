#!/usr/bin/env python3
"""Run one Phase 2 scenario and print its report.

  run.py <scenario id>      e.g. D7-reg, D11, D7-run, D2

The id maps to a module in this package (D7-reg -> d7_reg.py), whose
`run(ctx)` does the work (see harness.py). The last line is
"=== ALL PASS ===" when no check failed and no expected failure passed,
which is what the dashboard_job step looks for.
"""

import importlib
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import Ctx  # noqa: E402


def main():
    scenario = sys.argv[1]
    ctx = Ctx(scenario)
    try:
        module = importlib.import_module(scenario.lower().replace("-", "_"))
        module.run(ctx)
    except Exception as exc:  # a crash is a failure, with its trace in the log
        traceback.print_exc()
        ctx.check(f"{scenario} ran to completion", False, f"{type(exc).__name__}: {exc}")
    print(f"=== {'FAILURES' if ctx.failed else 'ALL PASS'} ===")
    return 1 if ctx.failed else 0


if __name__ == "__main__":
    sys.exit(main())
