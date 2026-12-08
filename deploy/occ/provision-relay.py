#!/usr/bin/env python3
"""Issue or reuse the CC-178 inference-only credential without printing it."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import runpy
import subprocess
import sys

PROJECT = "breadboard"
CLIENT = "cc178-occ-pilot"
MODEL = "claude-sonnet-4-6"
NAME = "occ-pilot-relay"
NAMESPACE = "openclaw-system"


def kubectl(*args: str, payload: str | None = None) -> str:
    result = subprocess.run(
        ["kubectl", "-n", NAMESPACE, *args], input=payload,
        capture_output=True, text=True,
    )
    if result.returncode:
        raise SystemExit(f"kubectl {args[0]} for {NAMESPACE} failed")
    return result.stdout


def main() -> None:
    if len(sys.argv) != 2 or subprocess.check_output(
        ["kubectl", "config", "current-context"], text=True
    ).strip() != sys.argv[1]:
        raise SystemExit("Pass the selected kubeconfig context explicitly")
    helpers = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "relay-clients.py"))
    admin_key = helpers["secret"]("model-relay-admin")[0].get("admin-api-key")
    if not admin_key:
        raise SystemExit("Model Relay admin key is unavailable")

    def checked(method: str, url: str, headers: dict, body: dict | None, expected: int):
        status, result = helpers["call"](method, url, headers, body)
        if status != expected:
            raise SystemExit(f"Model Relay {method} returned HTTP {status} (expected {expected})")
        return result

    with helpers["forwarded"]("model-relay-admin", 8081) as admin, helpers["forwarded"]("model-relay", 8080) as api:
        auth = {"Authorization": f"Bearer {admin_key}"}
        path = f"{admin}/api/private/v1/projects/{PROJECT}/credentials"
        existing = kubectl("get", "secret", NAME, "--ignore-not-found", "-o", "json")
        if existing:
            parsed = json.loads(existing)
            key = base64.b64decode(parsed["data"]["api-key"]).decode()
            print("Checking existing OCC relay credential")
        else:
            listing = checked("GET", path + "?limit=500", auth, None, 200)
            rows = listing.get("items", []) if isinstance(listing, dict) else listing
            if any(row.get("client_id") == CLIENT for row in rows):
                raise SystemExit("OCC relay credential already exists without a Kubernetes Secret")
            issued = checked("POST", path, auth, {
                "client_id": CLIENT, "token_type": "maas", "name": "CC-178 OCC pilot",
                "expiresIn": "7d", "models": [MODEL], "backends": ["anthropic"],
                "catalog_models": True, "vertex_catalog_models": False,
                "mock_adc": False, "exchange_only": False,
            }, 201)
            key = issued["api_key"]
            manifest = {
                "apiVersion": "v1", "kind": "Secret", "type": "Opaque",
                "metadata": {"name": NAME, "namespace": NAMESPACE},
                "stringData": {"api-key": key, "key-id": issued["key_id"], "relay-project": PROJECT},
            }
            kubectl("create", "-f", "-", payload=json.dumps(manifest))
            print(f"Stored new scoped credential in {NAMESPACE}/{NAME}")
        catalog = checked("GET", api + "/v1/models", {"x-api-key": key}, None, 200)
        if MODEL not in {row.get("id") for row in catalog.get("data", [])}:
            raise SystemExit(f"The OCC relay credential cannot see {MODEL}")
        print(f"Relay credential verified for {MODEL}")


if __name__ == "__main__":
    main()
