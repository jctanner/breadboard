#!/usr/bin/env bash
set -Eeuo pipefail
: "${MODEL_RELAY_API_KEY:?}"
if [[ "${STRATEGY_MODE:-single-rfe}" == single-rfe ]]; then : "${RFE_KEY:?}"; fi
export BATCH_SIZE="${BATCH_SIZE:-}" BATCH_OFFSET="${BATCH_OFFSET:-}" BATCH_EXPECTED_KEYS="${BATCH_EXPECTED_KEYS:-}"
# Flags match the pinned harness and outrank ambient CI model overrides.
unset FULLSEND_MODEL FULLSEND_FALLBACK_MODELS ANTHROPIC_MODEL
export STRAT_CREATOR_ROOT="$CI_PROJECT_DIR/target"
export FULLSEND_BUILD_DIR="$CI_PROJECT_DIR/fullsend-build"
export FULLSEND_CI_ARTIFACTS_DIR="$CI_PROJECT_DIR/fullsend-ci-artifacts"
# Models go through Model Relay only: no Google credential or Vertex settings.
unset VERTEX_CREDENTIALS_JSON GOOGLE_APPLICATION_CREDENTIALS
unset CLAUDE_CODE_USE_VERTEX ANTHROPIC_VERTEX_PROJECT_ID ANTHROPIC_VERTEX_BASE_URL CLOUD_ML_REGION
agent=strategy
if [[ "${STRATEGY_MODE:-single-rfe}" == batch-discover ]]; then agent=batch-discover; fi

# Point every harness at Model Relay; the key reaches the sandbox through
# Fullsend's expansion of MODEL_RELAY_API_KEY, as JIRA_TOKEN does.
python3 -c 'import yaml' 2>/dev/null || python3 -m pip install --quiet --disable-pip-version-check pyyaml==6.0.3
python3 "$CI_PROJECT_DIR/ci-scripts/fullsend-relay-harness.py" "$STRAT_CREATOR_ROOT/.fullsend"
bash "$STRAT_CREATOR_ROOT/.fullsend/scripts/ci/with-openshell.sh" -- \
  fullsend run "$agent" --model claude-opus-4-6 --fullsend-dir "$STRAT_CREATOR_ROOT/.fullsend" \
  --target-repo "$STRAT_CREATOR_ROOT" --output-dir "$CI_PROJECT_DIR/fullsend-run-output" \
  2>&1 | python3 -u "$CI_PROJECT_DIR/ci-scripts/fullsend-redact.py" --stream
