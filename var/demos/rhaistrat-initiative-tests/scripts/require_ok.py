#!/usr/bin/env python3
"""Gate step: fail the run unless a script's JSON report says "ok": true.

The runner scripts here always exit 0, so a report is never lost to a failed
step; this gate is what fails the run. It reads the report from REPORT (the
reporting step's stdout) and exits 1, printing the report's "error" if it has
one, when "ok" is not true.
"""

import json
import os
import sys

try:
    report = json.loads(os.environ["REPORT"])
except (KeyError, ValueError) as exc:
    sys.exit(f"gate: no readable report ({type(exc).__name__}: {exc})")
if report.get("ok") is not True:
    sys.exit(f"gate: report not ok: {report.get('error') or 'a check failed; see the report fact'}")
print("gate: ok")
