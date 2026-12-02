#!/bin/bash
# Create the stack's Kubernetes secrets. Breadboard is self-contained: there
# is no settings file. Models go through Model Relay (its keys come from
# relay-clients.py) and Jira is the in-cluster emulator.

set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-/vagrant}"

echo "==> Creating secrets..."


# markovd's JWT signing secret and the token Markov runner pods send with their
# callbacks. markovd generates random ones when they're unset, so a markovd
# restart logged everyone out and made it reject (401) the callbacks of every
# run already in flight. Keep them stable: an exported value, else the one
# already in the cluster, else a new random one.
existing_secret_value() {
  kubectl get secret pipeline-secrets -n ai-pipeline -o jsonpath="{.data.$1}" 2>/dev/null | base64 -d 2>/dev/null || true
}
MARKOVD_JWT_SECRET="${MARKOVD_JWT_SECRET:-$(existing_secret_value MARKOVD_JWT_SECRET)}"
MARKOVD_JWT_SECRET="${MARKOVD_JWT_SECRET:-$(openssl rand -hex 32)}"
MARKOVD_CALLBACK_TOKEN="${MARKOVD_CALLBACK_TOKEN:-$(existing_secret_value MARKOVD_CALLBACK_TOKEN)}"
MARKOVD_CALLBACK_TOKEN="${MARKOVD_CALLBACK_TOKEN:-$(openssl rand -hex 32)}"

# Create the main pipeline secrets. In the cluster every model call goes
# through Model Relay's Vertex interface with the relay project, and Jira is
# the in-cluster emulator with its built-in credentials.
kubectl create secret generic pipeline-secrets \
  -n ai-pipeline \
  --from-literal=CLAUDE_CODE_USE_VERTEX=1 \
  --from-literal=CLOUD_ML_REGION=global \
  --from-literal=ANTHROPIC_VERTEX_PROJECT_ID="${PIPELINE_MODEL_RELAY_PROJECT:-breadboard}" \
  --from-literal=JIRA_SERVER=https://jira-emulator.ai-pipeline.svc.cluster.local \
  --from-literal=JIRA_USER=admin \
  --from-literal=JIRA_TOKEN=jira-emulator-default-token \
  --from-literal=ATLASSIAN_MCP_URL=http://jira-emulator.ai-pipeline.svc.cluster.local:8081/sse \
  --from-literal=MARKOVD_JWT_SECRET="${MARKOVD_JWT_SECRET}" \
  --from-literal=MARKOVD_CALLBACK_TOKEN="${MARKOVD_CALLBACK_TOKEN}" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "✓ Created pipeline-secrets"

# Create a placeholder GitHub token for the emulator
# This should be replaced with actual token from the emulator once it's running
kubectl create secret generic github-token \
  -n ai-pipeline \
  --from-literal=token="ghe_PLACEHOLDER_REPLACE_AFTER_EMULATOR_SETUP" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "✓ Created github-token (placeholder - update after emulator setup)"

echo ""
echo "==> Secrets created successfully!"
kubectl get secrets -n ai-pipeline
