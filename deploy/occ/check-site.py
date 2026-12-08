#!/usr/bin/env python3
"""Read-only qualification of the live OCC and Slack file/chat surfaces."""
import argparse
import base64
import http.client
import ipaddress
import json
import re
import socket
import ssl
import subprocess


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--context", required=True)
    p.add_argument("--domain", required=True)
    p.add_argument("--connect-ip", type=ipaddress.IPv4Address)
    p.add_argument("--namespace", required=True)
    p.add_argument("--agent", required=True)
    p.add_argument("--team", required=True)
    p.add_argument("--channel", required=True)
    a = p.parse_args()
    label = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
    uid = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    if not (all(label.fullmatch(v) for v in a.domain.split(".")) and
            re.fullmatch("ns_" + uid, a.namespace) and re.fullmatch("agt_" + uid, a.agent) and
            re.fullmatch(r"T[A-Z0-9]+", a.team) and re.fullmatch(r"[CGD][A-Z0-9]+", a.channel)):
        p.error("use a DNS name and exact OCC/Slack IDs")

    def get(namespace, kind, name):
        return json.loads(subprocess.check_output(["kubectl", "--context", a.context, "-n", namespace,
                                                    "get", kind, name, "-o", "json"]))

    ca = get("ai-pipeline", "configmap", "internal-ca-cert")["data"]["ca.crt"]
    tls = ssl.create_default_context(cadata=ca)
    credentials = get("openclaw-system", "secret", "occ-bootstrap-credentials")
    occ_key = base64.b64decode(credentials["data"]["admin-service-key"]).decode()
    credentials = get("ai-pipeline", "secret", "slack-emulator-qe-live")
    slack_key = base64.b64decode(credentials["data"]["read-token"]).decode()

    def request(service, path, headers=None, expected=(200,), as_json=False):
        con = http.client.HTTPSConnection(f"{service}.{a.domain}", context=tls, timeout=15)
        if a.connect_ip:
            con._create_connection = lambda addr, timeout, local: socket.create_connection(
                (str(a.connect_ip), addr[1]), timeout, local)
        try:
            con.request("GET", path, headers=headers or {})
            resp = con.getresponse()
            if resp.status not in expected:
                raise SystemExit(f"{service} {path}: HTTP {resp.status}, expected {expected}")
            body = resp.read()
            return json.loads(body) if as_json else body
        finally:
            con.close()

    for service, path in (("occ", "/console/"), ("slack", "/")):
        if b"<!doctype html" not in request(service, path).lower():
            raise SystemExit(f"{service}: console HTML missing")
    base = f"/namespaces/{a.namespace}/agents/{a.agent}"
    files = ("AGENTS.md", "SOUL.md", "IDENTITY.md", "USER.md")
    for name in files:
        out = request("occ", f"{base}/workspace/files/{name}", {"x-api-key": occ_key}, as_json=True)["data"]
        if out.get("name") != name or not isinstance(out.get("content"), str):
            raise SystemExit(f"OCC did not return the expected {name}")
    request("occ", f"{base}/workspace/files/SOUL.md", expected=(401, 403))
    history = f"/_emu/workspaces/{a.team}/conversations/{a.channel}/messages?limit=1"
    request("slack", history, expected=(401, 403))
    out = request("slack", history, {"Authorization": f"Bearer {slack_key}"}, as_json=True)
    if out.get("ok") is not True or not isinstance(out.get("messages"), list):
        raise SystemExit("Slack did not return persisted messages")
    print("Live Slack and OCC UIs, four workspace files, and authenticated QE inspection verified.")


if __name__ == "__main__":
    main()
