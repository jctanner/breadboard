#!/usr/bin/env python3
"""Provision the isolated Socket Mode pilot without printing credentials."""

import argparse
import base64
import http.client
import json
import re
import secrets
import socket
import ssl
import subprocess
from pathlib import Path

NS = "ai-pipeline"
SLACK_HOST = "slack.testbox.local"
OWNER_EMAIL = "jtanner@testbox.local"
CHANNEL = "relay-pilot"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("context")
    parser.add_argument("phase", choices=["workspace", "seed", "bridge"])
    parser.add_argument("--owner-email", default=OWNER_EMAIL)
    parser.add_argument("--gateway-namespace")
    parser.add_argument("--gateway-service")
    args = parser.parse_args()

    def kubectl(*words, data=None):
        return subprocess.run(
            ["kubectl", "--context", args.context, *words], input=data,
            text=True, check=True, stdout=subprocess.PIPE,
        ).stdout

    def get_secret(name, namespace=NS, required=True):
        output = kubectl("-n", namespace, "get", "secret", name, "-o", "json",
                         *([] if required else ["--ignore-not-found"]))
        return (
            {k: base64.b64decode(v).decode() for k, v in json.loads(output)["data"].items()}
            if output else None
        )

    def create_secret(name, values):
        doc = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
               "metadata": {"name": name, "namespace": NS}, "stringData": values}
        kubectl("create", "-f", "-", data=json.dumps(doc))
        print(f"Created {NS}/{name}")

    if args.phase in {"workspace", "seed"}:
        if get_secret("slack-emulator-seed", required=False):
            print("Existing Slack workspace seed preserved")
            return
        user = args.owner_email.split("@", 1)[0]
        workspace = {
            "domain": "breadboard", "name": "Breadboard",
            "users": [{"name": user, "real_name": user, "email": args.owner_email,
                       "password": secrets.token_urlsafe(24), "owner": True}],
        }
        if args.phase == "seed":
            workspace["apps"] = [{
                "manifest": {
                    "display_information": {"name": "Relay Pilot"},
                    "features": {"bot_user": {"display_name": "Relay Pilot"}},
                    "oauth_config": {"scopes": {"bot": ["chat:write", "app_mentions:read", "groups:read"]}},
                    "settings": {"socket_mode_enabled": True,
                                 "event_subscriptions": {"bot_events": ["app_mention"]}},
                },
                "bot_token": "xoxb-" + secrets.token_urlsafe(32),
                "app_token": "xapp-" + secrets.token_urlsafe(32),
            }]
            workspace["channels"] = [{"name": CHANNEL, "private": True, "members": [user, "Relay Pilot"]}]
        create_secret("slack-emulator-seed", {"fixture.json": json.dumps({"workspaces": [workspace]})})
        return

    ns, gateway = args.gateway_namespace, args.gateway_service
    if not all(x and re.fullmatch(r"[a-z0-9][a-z0-9-]*[a-z0-9]", x) for x in (ns, gateway)):
        parser.error("bridge requires an exact gateway Service and namespace")
    gateway_svc = json.loads(kubectl("-n", ns, "get", "svc", gateway, "-o", "json"))
    if gateway_svc["spec"]["selector"].get("app.kubernetes.io/name") != gateway:
        raise SystemExit("Gateway selector does not match the exact pilot Service")
    proxy = json.loads(kubectl("-n", NS, "get", "svc", "ingress-proxy", "-o", "json"))
    proxy_ip = proxy["spec"]["clusterIP"]
    lan_ip = proxy["status"]["loadBalancer"]["ingress"][0]["ip"]
    ca = json.loads(kubectl("-n", NS, "get", "cm", "internal-ca-cert", "-o", "json"))["data"]["ca.crt"]
    tls = ssl.create_default_context(cadata=ca)
    fixture = json.loads(get_secret("slack-emulator-seed")["fixture.json"])
    app = fixture["workspaces"][0]["apps"][0]

    def slack(method, params):
        conn = http.client.HTTPSConnection(SLACK_HOST, context=tls, timeout=10)
        conn._create_connection = lambda _, timeout, source: socket.create_connection(
            (lan_ip, 443), timeout, source
        )
        try:
            conn.request("POST", "/api/" + method, json.dumps(params),
                         {"Authorization": "Bearer " + app["bot_token"],
                          "Content-Type": "application/json"})
            reply = conn.getresponse()
            result = json.loads(reply.read())
            if reply.status != 200 or result.get("ok") is not True:
                raise SystemExit(f"Slack {method} failed: HTTP {reply.status}, {result.get('error')}")
            return result
        finally:
            conn.close()

    identity = slack("auth.test", {})
    channels = slack("conversations.list", {"types": "private_channel"})["channels"]
    matches = [row["id"] for row in channels if row["name"] == CHANNEL]
    if len(matches) != 1:
        raise SystemExit("Bot cannot see exactly one private relay-pilot channel")
    password = get_secret(gateway.replace("gateway-", "gateway-password-", 1), ns)["gateway-password"]
    values = {"SLACK_TEAM_ID": identity["team_id"], "SLACK_CHANNEL_ID": matches[0],
              "SLACK_APP_TOKEN": app["app_token"], "SLACK_BOT_TOKEN": app["bot_token"],
              "AGENT_CHAT_TOKEN": password}
    existing = get_secret("slack-occ-bridge", required=False)
    if existing is None:
        create_secret("slack-occ-bridge", values)
    elif existing != values:
        raise SystemExit("Existing bridge Secret differs. Inspect before rotating it.")
    manifest = (Path(__file__).parent / "bridge.yaml").read_text()
    manifest = manifest.replace("GATEWAY_NAMESPACE", ns).replace("GATEWAY_SERVICE", gateway)
    manifest = manifest.replace("INGRESS_PROXY_IP", proxy_ip)
    print(kubectl("apply", "--dry-run=server", "-f", "-", data=manifest), end="")
    print(kubectl("apply", "-f", "-", data=manifest), end="")


if __name__ == "__main__":
    main()
