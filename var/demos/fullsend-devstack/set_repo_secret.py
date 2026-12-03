#!/usr/bin/env python3
"""Set an Actions secret on a GitHub-emulator repository, sealed to the
repository's public key as on GitHub. The value is read from stdin and never
printed; only the outcome is.

    echo -n "$VALUE" | uv run --with pynacl python3 set_repo_secret.py OWNER/REPO NAME

Used by the CC-144 demo to give demos/envguard the key issued in the relay's
`demos` project (dashboard onboarding sets a key from project `breadboard`).
Authenticates with the emulator's development admin token, read from the live
deployment.
"""

from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.request

from nacl import encoding, public

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reset_demos import admin_token, kubectl  # noqa: E402


def main() -> int:
    repository, name = sys.argv[1], sys.argv[2]
    value = sys.stdin.read()
    if not value.strip():
        sys.exit("no value on stdin")
    domain = os.environ.get("BREADBOARD_DOMAIN", "testbox.local")
    context = ssl.create_default_context(cadata=kubectl("get", "configmap", "internal-ca-cert", "-o", "jsonpath={.data.ca\\.crt}"))
    base = f"https://github.{domain}/api/v3/repos/{repository}/actions/secrets"
    headers = {"Authorization": f"token {admin_token()}", "Accept": "application/json", "Content-Type": "application/json"}

    def call(method, path, body=None):
        request = urllib.request.Request(base + path, method=method, headers=headers,
                                         data=None if body is None else json.dumps(body).encode())
        with urllib.request.urlopen(request, context=context, timeout=15) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)

    _, key = call("GET", "/public-key")
    sealed = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
    encrypted = sealed.encrypt(value.encode(), encoding.Base64Encoder()).decode()
    status, _ = call("PUT", f"/{name}", {"encrypted_value": encrypted, "key_id": key["key_id"]})
    print(f"{repository}: secret {name} {'created' if status == 201 else 'updated'} (sealed; value not shown)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
