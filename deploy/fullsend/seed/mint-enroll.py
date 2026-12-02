#!/usr/bin/env python3
"""Enrol repositories with the dev mint: Breadboard's `fullsend mint enroll`.

Fullsend's mint authorizes a caller only if its repository is enrolled in
PER_REPO_WIF_REPOS (or that list is ``*``, public mode); organization
membership authorizes nobody (Fullsend ADRs 0044 and 0078). Upstream's
`fullsend mint enroll <owner/repo>` updates that list on the deployed mint
without redeploying it. Here the list is the ConfigMap
``fullsend-mint-enrollment`` (key ``per-repo-wif-repos``, one repository per
line), which the mint mounts and re-reads on every request. It is kept out
of the mint manifest so a redeploy never drops an enrolment; this script
and dashboard onboarding only ever merge into it.

Usage: mint-enroll.py enroll OWNER/REPO...
       mint-enroll.py unenroll OWNER/REPO...
       mint-enroll.py list
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

NAMESPACE = "ai-pipeline"
CONFIGMAP = "fullsend-mint-enrollment"
KEY = "per-repo-wif-repos"
REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")


def parse(text: str) -> list[str]:
    """Enrolled repositories from the ConfigMap value, lower-cased, deduplicated, in order."""
    entries = [item.strip().lower() for item in text.replace(",", "\n").splitlines()]
    return list(dict.fromkeys(item for item in entries if item))


def render(repos: list[str]) -> str:
    return "".join(f"{repo}\n" for repo in repos)


def read() -> list[str]:
    result = subprocess.run(["kubectl", "-n", NAMESPACE, "get", "configmap", CONFIGMAP, "-o", "json"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        if "NotFound" in result.stderr:
            return []
        raise SystemExit(f"reading ConfigMap {CONFIGMAP}: {result.stderr.strip()}")
    return parse((json.loads(result.stdout).get("data") or {}).get(KEY, ""))


def write(repos: list[str]) -> None:
    manifest = {"apiVersion": "v1", "kind": "ConfigMap",
                "metadata": {"name": CONFIGMAP, "namespace": NAMESPACE,
                             "labels": {"app.kubernetes.io/part-of": "fullsend"}},
                "data": {KEY: render(repos)}}
    applied = subprocess.run(["kubectl", "apply", "-f", "-"], input=json.dumps(manifest),
                             capture_output=True, text=True)
    if applied.returncode != 0:
        raise SystemExit(f"writing ConfigMap {CONFIGMAP}: {applied.stderr.strip()}")


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("enroll", "unenroll", "list"):
        sys.exit(__doc__)
    command, targets = sys.argv[1], [item.strip().lower() for item in sys.argv[2:]]
    current = read()
    if command == "list":
        print("\n".join(current) if current else "(nothing enrolled)")
        return 0
    if not targets:
        sys.exit(f"{command} needs at least one OWNER/REPO")
    bad = [t for t in targets if t != "*" and not REPO.match(t)]
    if bad:
        # A bare organization is refused, as upstream's mint enroll refuses it.
        sys.exit(f"expected OWNER/REPO (or *), got: {', '.join(bad)}")
    if command == "enroll":
        wanted = current + [t for t in targets if t not in current]
    else:
        wanted = [repo for repo in current if repo not in targets]
    if wanted != current:
        write(wanted)
    verb = "enrolled" if command == "enroll" else "unenrolled"
    print(f"{verb}: {', '.join(targets)}; mint enrolment now {len(wanted)} repositories")
    return 0


if __name__ == "__main__":
    sys.exit(main())
