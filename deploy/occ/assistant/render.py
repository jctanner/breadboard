#!/usr/bin/env python3
"""Render the assistant's OCC API payloads without contacting OCC."""
import argparse
import copy
import json
import os
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
FILES = ("AGENTS.md", "SOUL.md", "IDENTITY.md", "USER.md")
MODEL = "claude-haiku-5-5"
MODEL_ID = "anthropic/" + MODEL
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def configuration(domain):
    if len(domain) > 230 or not all(LABEL.fullmatch(label) for label in domain.split(".")):
        raise ValueError("domain must contain lowercase DNS labels")
    config = json.loads((HERE.parent / "agent-model-relay.json").read_text())
    values = config["values"]
    values["agents"]["defaults"].update({
        "model": {"primary": MODEL_ID, "fallbacks": []},
        "models": {MODEL_ID: {"agentRuntime": {"id": "openclaw"}}},
    })
    provider = values["models"]["providers"]["anthropic"]
    spec = copy.deepcopy(provider["models"][0])
    spec.update(id=MODEL, name="Claude Haiku 5.5 via Model Relay")
    provider.update(baseUrl=f"https://relay-api.{domain}", models=[spec])
    values["tools"] = {"allow": ["read", "write", "edit"], "fs": {"workspaceOnly": True}}
    return config


def agent(configuration_id, namespace_id, secret_id):
    if not re.fullmatch("cfg_" + UUID, configuration_id):
        raise ValueError("an exact OCC configuration ID is required")
    if not re.fullmatch("ns_" + UUID, namespace_id) or not re.fullmatch("sec_" + UUID, secret_id):
        raise ValueError("the OCC Secret reference requires exact namespace and secret IDs")
    return {
        "name": "breadboard-assistant",
        "configurationId": configuration_id,
        "executionMode": "embedded",
        "harnessAuth": {"method": "api_key", "source": {
            "kind": "secret", "namespaceId": namespace_id, "id": secret_id,
        }},
        "initialWorkspaceFiles": {name: (HERE / name).read_text() for name in FILES},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    config_parser = actions.add_parser("configuration")
    config_parser.add_argument("--domain", default=os.environ.get("BREADBOARD_DOMAIN", "local"))
    agent_parser = actions.add_parser("agent")
    agent_parser.add_argument("--configuration", required=True)
    agent_parser.add_argument("--namespace", required=True)
    agent_parser.add_argument("--secret-id", required=True, help="ID returned by the OCC Secret API")
    args = parser.parse_args()
    try:
        payload = (configuration(args.domain) if args.action == "configuration" else
                   agent(args.configuration, args.namespace, args.secret_id))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
