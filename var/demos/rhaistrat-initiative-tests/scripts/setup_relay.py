#!/usr/bin/env python3
"""Set up the Model Relay project the tests' agents use (plan Phase 0.4).

Run by workflows/setup-relay.yaml, once. It is idempotent: a second run
changes nothing and issues no new key while the one in vars.yaml is live.

1. Checks that the upstream account (RELAY_UPSTREAM, "Vertex strategy
   evaluations") exists and is ready.
2. Creates the relay project RELAY_PROJECT routed to that account, or fixes
   its routing if it drifted.
3. Keeps two keys (see KEYS): the client key, for the probe, and the
   exchange-only workload key that Vertex-mode jobs use; it checks the
   workload key's token exchange. Each is reused while vars.yaml names a live
   one. Otherwise any earlier key of that kind (same client_id) that never
   reached vars.yaml is revoked and a new one issued, so the project holds at
   most one of each. A new key is written to its file on the artifacts
   volume, mode 0640: the runner writes as root with the shared pipeline
   group (gid 1000), which the dashboard pod, used to copy it, belongs to.
   It is copied into vars.yaml (the user approved keeping it there; it only
   works against this local relay). No key goes in the report: markovd logs
   facts, and masks the key vars only where meta.yaml's secrets names them.
4. Probe: lists the key's models, sends one Messages call capped at a few
   output tokens, and checks the project's telemetry recorded it. That shows
   the upstream token refreshes, routing is right, and usage lands under the
   new project.

Inputs (environment, from the workflow's params):
  RELAY_ADMIN_URL, RELAY_API_URL, RELAY_PROJECT, RELAY_UPSTREAM,
  RELAY_CLIENT_KEY, RELAY_CLIENT_KEY_ID, RELAY_WORKLOAD_KEY,
  RELAY_WORKLOAD_KEY_ID (empty until each is first issued), RELAY_TOKEN_URL,
  RELAY_PROBE_MODEL (empty: pick the smallest Claude model the key lists),
  RELAY_ADMIN_KEY_FILE (the mounted model-relay-admin Secret's admin-api-key),
  RELAY_KEY_FILE, RELAY_WORKLOAD_KEY_FILE (where a newly issued key is written).
Output: one JSON report on stdout, with "ok". It always exits 0, so a key
issued before a later failure is still reported; the workflow fails the run
when "ok" is false.
"""

import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ADMIN_URL = os.environ.get("RELAY_ADMIN_URL", "https://relay.local/api/private/v1").rstrip("/")
API_URL = os.environ.get("RELAY_API_URL", "https://relay-api.local").rstrip("/")
PROJECT = os.environ["RELAY_PROJECT"]
UPSTREAM = os.environ["RELAY_UPSTREAM"]
CLIENT_ID = "rhaistrat-initiative-tests"
# The relay's certificates are signed by the cluster's internal CA, which the
# runner image doesn't carry (same as scripts/jiralib.py).
CONTEXT = ssl._create_unverified_context()


class Failed(Exception):
    """A setup step failed; the message goes in the report."""


def http(method, url, headers, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/json", **({"Content-Type": "application/json"} if data else {}), **headers})
    try:
        with urllib.request.urlopen(req, context=CONTEXT, timeout=120) as resp:
            payload = resp.read()
            return resp.status, json.loads(payload) if payload else None
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        try:
            return exc.code, json.loads(payload) if payload else None
        except json.JSONDecodeError:
            return exc.code, payload.decode(errors="replace")[:500]


def admin(method, path, body=None):
    with open(os.environ.get("RELAY_ADMIN_KEY_FILE", "/etc/model-relay-admin/admin-api-key")) as f:
        token = f.read().strip()
    return http(method, ADMIN_URL + path, {"Authorization": f"Bearer {token}"}, body)


def items(payload):
    """List rows from a relay listing, which is either a list or {"items": [...]}."""
    if isinstance(payload, list):
        return payload
    return (payload or {}).get("items", []) if isinstance(payload, dict) else []


# --- 1. Upstream account -----------------------------------------------------

def check_upstream():
    status, account = admin("GET", f"/upstream-accounts/{UPSTREAM}")
    if status != 200:
        raise Failed(f"upstream account {UPSTREAM!r}: HTTP {status}")
    auth = account.get("upstream_auth") or {}
    if auth.get("state") != "ready":
        raise Failed(f"upstream account {UPSTREAM!r} is {auth.get('state')!r}, not ready")
    return {"account": UPSTREAM, "display_name": account.get("display_name"), "provider": account.get("provider"),
            "mode": auth.get("mode"), "gcp_project": auth.get("project_id"), "region": auth.get("region")}


# --- 2. Project --------------------------------------------------------------

def ensure_project():
    want = {"project_id": PROJECT, "display_name": "rhaistrat initiative tests", "enabled": True, "labels": {},
            "model_policy": {"allowed": None, "blocked": []},
            "routing": {"default_upstream": UPSTREAM, "model_overrides": {}},
            "upstream_profile": UPSTREAM}
    status, current = admin("GET", f"/projects/{PROJECT}")
    if status == 404:
        status, body = admin("POST", "/projects", want)
        if status != 201:
            raise Failed(f"creating project {PROJECT}: HTTP {status}: {body}")
        return "created"
    if status != 200:
        raise Failed(f"reading project {PROJECT}: HTTP {status}: {current}")
    routing = current.get("routing") or {}
    if routing.get("default_upstream") == UPSTREAM and current.get("enabled"):
        return "unchanged"
    fix = {**current, **{k: want[k] for k in ("enabled", "routing", "upstream_profile")}}
    status, body = admin("PUT", f"/projects/{PROJECT}", fix)
    if status != 200:
        raise Failed(f"updating project {PROJECT}: HTTP {status}: {body}")
    return "routing fixed"


# --- 3. Keys -----------------------------------------------------------------

# Two keys, each reused while vars.yaml names a live one:
# - the client key (Anthropic Messages, x-api-key): the probe below;
# - the workload key (exchange-only): Vertex-mode dashboard jobs exchange it at
#   the relay's token endpoint through an external_account credential, which
#   the job writes itself (scripts/lib/job_setup.sh).
KEYS = {
    "client": {"client_id": CLIENT_ID, "env": "RELAY_CLIENT_KEY", "file_env": "RELAY_KEY_FILE",
               "grants": {"token_type": "maas", "name": "rhaistrat-initiative-tests agents",
                          "expiresIn": "90d", "backends": ["anthropic"], "catalog_models": True}},
    "workload": {"client_id": f"{CLIENT_ID}-workload", "env": "RELAY_WORKLOAD_KEY",
                 "file_env": "RELAY_WORKLOAD_KEY_FILE",
                 "grants": {"token_type": "maas", "name": "rhaistrat-initiative-tests jobs (Vertex)",
                            "expiresIn": "90d", "backends": ["anthropic"], "vertex_catalog_models": True,
                            "mock_adc": True, "exchange_only": True}},
}


def ensure_key(kind):
    """Return (key, key_id, issued, revoked) for KEYS[kind]."""
    spec = KEYS[kind]
    key, key_id = os.environ.get(spec["env"], ""), os.environ.get(spec["env"] + "_ID", "")
    status, listing = admin("GET", f"/projects/{PROJECT}/credentials?limit=500")
    if status != 200:
        raise Failed(f"listing keys: HTTP {status}: {listing}")
    rows = items(listing)
    if key and key_id in {row.get("key_id") for row in rows}:
        return key, key_id, False, []
    # An earlier key of this kind that never reached vars.yaml can't be used
    # by anyone; revoke it so the project holds one key of each kind.
    revoked = []
    for row in rows:
        if row.get("client_id") == spec["client_id"] and row.get("key_id") != key_id:
            status, body = admin("DELETE", f"/projects/{PROJECT}/credentials/{row['key_id']}")
            if status not in (200, 204):
                raise Failed(f"revoking stale {kind} key {row['key_id']}: HTTP {status}: {body}")
            revoked.append(row["key_id"])
    status, issued = admin("POST", f"/projects/{PROJECT}/credentials",
                           {"client_id": spec["client_id"], **spec["grants"]})
    if status != 201:
        raise Failed(f"issuing the {kind} key: HTTP {status}: {issued}")
    return issued["api_key"], issued["key_id"], True, revoked


def check_exchange(workload_key):
    """Exchange the workload key for an access token, as a job's credential does."""
    body = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
        "audience": f"//iam.googleapis.com/projects/000000000001/locations/global/workloadIdentityPools/{PROJECT}/providers/vertex-shim",
        "scope": "https://www.googleapis.com/auth/cloud-platform",
        "requested_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "subject_token": workload_key,
    }).encode()
    req = urllib.request.Request(os.environ["RELAY_TOKEN_URL"], data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, context=CONTEXT, timeout=60) as resp:
            reply = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise Failed(f"workload key exchange: HTTP {exc.code}: {exc.read()[:300]!r}") from exc
    if not reply.get("access_token"):
        raise Failed("workload key exchange returned no access_token")
    return {"token_type": reply.get("token_type"), "expires_in": reply.get("expires_in")}


# --- 4. Probe ----------------------------------------------------------------

def probe(key):
    status, catalog = http("GET", f"{API_URL}/v1/models", {"x-api-key": key})
    if status != 200:
        raise Failed(f"GET /v1/models with the key: HTTP {status}: {catalog}")
    models = sorted(m["id"] for m in catalog.get("data", []))
    model = os.environ.get("RELAY_PROBE_MODEL") or next(
        (m for size in ("haiku", "sonnet", "opus") for m in models if size in m), None)
    if not model:
        raise Failed(f"no Claude model listed for the key: {models}")
    started = time.time()
    status, reply = http("POST", f"{API_URL}/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"}, {
        "model": model, "max_tokens": 8, "messages": [{"role": "user", "content": "Reply with: ok"}]})
    if status != 200:
        raise Failed(f"probe call to {model}: HTTP {status}: {reply}")
    # Telemetry is written after the response; give it a moment.
    rows = []
    for _ in range(10):
        status, telemetry = admin("GET", f"/projects/{PROJECT}/telemetry/requests?limit=5")
        rows = items(telemetry) if status == 200 else []
        if rows:
            break
        time.sleep(1)
    latest = rows[0] if rows else None
    return {"models": models, "model": model, "latency_s": round(time.time() - started, 2),
            "reply_text": "".join(c.get("text", "") for c in reply.get("content", [])),
            "usage": reply.get("usage"), "telemetry_rows": len(rows),
            "telemetry_latest_keys": sorted(latest) if latest else None,
            "telemetry_latest": {k: latest.get(k) for k in ("project_id", "model", "upstream", "upstream_account",
                                                            "status", "input_tokens", "output_tokens")
                                 if k in latest} if latest else None}


def write_key_file(kind, key, key_id):
    spec = KEYS[kind]
    path = os.environ[spec["file_env"]]
    var = spec["env"].lower()  # the vars.yaml name, e.g. relay_workload_key
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    os.fchmod(fd, 0o640)  # also when the file already exists with other bits
    with os.fdopen(fd, "w") as f:
        json.dump({var: key, f"{var}_id": key_id, "relay_project": PROJECT}, f)
    return path


def main():
    report = {"project": PROJECT, "upstream": UPSTREAM, "ok": False}
    try:
        report["upstream_account"] = check_upstream()
        report["project_action"] = ensure_project()
        keys = {}
        for kind in KEYS:
            key, key_id, issued, revoked = ensure_key(kind)
            keys[kind] = key
            report[kind] = {"key_id": key_id, "issued": issued, "stale_keys_revoked": revoked}
            if issued:
                report[kind]["key_file"] = write_key_file(kind, key, key_id)
        report["workload"]["exchange"] = check_exchange(keys["workload"])
        report["probe"] = probe(keys["client"])
        report["ok"] = report["probe"]["telemetry_rows"] > 0
    except (Failed, OSError, KeyError, ValueError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
