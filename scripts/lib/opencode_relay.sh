#!/usr/bin/env bash
# Route OpenCode's Vertex-Anthropic provider through Model Relay.
#
# All agentic traffic in Breadboard goes through Model Relay. Claude Code
# reads ANTHROPIC_VERTEX_BASE_URL, which k8s_orchestrator.py sets for relay-
# routed jobs; OpenCode's google-vertex-anthropic provider does not, and would
# call *-aiplatform.googleapis.com directly. This sets the provider's baseURL
# in opencode.json to the relay's Vertex path for the job's project. The
# provider still authenticates with GOOGLE_APPLICATION_CREDENTIALS, which in a
# relay-routed job is the relay's external_account credential, so the token
# comes from the relay's exchange as well.
#
# Usage: source this file after GOOGLE_VERTEX_PROJECT/GOOGLE_VERTEX_LOCATION
# are set and the OpenCode config directory exists, then call
# opencode_relay_config. It does nothing when the job is not relay-routed.

opencode_relay_config() {
  [ -n "${ANTHROPIC_VERTEX_BASE_URL:-}" ] || return 0
  local config="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/opencode.json"
  mkdir -p "$(dirname "$config")"
  OPENCODE_CONFIG_PATH="$config" python3 - <<'PY'
import json, os
path = os.environ["OPENCODE_CONFIG_PATH"]
try:
    with open(path) as f:
        config = json.load(f)
except (FileNotFoundError, ValueError):
    config = {}
base = os.environ["ANTHROPIC_VERTEX_BASE_URL"].rstrip("/")
project = os.environ.get("GOOGLE_VERTEX_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
location = os.environ.get("GOOGLE_VERTEX_LOCATION", "global")
url = f"{base}/projects/{project}/locations/{location}/publishers/anthropic/models"
provider = config.setdefault("provider", {}).setdefault("google-vertex-anthropic", {})
provider.setdefault("options", {})["baseURL"] = url
with open(path, "w") as f:
    json.dump(config, f, indent=2)
print(f"OpenCode: google-vertex-anthropic -> Model Relay ({url})")
PY
}
