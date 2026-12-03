#!/usr/bin/env python3
"""Remove the `demos` organisation from the GitHub emulator, so chapter 3 of the
CC-144 demo ("from nothing to an onboarded repo") can be filmed again.

It deletes, in order:
  1. every repository owned by the organisation;
  2. every GitHub App installation on it (onboarding installs the Fullsend
     role Apps there, and organisation ids are reused, so a stale
     installation would follow a recreated organisation);
  3. the organisation itself;
  4. the Mint enrolment of every `demos/*` repository (dashboard onboarding
     enrols each repository for per-repo minting; a stale enrolment would
     survive the repository);
  5. with --relay, the Model Relay project `demos`: its keys are revoked, then
     the project is deleted. Its usage history is NOT deleted: a recreated
     `demos` project shows the old requests too, so per-run figures must be
     bounded by time (relay_usage.py does).

It touches nothing outside the organisation. Without --yes it only prints
what it would delete.

The emulator's development admin token is read from the live deployment's
environment at run time and never printed. Run from the repository root:

    python3 var/demos/fullsend-devstack/reset_demos.py            # dry run
    python3 var/demos/fullsend-devstack/reset_demos.py --yes      # delete
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

NAMESPACE = "ai-pipeline"
MINT_ENROLL = Path(__file__).resolve().parents[3] / "deploy/fullsend/seed/mint-enroll.py"


def enrolled(prefix: str) -> list[str]:
    out = subprocess.run([sys.executable, str(MINT_ENROLL), "list"], check=True,
                         capture_output=True, text=True).stdout
    return [line.strip() for line in out.splitlines() if line.strip().lower().startswith(prefix)]


def kubectl(*args: str) -> str:
    return subprocess.run(["kubectl", "-n", NAMESPACE, *args], check=True,
                          capture_output=True, text=True).stdout


def admin_token() -> str:
    spec = json.loads(kubectl("get", "deploy", "github-emulator", "-o", "json"))
    for container in spec["spec"]["template"]["spec"]["containers"]:
        for env in container.get("env", []):
            if env["name"] == "GITHUB_EMULATOR_DEFAULT_ADMIN_TOKEN" and env.get("value"):
                return env["value"]
    raise SystemExit("GITHUB_EMULATOR_DEFAULT_ADMIN_TOKEN is not set on the github-emulator deployment")


class Emulator:
    def __init__(self, base: str, token: str, ca_pem: str) -> None:
        self.base, self.token = base.rstrip("/"), token
        self.context = ssl.create_default_context(cadata=ca_pem)

    def call(self, method: str, path: str):
        request = urllib.request.Request(self.base + path, method=method, headers={
            "Authorization": f"token {self.token}", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, context=self.context, timeout=30) as response:
                body = response.read()
                return json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{method} {path}: HTTP {exc.code} {exc.read()[:200]!r}") from None


RELAY_PROJECT = "demos"


def relay_reset(domain: str, ca: str, yes: bool) -> None:
    key = subprocess.run(["kubectl", "-n", NAMESPACE, "get", "secret", "model-relay-admin", "-o",
                          "jsonpath={.data.admin-api-key}"], check=True, capture_output=True, text=True).stdout
    import base64
    relay = Emulator(f"https://relay.{domain}/api/private/v1", "", ca)
    relay.token = None
    headers = {"Authorization": f"Bearer {base64.b64decode(key).decode().strip()}", "Accept": "application/json"}

    def call(method, path):
        request = urllib.request.Request(relay.base + path, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, context=relay.context, timeout=30) as response:
                body = response.read()
                return response.status, (json.loads(body) if body else None)
        except urllib.error.HTTPError as exc:
            return exc.code, None

    status, _ = call("GET", f"/projects/{RELAY_PROJECT}")
    if status == 404:
        print(f"relay project {RELAY_PROJECT}: nothing to delete")
        return
    _, listing = call("GET", f"/projects/{RELAY_PROJECT}/credentials?limit=500")
    items = (listing or {}).get("items", listing if isinstance(listing, list) else [])
    verb = "deleting" if yes else "would delete"
    for item in items:
        print(f"{verb} relay key {item.get('client_id')} ({item.get('key_id')}) in project {RELAY_PROJECT}")
        if yes:
            call("DELETE", f"/projects/{RELAY_PROJECT}/credentials/{item['key_id']}")
    print(f"{verb} relay project {RELAY_PROJECT}")
    if yes:
        status, _ = call("DELETE", f"/projects/{RELAY_PROJECT}")
        if status not in (200, 204):
            raise SystemExit(f"relay: DELETE /projects/{RELAY_PROJECT} -> HTTP {status}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--org", default="demos")
    parser.add_argument("--yes", action="store_true", help="delete; without it, only report")
    parser.add_argument("--relay", action="store_true", help=f"also remove the Model Relay project {RELAY_PROJECT!r}")
    options = parser.parse_args()

    domain = os.environ.get("BREADBOARD_DOMAIN", "testbox.local")
    ca = kubectl("get", "configmap", "internal-ca-cert", "-o", "jsonpath={.data.ca\\.crt}")
    gh = Emulator(f"https://github.{domain}", admin_token(), ca)
    org = options.org.lower()
    if org != "demos" and not org.startswith("demos-"):
        # Guard: this script must never reach fullsend-dev, halfsend or any
        # organisation that conformance or other demos rely on.
        raise SystemExit(f"refusing to reset {org!r}: only 'demos' or 'demos-*' organisations")
    verb = "deleting" if options.yes else "would delete"

    orgs = [o for o in gh.call("GET", "/admin/api/organizations") if o["login"].lower() == org]
    repos = [r for r in gh.call("GET", "/admin/api/repositories")
             if r["full_name"].lower().startswith(org + "/")]
    installs = []
    for app in gh.call("GET", "/admin/api/apps"):
        detail = gh.call("GET", f"/admin/api/apps/{app['app_id']}")
        installs += [(app["app_id"], app.get("slug"), i["id"]) for i in detail.get("installations") or []
                     if str(i.get("owner") or "").lower() == org]

    enrolments = enrolled(org + "/")

    if options.relay:
        relay_reset(domain, ca, options.yes)
    if not (orgs or repos or installs or enrolments):
        print(f"{org}: nothing to delete")
        return 0
    for repo in repos:
        print(f"{verb} repository {repo['full_name']}")
        if options.yes:
            gh.call("DELETE", f"/admin/api/repositories/{repo['id']}")
    for app_id, slug, install_id in installs:
        print(f"{verb} installation {install_id} of App {slug or app_id} on {org}")
        if options.yes:
            gh.call("DELETE", f"/admin/api/apps/{app_id}/installations/{install_id}")
    for value in orgs:
        print(f"{verb} organisation {value['login']}")
        if options.yes:
            gh.call("DELETE", f"/admin/api/organizations/{value['id']}")
    for repo in enrolments:
        print(f"{verb} Mint enrolment of {repo}")
    if options.yes and enrolments:
        subprocess.run([sys.executable, str(MINT_ENROLL), "unenroll", *enrolments], check=True)
    if not options.yes:
        print("dry run; pass --yes to delete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
