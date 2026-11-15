#!/usr/bin/env python3
"""Check the dashboard's per-job image and relay project (plan Phase 0.5).

Run by workflows/check-dashboard-jobs.yaml. Submits two script jobs through
the dashboard's job API, waits for both, and checks them:

1. Regression: the strat-workflow benchmark's selfcheck.sh, a dry run (no
   model call, no Jira change), with no image or relay arguments. It must
   still pass on pipeline-agent:latest and the dashboard's own relay project.
2. Per-job relay project: scripts/relay-job-check.sh from the github.local
   mirror at this run's commit, on CHECK_IMAGE, with relay_project and its
   workload key. The script checks the pod's credential and environment and
   makes one small claude call; this script then confirms in the relay's
   telemetry that a call was recorded under RELAY_PROJECT during the job.

Inputs (environment): DASHBOARD_URL, CHECK_IMAGE, CHECK_MODEL, MIRROR_REPO,
  MIRROR_COMMIT, RELAY_PROJECT, RELAY_WORKLOAD_KEY, RELAY_ADMIN_URL,
  RELAY_ADMIN_KEY_FILE.
Output: one JSON report on stdout with "ok"; always exits 0 (the workflow
  gates on "ok"). No key is printed.
"""

import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

DASHBOARD = os.environ.get("DASHBOARD_URL", "https://dashboard.local").rstrip("/")
CONTEXT = ssl._create_unverified_context()  # internal CA, not in the runner image
TERMINAL = {"completed", "succeeded", "failed", "error"}
EXPERIMENT_ARG = "rhaistrat-initiative-tests/relay-check-from-arg"
EXPERIMENT_ENV = "rhaistrat-initiative-tests/relay-check-from-extra-env"


def http(method, url, body=None, headers=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/json", **({"Content-Type": "application/json"} if data else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(req, context=CONTEXT, timeout=60) as resp:
            payload = resp.read()
            return resp.status, payload.decode(errors="replace") if raw else (json.loads(payload) if payload else None)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")[:500]


def submit(name, body):
    status, reply = http("POST", f"{DASHBOARD}/api/jobs/submit", body)
    if status != 200 or not isinstance(reply, dict) or not reply.get("job_name"):
        raise RuntimeError(f"{name}: submit HTTP {status}: {reply}")
    return reply["job_name"]


def wait(job, timeout_s=900):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status, reply = http("GET", f"{DASHBOARD}/api/jobs/{job}")
        if status == 200 and reply.get("status") in TERMINAL:
            return reply
        time.sleep(5)
    return {"status": "timeout"}


def logs(job):
    status, text = http("GET", f"{DASHBOARD}/api/jobs/{job}/logs", raw=True)
    return text if status == 200 else ""


def relay_calls_since(started_ms):
    """Telemetry rows for RELAY_PROJECT that started after the job was submitted."""
    with open(os.environ["RELAY_ADMIN_KEY_FILE"]) as f:
        token = f.read().strip()
    project = os.environ["RELAY_PROJECT"]
    status, reply = http("GET", f"{os.environ['RELAY_ADMIN_URL'].rstrip('/')}/projects/{project}/telemetry/requests?limit=50",
                         headers={"Authorization": f"Bearer {token}"})
    rows = reply if isinstance(reply, list) else (reply or {}).get("items", []) if isinstance(reply, dict) else []
    recent = []
    for row in rows:
        started = row.get("started_at")
        if isinstance(started, str):
            started = datetime.fromisoformat(started.replace("Z", "+00:00")).timestamp() * 1000
        if isinstance(started, (int, float)) and started >= started_ms:
            recent.append({k: row.get(k) for k in ("project_id", "client_id", "key_id", "client_api", "backend",
                                                     "requested_model", "resolved_model", "http_status",
                                                     "upstream_profile")})
    return recent


def main():
    report = {"ok": False, "jobs": {}}
    try:
        # 1. Regression: an unchanged dry-run job.
        regression = submit("regression", {
            "script": {"path": "var/benchmarks/strat-workflow/scripts/selfcheck.sh"},
            "args": {"model": os.environ["CHECK_MODEL"],
                     "mlflow_experiment": "rhaistrat-initiative-tests/regression-selfcheck"}})
        # 2. Per-job relay project on the test image.
        submitted_ms = time.time() * 1000
        relay = submit("relay", {
            "script": {"repo": os.environ["MIRROR_REPO"], "ref": os.environ["MIRROR_COMMIT"],
                       "path": "var/demos/rhaistrat-initiative-tests/scripts/relay-job-check.sh",
                       "args": [os.environ["RELAY_PROJECT"], EXPERIMENT_ENV]},
            "args": {"model": os.environ["CHECK_MODEL"], "image": os.environ["CHECK_IMAGE"],
                     "relay_project": os.environ["RELAY_PROJECT"],
                     "relay_workload_key": os.environ["RELAY_WORKLOAD_KEY"],
                     "mlflow_experiment": EXPERIMENT_ARG,
                     "extra_env": {"MLFLOW_EXPERIMENT_NAME": EXPERIMENT_ENV}}})

        for name, job in (("regression", regression), ("relay", relay)):
            final = wait(job)
            text = logs(job)
            report["jobs"][name] = {
                "job": job, "status": final.get("status"),
                "checks": [line for line in text.splitlines() if line.startswith(("PASS", "FAIL", "info", "claude:", "exit=", "==="))][-40:],
                "relay_setup_line": next((line for line in text.splitlines() if "Model Relay project for this job" in line), None),
            }
        report["relay_telemetry"] = relay_calls_since(submitted_ms)
        workload_key = os.environ["RELAY_WORKLOAD_KEY"]
        report["key_in_logs"] = any(workload_key in logs(j) for j in (regression, relay))
        rj, rg = report["jobs"]["relay"], report["jobs"]["regression"]
        report["ok"] = (rg["status"] in ("completed", "succeeded") and rj["status"] in ("completed", "succeeded")
                        and any("ALL PASS" in line for line in rj["checks"])
                        and bool(report["relay_telemetry"]) and not report["key_in_logs"])
    except (RuntimeError, OSError, KeyError, ValueError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
