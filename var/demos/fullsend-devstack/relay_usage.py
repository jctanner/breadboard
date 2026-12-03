#!/usr/bin/env python3
"""Per-stage Model Relay usage for the CC-144 demo run.

Every Fullsend role in demos/envguard uses the one relay key the repository
holds, so the relay cannot tell roles apart by key. Each agent job does run in
its own time window, though, so this asks the relay's telemetry for project
`demos` within each job's window (start and end from the GitHub emulator) and
prints one row per stage, plus the project total.

    relay_usage.py STORY_STATE_JSON
"""

from __future__ import annotations

import base64
import json
import os
import ssl
import subprocess
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reset_demos import admin_token, kubectl  # noqa: E402

DOMAIN = os.environ.get("BREADBOARD_DOMAIN", "testbox.local")
REPOSITORY = "demos/envguard"
PROJECT = "demos"


def main() -> int:
    story = json.load(open(sys.argv[1]))
    ctx = ssl.create_default_context(cadata=kubectl("get", "configmap", "internal-ca-cert", "-o", "jsonpath={.data.ca\\.crt}"))
    gh_token = admin_token()
    relay_key = base64.b64decode(subprocess.run(
        ["kubectl", "-n", "ai-pipeline", "get", "secret", "model-relay-admin", "-o", "jsonpath={.data.admin-api-key}"],
        check=True, capture_output=True, text=True).stdout).decode().strip()

    def get(url, auth):
        request = urllib.request.Request(url, headers={"Authorization": auth, "Accept": "application/json"})
        with urllib.request.urlopen(request, context=ctx, timeout=30) as response:
            return json.loads(response.read())

    def usage(start=None, end=None):
        query = {"project_id": PROJECT}
        if start:
            query["from"], query["to"] = start, end
        return get(f"https://relay.{DOMAIN}/api/private/v1/telemetry/aggregate?{urllib.parse.urlencode(query)}", f"Bearer {relay_key}")

    def row(name, data):
        tok = data["generation_tokens"]
        cache = tok["cache_read_input_tokens"] + tok["cache_creation_input_tokens"]
        models = ", ".join(sorted({m.get("model", "?") for m in data.get("models", [])})) or "-"
        return f"{name:<10} {data['request_count']:>8} {tok['input_tokens']:>10,} {tok['output_tokens']:>10,} {cache:>12,}  {models}"

    print(f"Model Relay · project {PROJECT} · {REPOSITORY}")
    print(f"{'stage':<10} {'requests':>8} {'input':>10} {'output':>10} {'cache r+w':>12}  model")
    # Every stage job in order (story["stages"], recorded by story.mjs), numbering repeats:
    # review 1, fix 1, review 2, ... Older state files only have one entry per stage.
    entries, seen = [], {}
    for item in story.get("stages") or [dict(stage=s, **story[s]) for s in ("triage", "code", "review", "fix", "rereview") if story.get(s)]:
        name = item["stage"].lower()
        seen[name] = seen.get(name, 0) + 1
        entries.append((f"{name} {seen[name]}" if name in ("review", "fix") else name, item["job"]))
    first = last = None
    for stage, job_id in entries:
        job = get(f"https://github.{DOMAIN}/api/v3/repos/{REPOSITORY}/actions/jobs/{job_id}", f"token {gh_token}")
        if not job.get("started_at") or not job.get("completed_at"):
            continue
        first = min(first or job["started_at"], job["started_at"])
        last = max(last or job["completed_at"], job["completed_at"])
        print(row(stage, usage(job["started_at"], job["completed_at"])))
    # The project's usage history outlives a deleted-and-recreated project, so the total is
    # bounded to this run: first agent job start to last agent job end.
    if first:
        print(row("this run", usage(first, last)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
