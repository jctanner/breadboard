#!/usr/bin/env python3
"""Seed Breadboard's Model Relay projects, client keys and their Secrets.

All agentic traffic in Breadboard goes through Model Relay. This script owns
the relay side of that wiring so a deploy needs no human step:

  seed    (default) Ensure each Breadboard relay project exists, issue each
          client's key and store it in its Kubernetes Secret. New projects
          get explicit routing with NO default upstream account: requests are
          refused ("No upstream route for this model") until an operator
          assigns one, never sent to the simulator. Keys still valid are kept,
          so re-running is safe; MaaS keys within a week of expiry are
          replaced (they last at most 90 days, so re-run to renew).
  assign  Point every Breadboard project (or --project ...) at an upstream
          account the operator has created in the relay console. Keys and
          Secrets are unchanged: with explicit routing, changing the default
          upstream does not invalidate issued keys.
  status  Show each project's default upstream and each Secret's key.

The relay is reached through `kubectl port-forward` (admin API on
svc/model-relay-admin:8081, inference on svc/model-relay:8080), so this does
not depend on the ingress proxy, /etc/hosts or TLS. Key values stay in memory
and reach kubectl on stdin; they are never printed or passed as arguments.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

NAMESPACE = "ai-pipeline"
WORKLOAD_MOUNT = "/home/pipelineagent/.config/gcloud"
TOKEN_URL = "http://model-relay.ai-pipeline.svc.cluster.local:8082/v1/token"
MIN_REMAINING_MS = 7 * 24 * 3600 * 1000

PROJECTS = {
    "breadboard": "Breadboard services",
    "observatory": "Observatory",
    "strat-evals": "Strat Creator evaluations",
    "draft-evals": "Standalone skill draft evaluations",
    "epic-evals": "Epic Creator evaluations",
}

# Secret -> the relay client whose key it holds. `restart` names Deployments
# that read the Secret at start-up and must restart when the key changes.
CLIENTS = {
    # Dashboard Kubernetes and OpenShell jobs: Claude Code in Vertex mode
    # exchanges this workload key for a short-lived token at the relay.
    "gcp-credentials-relay": {
        "project": "breadboard", "client_id": "breadboard-cluster", "kind": "workload",
        "labels": {"app.kubernetes.io/part-of": "breadboard"}, "restart": [],
    },
    # Fullsend agents (inference.gateway route) and repository onboarding.
    "fullsend-model-relay-key": {
        "project": "breadboard", "client_id": "fullsend-agents", "kind": "maas",
        "name": "Fullsend agents", "labels": {"app.kubernetes.io/part-of": "fullsend"},
        "restart": ["pipeline-dashboard"],
    },
    # Host-side `python main.py` phases (Messages API at relay-api.<domain>);
    # src/cli/cluster_env.py reads it with kubectl, so the host keeps no copy.
    "breadboard-host-relay-key": {
        "project": "breadboard", "client_id": "breadboard-host", "kind": "maas",
        "name": "Breadboard host CLI", "labels": {"app.kubernetes.io/part-of": "breadboard"},
        "restart": [],
    },
    # Strat comparisons use a dedicated, project-scoped Messages key.
    "strat-evals-relay": {
        "project": "strat-evals", "client_id": "strat-evals", "kind": "maas",
        "name": "Strat Creator evaluations", "labels": {"app": "strat-comparison"},
        "restart": [],
    },
    "draft-evals-relay": {
        "project": "draft-evals", "client_id": "draft-evals", "kind": "maas",
        "name": "Standalone skill draft evaluations",
        "labels": {"app": "draft-comparison"}, "restart": [],
    },
    # Epic comparisons are tracked separately from Strat.
    "epic-evals-relay": {
        "project": "epic-evals", "client_id": "epic-evals", "kind": "maas",
        "name": "Epic Creator evaluations", "labels": {"app": "epic-comparison"},
        "restart": [],
    },
    # Observatory's chat agent (Messages API).
    "observatory-relay": {
        "project": "observatory", "client_id": "observatory", "kind": "maas",
        "name": "Observatory", "labels": {"app": "observatory"}, "restart": ["observatory"],
    },
}


def note(message: str) -> None:
    print(f"==> {message}", file=sys.stderr)


def kubectl_json(*args: str) -> dict | None:
    result = subprocess.run(["kubectl", "-n", NAMESPACE, *args, "-o", "json"], capture_output=True, text=True)
    if result.returncode != 0:
        if "NotFound" in result.stderr:
            return None
        raise SystemExit(f"kubectl {' '.join(args)} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def secret(name: str) -> tuple[dict[str, str], dict[str, str]]:
    """A Secret's decoded data and its annotations (both empty if absent)."""
    found = kubectl_json("get", "secret", name) or {}
    data = {k: base64.b64decode(v).decode() for k, v in (found.get("data") or {}).items()}
    return data, (found.get("metadata") or {}).get("annotations") or {}


@contextlib.contextmanager
def forwarded(service: str, port: int):
    """Yield a local base URL forwarded to service:port in the namespace."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        local = probe.getsockname()[1]
    process = subprocess.Popen(
        ["kubectl", "-n", NAMESPACE, "port-forward", f"svc/{service}", f"{local}:{port}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.time() + 30
        while time.time() < deadline:
            if process.poll() is not None:
                raise SystemExit(f"port-forward to {service}:{port} failed: {process.stderr.read().strip()}")
            with socket.socket() as attempt:
                if attempt.connect_ex(("127.0.0.1", local)) == 0:
                    break
            time.sleep(0.3)
        else:
            raise SystemExit(f"port-forward to {service}:{port} did not become ready")
        yield f"http://127.0.0.1:{local}"
    finally:
        process.terminate()
        process.wait(timeout=10)


def call(method: str, url: str, headers: dict[str, str], body: dict | None = None):
    payload = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=payload, method=method,
                                     headers={**headers, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read()
            return response.status, json.loads(text) if text else None
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")[:300]


class Relay:
    def __init__(self, admin_url: str, api_url: str, admin_key: str) -> None:
        self.admin_url, self.api_url = admin_url, api_url
        self.headers = {"Authorization": f"Bearer {admin_key}"}

    def admin(self, method: str, path: str, body: dict | None = None, ok=(200, 201, 204)):
        status, data = call(method, f"{self.admin_url}/api/private/v1{path}", self.headers, body)
        if status not in ok:
            raise SystemExit(f"relay admin {method} {path} -> HTTP {status}: {data}")
        return status, data

    def credentials(self, project: str) -> list[dict]:
        _, listing = self.admin("GET", f"/projects/{project}/credentials?limit=500")
        return listing.get("items", []) if isinstance(listing, dict) else listing

    def authenticates(self, key: str) -> bool:
        # An unassigned project still authenticates (empty model list).
        status, _ = call("GET", f"{self.api_url}/v1/models", {"x-api-key": key})
        return status == 200


def ensure_project(relay: Relay, project: str, display: str) -> None:
    status, current = relay.admin("GET", f"/projects/{project}", ok=(200, 404))
    if status == 404:
        relay.admin("POST", "/projects", {
            "project_id": project, "display_name": display, "enabled": True, "labels": {},
            "model_policy": {"allowed": None, "blocked": []},
            "routing": {"default_upstream": None, "model_overrides": {}},
            "upstream_profile": "default"})
        note(f"created relay project {project} with no upstream account (assign one later)")
        return
    if current.get("routing") is None:
        # Without explicit routing, changing the upstream later would revoke
        # every key. Make the current default explicit; keys are unaffected.
        upstream = current.get("upstream_profile")
        default = None if upstream in (None, "default") else upstream
        relay.admin("PUT", f"/projects/{project}",
                    {**current, "routing": {"default_upstream": default, "model_overrides": {}}})
        note(f"relay project {project}: made routing explicit (default upstream {default or 'none'})")
    default = (current.get("routing") or {}).get("default_upstream")
    note(f"relay project {project} exists (default upstream {default or 'none assigned'})")


def store(name: str, spec: dict, data: dict[str, str], key_id: str) -> None:
    manifest = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
                "metadata": {"name": name, "namespace": NAMESPACE, "labels": spec["labels"],
                             "annotations": {"breadboard/relay-project": spec["project"],
                                             "breadboard/relay-key-id": key_id}},
                "stringData": data}
    applied = subprocess.run(["kubectl", "apply", "-f", "-"], input=json.dumps(manifest), capture_output=True, text=True)
    if applied.returncode != 0:
        raise RuntimeError(applied.stderr.strip())


def ensure_client(relay: Relay, name: str, spec: dict, rotate: bool) -> bool:
    """Keep or (re)issue one client's key. Returns True if the Secret changed."""
    project, client_id = spec["project"], spec["client_id"]
    data, annotations = secret(name)
    key_id = annotations.get("breadboard/relay-key-id") or data.get("key-id")
    ours = [r for r in relay.credentials(project) if r.get("client_id") == client_id]
    row = next((r for r in ours if r.get("key_id") == key_id), None)
    if row and not rotate and annotations.get("breadboard/relay-project", data.get("relay-project")) in (None, project):
        if spec["kind"] == "workload":
            if data.get("workload-key") and data.get("credentials.json"):
                note(f"{name}: keeping workload key {key_id}")
                return False
        else:
            expires = row.get("expires_at_ms")
            fresh = not isinstance(expires, (int, float)) or expires - time.time() * 1000 > MIN_REMAINING_MS
            if fresh and data.get("api-key") and relay.authenticates(data["api-key"]):
                note(f"{name}: keeping key {key_id}")
                return False
    base = f"/projects/{project}/credentials"
    if spec["kind"] == "workload":
        body = {"client_id": client_id, "models": [], "backends": ["anthropic"], "catalog_models": False,
                "vertex_catalog_models": True, "mock_adc": True, "exchange_only": True}
    else:
        body = {"client_id": client_id, "token_type": "maas", "name": spec["name"], "expiresIn": "90d",
                "models": [], "backends": ["anthropic"], "catalog_models": True,
                "vertex_catalog_models": False, "mock_adc": False, "exchange_only": False}
    _, issued = relay.admin("POST", base, body)
    if spec["kind"] == "workload":
        credential = {
            "type": "external_account",
            "audience": f"//iam.googleapis.com/projects/000000000001/locations/global/"
                        f"workloadIdentityPools/{project}/providers/vertex-shim",
            "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
            "token_url": TOKEN_URL,
            "credential_source": {"file": f"{WORKLOAD_MOUNT}/workload-key", "format": {"type": "text"}},
        }
        values = {"credentials.json": json.dumps(credential, indent=2), "workload-key": issued["api_key"]}
    else:
        values = {"api-key": issued["api_key"], "key-id": issued["key_id"], "relay-project": project}
    try:
        store(name, spec, values, issued["key_id"])
    except RuntimeError as error:
        relay.admin("DELETE", f"{base}/{issued['key_id']}")
        raise SystemExit(f"{name}: storing the key failed, so it was revoked: {error}")
    # Only now retire this client's earlier keys, so a failure never leaves it keyless.
    for old in ours:
        relay.admin("DELETE", f"{base}/{old['key_id']}")
    note(f"{name}: issued key {issued['key_id']} for {client_id} in project {project}"
         + (f"; revoked {', '.join(r['key_id'] for r in ours)}" if ours else ""))
    return True


def restart(deployments: set[str]) -> None:
    for deployment in sorted(deployments):
        if kubectl_json("get", "deployment", deployment) is None:
            continue
        subprocess.run(["kubectl", "-n", NAMESPACE, "rollout", "restart", f"deployment/{deployment}"],
                       check=True, capture_output=True)
        note(f"restarted deployment/{deployment} to load its new key")


def assign(relay: Relay, upstream: str, projects: list[str]) -> None:
    _, accounts = relay.admin("GET", "/upstream-accounts")
    account = next((a for a in accounts.get("items", []) if a.get("account_id") == upstream), None)
    if account is None:
        raise SystemExit(f"upstream account {upstream!r} does not exist; create it in the relay console first")
    state = account.get("upstream_auth", {}).get("state")
    if state != "ready":
        note(f"warning: upstream account {upstream!r} is {state!r}, not ready; assigning anyway")
    for project in projects:
        _, current = relay.admin("GET", f"/projects/{project}")
        routing = current.get("routing") or {"model_overrides": {}}
        if routing.get("default_upstream") == upstream:
            note(f"{project}: already uses {upstream}")
            continue
        relay.admin("PUT", f"/projects/{project}",
                    {**current, "routing": {**routing, "default_upstream": upstream}, "upstream_profile": upstream})
        note(f"{project}: default upstream is now {upstream}")


def status(relay: Relay) -> None:
    for project in PROJECTS:
        code, current = relay.admin("GET", f"/projects/{project}", ok=(200, 404))
        upstream = (current.get("routing") or {}).get("default_upstream") if code == 200 else None
        print(f"project {project}: {'missing' if code == 404 else (upstream or 'no upstream assigned')}")
    for name, spec in CLIENTS.items():
        data, annotations = secret(name)
        key_id = annotations.get("breadboard/relay-key-id") or data.get("key-id")
        live = key_id in {r.get("key_id") for r in relay.credentials(spec["project"])} if key_id else False
        print(f"secret {name}: {'missing' if not data else (key_id or 'unknown key')}"
              f"{'' if not data else (' (live)' if live else ' (NOT on the relay)')}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    seed = sub.add_parser("seed", help="create projects, keys and Secrets (default)")
    seed.add_argument("--project", action="append", choices=sorted(PROJECTS),
                      help="limit to these projects (default: all)")
    seed.add_argument("--rotate", action="store_true", help="issue new keys even if the current ones work")
    pick = sub.add_parser("assign", help="point Breadboard projects at an upstream account")
    pick.add_argument("upstream")
    pick.add_argument("--project", action="append", choices=sorted(PROJECTS),
                      help="limit to these projects (default: all)")
    sub.add_parser("status", help="show projects and Secrets")
    options = parser.parse_args()

    admin_data, _ = secret("model-relay-admin")
    if not admin_data.get("admin-api-key"):
        raise SystemExit("Secret model-relay-admin is missing; deploy Model Relay first")
    with forwarded("model-relay-admin", 8081) as admin_url, forwarded("model-relay", 8080) as api_url:
        relay = Relay(admin_url, api_url, admin_data["admin-api-key"].strip())
        for _ in range(60):
            if call("GET", f"{api_url}/health", {})[0] == 200:
                break
            time.sleep(2)
        else:
            raise SystemExit("Model Relay did not become healthy")
        if options.command == "assign":
            assign(relay, options.upstream, options.project or list(PROJECTS))
        elif options.command == "status":
            status(relay)
        else:
            selected = set(getattr(options, "project", None) or PROJECTS)
            for project, display in PROJECTS.items():
                if project in selected:
                    ensure_project(relay, project, display)
            changed: set[str] = set()
            for name, spec in CLIENTS.items():
                if spec["project"] not in selected:
                    continue
                if ensure_client(relay, name, spec, getattr(options, "rotate", False)):
                    changed.update(spec["restart"])
            restart(changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
