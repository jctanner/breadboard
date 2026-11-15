#!/usr/bin/env python3
"""Host-side: print the job report of one markovd run of this directory.

  scripts/show-report.py <run id> [--all]

Reads the run's log with markovd-cli (run it from the Breadboard root, so
.markovd-cli-config.toml applies) and prints the report the dashboard_job
step registered: the job, its status and its PASS / FAIL / EXPECTED-FAIL /
XPASS lines (with --all, also info lines). Exit 0 when the report says ok.
"""

import json
import subprocess
import sys


def main():
    run_id = sys.argv[1]
    show_all = "--all" in sys.argv[2:]
    log = subprocess.run(["./bin/markovd-cli", "runs", "logs", run_id], capture_output=True, text=True).stdout
    line = next((x for x in log.splitlines() if 'registered "job_run"' in x), None)
    if line is None:
        failed = [x for x in log.splitlines() if " failed:" in x]
        print(f"{run_id}: no job report; {failed[-1][-300:] if failed else 'no failure line either'}")
        return 1
    raw = line.split("stdout:", 1)[1].strip()
    raw = raw[: raw.rfind("}") + 1]
    report = json.loads(raw)
    checks = report.get("checks", [])
    counts = {k: sum(c.startswith(k) for c in checks) for k in ("PASS", "FAIL", "EXPECTED-FAIL", "XPASS")}
    print(f"{run_id}: ok={report.get('ok')} status={report.get('status')} job={report.get('job')} "
          f"{report.get('duration_s')}s " + " ".join(f"{k}={v}" for k, v in counts.items()))
    if report.get("error"):
        print(f"  error: {report['error']}")
    for c in checks:
        if c.startswith(("FAIL", "EXPECTED-FAIL", "XPASS")) or (show_all and c.startswith(("PASS", "info"))):
            print(f"  {c[:300]}")
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
