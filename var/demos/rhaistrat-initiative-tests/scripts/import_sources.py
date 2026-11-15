#!/usr/bin/env python3
"""Import the code under test into github.local (plan Phase 1.1-1.4).

Run by workflows/import-sources.yaml. For each repository in SOURCES (the
`sources` table in vars.yaml):

1. creates `<org>/<name>` on github.local if it is missing;
2. fetches each pinned commit from upstream (github.com);
3. for a ref with patches, applies them on its base with `git am`, using a
   fixed committer identity and date, so every run makes the same commit;
4. pushes each ref as a branch, never forcing. A branch already at that
   commit is left alone; a branch at any other commit fails the run, so a
   moved pin or an edited patch is never pushed over silently.

Patches are `git format-patch` files under this directory's patches/, one
topic each; their commit messages say what they change and why.

Inputs (environment): GITHUB_BASE, GITHUB_ORG, GITHUB_USER, GITHUB_TOKEN,
  SOURCES (JSON). Output: one JSON report on stdout with "ok";
  always exits 0 (the workflow gates on "ok"). The token is never printed.
"""

import json
import os
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

BASE = os.environ.get("GITHUB_BASE", "https://github.local").rstrip("/")
ORG = os.environ["GITHUB_ORG"]
USER = os.environ.get("GITHUB_USER", "admin")
TOKEN = os.environ["GITHUB_TOKEN"]
# patches/ beside scripts/, wherever markov checked this directory out.
PATCH_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "patches")
CONTEXT = ssl._create_unverified_context()  # internal CA, not in the runner image
# The committer of applied patches. Fixed, with a fixed date, so the same
# base and patch always give the same commit SHA.
COMMITTER = {"GIT_COMMITTER_NAME": "rhaistrat-initiative-tests",
             "GIT_COMMITTER_EMAIL": "rhaistrat-initiative-tests@breadboard.local",
             "GIT_COMMITTER_DATE": "2026-11-05T00:00:00Z"}


class Failed(Exception):
    pass


def api(method, path, body=None):
    """One API call; retried while the emulator reports a transient write lock."""
    for _ in range(10):
        status, reply = _api_once(method, path, body)
        if status not in (500, 503):
            return status, reply
        time.sleep(2)  # same bounded retry as end-to-end's import-repo.yaml
    return status, reply


def _api_once(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{BASE}/api/v3{path}", data=data, method=method, headers={
        "Authorization": f"token {TOKEN}", "Accept": "application/json",
        **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(req, context=CONTEXT, timeout=60) as resp:
            payload = resp.read()
            return resp.status, json.loads(payload) if payload else None
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")[:300]


def git(*args, cwd, env=None):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                            env={**os.environ, "GIT_SSL_NO_VERIFY": "1", "GIT_TERMINAL_PROMPT": "0", **(env or {})})
    if result.returncode != 0:
        # Never echo a URL with the token in it.
        raise Failed(f"git {args[0]}: {result.stderr.replace(TOKEN, '***').strip()[:400]}")
    return result.stdout.strip()


def ensure_repo(name):
    status, _ = api("GET", f"/repos/{ORG}/{name}")
    if status == 200:
        return "exists"
    if status != 404:
        raise Failed(f"{ORG}/{name}: HTTP {status}")
    status, body = api("POST", f"/orgs/{ORG}/repos", {"name": name, "private": False, "auto_init": False})
    if status not in (200, 201):
        raise Failed(f"creating {ORG}/{name}: HTTP {status}: {body}")
    return "created"


def remote_heads(remote, work):
    out = git("ls-remote", "--heads", remote, cwd=work)
    return {line.split("\t")[1].removeprefix("refs/heads/"): line.split("\t")[0]
            for line in out.splitlines() if "\t" in line}


def build_ref(ref, work):
    """Return the commit for one ref: its base, or its base with patches applied."""
    base = ref["sha"]
    if not ref.get("patches"):
        return base
    tree = os.path.join(work, "apply-" + ref["branch"].replace("/", "_"))
    git("worktree", "add", "--detach", tree, base, cwd=work)
    for patch in ref["patches"]:
        git("am", "--keep-cr", os.path.join(PATCH_DIR, patch), cwd=tree, env=COMMITTER)
    return git("rev-parse", "HEAD", cwd=tree)


def import_repo(source):
    name = source["name"]
    report = {"repo": f"{ORG}/{name}", "action": ensure_repo(name), "refs": []}
    with tempfile.TemporaryDirectory() as work:
        git("init", "-q", cwd=work)
        for sha in sorted({ref["sha"] for ref in source["refs"]}):
            git("fetch", "-q", source["upstream"], sha, cwd=work)
        remote = f"{BASE.replace('https://', f'https://{USER}:{TOKEN}@')}/{ORG}/{name}.git"
        existing = remote_heads(remote, work)
        # main first, so an empty repository gets it as its default branch.
        for ref in sorted(source["refs"], key=lambda r: r["branch"] != "main"):
            commit = build_ref(ref, work)
            have = existing.get(ref["branch"])
            if have == commit:
                result = "unchanged"
            elif have is None:
                git("push", "-q", remote, f"{commit}:refs/heads/{ref['branch']}", cwd=work)
                result = "pushed"
            else:
                raise Failed(f"{name} {ref['branch']} is at {have[:12]} on github.local, not {commit[:12]}; "
                             "refusing to force-push")
            report["refs"].append({"branch": ref["branch"], "base": ref["sha"][:12], "commit": commit,
                                   "patches": ref.get("patches", []), "result": result})
    return report


def main():
    report = {"org": ORG, "repos": [], "ok": False}
    try:
        for source in json.loads(os.environ["SOURCES"]):
            report["repos"].append(import_repo(source))
        report["ok"] = True
    except (Failed, OSError, KeyError, ValueError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
