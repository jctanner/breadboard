#!/usr/bin/env python3
"""Print the Fullsend Mint's most recent audit line for one repository and role,
without any token data. For the CC-144 demo's terminal card.

    mint_audit.py demos/envguard triage
"""
import json
import subprocess
import sys

repo, role = sys.argv[1], sys.argv[2]
log = subprocess.run(["kubectl", "-n", "ai-pipeline", "logs", "deploy/fullsend-mint-dev", "--since=3h"],
                     capture_output=True, text=True, check=True).stdout
lines = [json.loads(l) for l in log.splitlines() if l.startswith("{")]
hits = [l for l in lines if l.get("repository") == repo and l.get("role") == role and l.get("event") in ("minted", "refused")]
if not hits:
    sys.exit(f"no mint audit line for {repo} role {role}")
last = hits[-1]
keep = ["event", "mode", "role", "repository", "permissions", "expires_at", "subject", "job_workflow_ref", "reason"]
print(json.dumps({k: last[k] for k in keep if k in last}, indent=1))
