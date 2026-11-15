#!/usr/bin/env python3
"""Submit one dashboard script job, wait for it, and report its checks.

Used by the `dashboard_job` step type. The job runs a script from the
github.local mirror at the run's own commit (MIRROR_REPO, MIRROR_COMMIT),
so what runs is exactly what this run's workflow published.

Inputs (environment):
  DASHBOARD_URL, MIRROR_REPO, MIRROR_COMMIT;
  JOB_PATH    script path inside the mirror;
  JOB_ARGS    JSON list of string arguments;
  JOB_IMAGE   pipeline-agent:<tag>, or empty for the dashboard default;
  JOB_MODEL   the job's model;
  JOB_EXPERIMENT  MLflow experiment name;
  JOB_TIMEOUT_S   how long to wait (default 3600);
  JOB_RELAY   "true" to bill the job's model calls to RELAY_PROJECT, with
              RELAY_WORKLOAD_KEY (the dashboard's per-job relay project).
Output: one JSON report on stdout: the job name, its final status, and its
  log's PASS/FAIL/info lines. "ok" is true only when the job completed and its
  log says "=== ALL PASS ===". Always exits 0 (a report_gate step gates).
"""

import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request

DASHBOARD = os.environ.get("DASHBOARD_URL", "https://dashboard.local").rstrip("/")
CONTEXT = ssl._create_unverified_context()  # internal CA, not in the runner image
TERMINAL = {"completed", "succeeded", "failed", "error"}
REPORTED = ("PASS", "FAIL", "EXPECTED-FAIL", "XPASS", "info", "===", "---")


def http(method, url, body=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/json", **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(req, context=CONTEXT, timeout=60) as resp:
            payload = resp.read()
            return resp.status, payload.decode(errors="replace") if raw else (json.loads(payload) if payload else None)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")[:500]


def main():
    report = {"ok": False}
    try:
        args = {"model": os.environ["JOB_MODEL"], "mlflow_experiment": os.environ["JOB_EXPERIMENT"]}
        if os.environ.get("JOB_IMAGE"):
            args["image"] = os.environ["JOB_IMAGE"]
        if os.environ.get("JOB_RELAY") == "true":
            args["relay_project"] = os.environ["RELAY_PROJECT"]
            args["relay_workload_key"] = os.environ["RELAY_WORKLOAD_KEY"]
        script = {"repo": os.environ["MIRROR_REPO"], "ref": os.environ["MIRROR_COMMIT"],
                  "path": os.environ["JOB_PATH"], "args": json.loads(os.environ.get("JOB_ARGS") or "[]")}
        status, reply = http("POST", f"{DASHBOARD}/api/jobs/submit", {"script": script, "args": args})
        if status != 200 or not isinstance(reply, dict) or not reply.get("job_name"):
            raise RuntimeError(f"submit: HTTP {status}: {reply}")
        job = report["job"] = reply["job_name"]
        started = time.time()
        deadline = started + int(os.environ.get("JOB_TIMEOUT_S") or 3600)
        final = {"status": "timeout"}
        while time.time() < deadline:
            status, reply = http("GET", f"{DASHBOARD}/api/jobs/{job}")
            if status == 200 and reply.get("status") in TERMINAL:
                final = reply
                break
            time.sleep(10)
        report["status"] = final.get("status")
        report["duration_s"] = round(time.time() - started)
        status, text = http("GET", f"{DASHBOARD}/api/jobs/{job}/logs", raw=True)
        lines = text.splitlines() if status == 200 else []
        report["checks"] = [line for line in lines if line.startswith(REPORTED)][-80:]
        report["ok"] = report["status"] in ("completed", "succeeded") and "=== ALL PASS ===" in lines
    except (RuntimeError, OSError, KeyError, ValueError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
