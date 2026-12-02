#!/usr/bin/env python3
"""Provision Observatory's Model Relay project and API key Secret.

Observatory's chat agent calls the Anthropic Messages API through Model Relay
(ANTHROPIC_BASE_URL in deploy/k8s/18-observatory.yaml); it holds no Google
credential. This script:

1. ensures relay project OBSERVATORY_RELAY_PROJECT (default ``observatory``)
   exists, with OBSERVATORY_RELAY_UPSTREAM (default
   ``gcp-strat-creator-evals``) as its default upstream account. The upstream
   account itself is configured by the operator in the relay console first;
2. keeps the key in Secret ``observatory-relay`` while it still authenticates
   and has more than a week before expiry, otherwise revokes this client's
   earlier keys and issues a 90-day MaaS key with catalog access.

--rotate forces a new key. Keys stay in memory and reach kubectl on stdin,
never in process arguments or output. Run from the host, where
relay.<domain> and relay-api.<domain> resolve (BREADBOARD_DOMAIN, default
``local``).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

NAMESPACE = "ai-pipeline"
SECRET = "observatory-relay"
CLIENT_ID = "observatory"
PROJECT = os.environ.get("OBSERVATORY_RELAY_PROJECT", "observatory")
UPSTREAM = os.environ.get("OBSERVATORY_RELAY_UPSTREAM", "gcp-strat-creator-evals")
DOMAIN = os.environ.get("BREADBOARD_DOMAIN", "local")
ADMIN = f"https://relay.{DOMAIN}/api/private/v1"
API = f"https://relay-api.{DOMAIN}"
MIN_REMAINING_MS = 7 * 24 * 3600 * 1000


def kubectl_json(*args: str) -> dict | None:
    result = subprocess.run(["kubectl", "-n", NAMESPACE, *args, "-o", "json"], capture_output=True, text=True)
    if result.returncode != 0:
        if "NotFound" in result.stderr:
            return None
        raise SystemExit(f"kubectl {' '.join(args)} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def secret_data(name: str) -> dict[str, str]:
    data = (kubectl_json("get", "secret", name) or {}).get("data", {})
    return {k: base64.b64decode(v).decode().strip() for k, v in data.items()}


def call(context, method: str, url: str, headers: dict[str, str], body: dict | None = None):
    payload = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=payload, method=method,
                                     headers={**headers, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, context=context, timeout=30) as response:
            text = response.read()
            return response.status, json.loads(text) if text else None
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")[:300]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rotate", action="store_true", help="issue a new key even if the current one works")
    options = parser.parse_args()

    ca = secret_data("model-relay-tls").get("ca.crt")
    admin_key = secret_data("model-relay-admin").get("admin-api-key")
    if not ca or not admin_key:
        raise SystemExit("Model Relay is not deployed (Secrets model-relay-tls/model-relay-admin missing)")
    context = ssl.create_default_context(cadata=ca)
    admin = {"Authorization": f"Bearer {admin_key}"}

    def relay(method: str, path: str, body: dict | None = None, ok=(200, 201, 204)):
        status, data = call(context, method, ADMIN + path, admin, body)
        if status not in ok:
            raise SystemExit(f"relay admin {method} {path} -> HTTP {status}: {data}")
        return status, data

    _, accounts = relay("GET", "/upstream-accounts")
    account = next((a for a in accounts.get("items", []) if a.get("account_id") == UPSTREAM), None)
    if account is None:
        raise SystemExit(f"relay upstream account {UPSTREAM!r} does not exist; create it in the relay console first")
    if account.get("upstream_auth", {}).get("state") != "ready":
        raise SystemExit(f"relay upstream account {UPSTREAM!r} is not ready; reconnect it in the console")

    status, _ = relay("GET", f"/projects/{PROJECT}", ok=(200, 404))
    if status == 404:
        relay("POST", "/projects", {
            "project_id": PROJECT, "display_name": "Observatory", "enabled": True, "labels": {},
            "model_policy": {"allowed": None, "blocked": []},
            "routing": {"default_upstream": UPSTREAM, "model_overrides": {}},
            "upstream_profile": UPSTREAM})
        print(f"created relay project {PROJECT} (default upstream {UPSTREAM})", file=sys.stderr)

    base = f"/projects/{PROJECT}/credentials"
    _, listing = relay("GET", f"{base}?limit=500")
    ours = [r for r in (listing.get("items", []) if isinstance(listing, dict) else listing)
            if r.get("client_id") == CLIENT_ID]

    current = secret_data(SECRET)
    if current.get("api-key") and not options.rotate:
        row = next((r for r in ours if r.get("key_id") == current.get("key-id")), None)
        expires = (row or {}).get("expires_at_ms")
        fresh = row is not None and (not isinstance(expires, (int, float))
                                     or expires - time.time() * 1000 > MIN_REMAINING_MS)
        status, _ = call(context, "GET", f"{API}/v1/models", {"x-api-key": current["api-key"]})
        if fresh and status == 200:
            print(json.dumps({"secret": SECRET, "project": PROJECT, "key_id": current["key-id"], "action": "kept"}))
            return 0
        print(f"Existing key unusable (models status {status}, credential {'found' if row else 'missing'}); replacing",
              file=sys.stderr)

    for row in ours:
        relay("DELETE", f"{base}/{row['key_id']}")
    _, issued = relay("POST", base, {
        "client_id": CLIENT_ID, "token_type": "maas", "name": "Observatory", "expiresIn": "90d",
        "models": [], "backends": ["anthropic"], "catalog_models": True,
        "vertex_catalog_models": False, "mock_adc": False, "exchange_only": False})
    manifest = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
                "metadata": {"name": SECRET, "namespace": NAMESPACE, "labels": {"app": "observatory"}},
                "stringData": {"api-key": issued["api_key"], "key-id": issued["key_id"], "relay-project": PROJECT}}
    applied = subprocess.run(["kubectl", "apply", "-f", "-"], input=json.dumps(manifest), capture_output=True, text=True)
    if applied.returncode != 0:
        relay("DELETE", f"{base}/{issued['key_id']}")
        raise SystemExit(f"storing the key failed; key revoked: {applied.stderr.strip()}")
    print(json.dumps({"secret": SECRET, "project": PROJECT, "key_id": issued["key_id"], "action": "issued",
                      "revoked": [r["key_id"] for r in ours], "expires": issued.get("expiresAt")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
