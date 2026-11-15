#!/bin/bash
# Phase 0.5 check, run inside a dashboard script job: is this job's Vertex
# traffic really going to its own relay project?
#
# Submitted with the job API's relay_project / relay_workload_key and image
# arguments, as a repo script from the github.local mirror. It checks the
# job's environment and credential files, then makes one small claude call.
# The caller confirms in the relay's telemetry that the call was recorded
# under the expected project (the pod cannot read telemetry).
#
#   relay-job-check.sh <expected relay project> <expected MLflow experiment>
#
# The second argument is what MLFLOW_EXPERIMENT_NAME must be: the job passes a
# different value as the mlflow_experiment argument and this one in
# extra_env, so the check shows which one wins in the pod.
#
# Exit 0 when every check passes. Prints no key or token.

set -uo pipefail

PROJECT="${1:?expected relay project}"
EXPECTED_EXPERIMENT="${2:?expected MLflow experiment}"
FAILED=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; FAILED=1; }
check() {  # check <description> <command...>
  local desc="$1"; shift
  if "$@" >/dev/null 2>&1; then pass "$desc"; else fail "$desc"; fi
}

CRED="$HOME/.config/relay-adc/credentials.json"
MOUNTED="/home/pipelineagent/.config/gcloud/credentials.json"

echo "=== relay-job-check: project $PROJECT ==="
echo "claude: $(claude --version 2>&1 | head -1)"

# --- Credential: the job's own, not the Deployment-mounted Secret ---------
check "GOOGLE_APPLICATION_CREDENTIALS is the job's own credential" \
  bash -c "[ \"\${GOOGLE_APPLICATION_CREDENTIALS:-}\" = '$CRED' ]"
check "the job's credential names $PROJECT in its audience" \
  python3 -c "import json,sys; a=json.load(open('$CRED'))['audience']; sys.exit(0 if '/workloadIdentityPools/$PROJECT/' in a else 1)"
check "the job's credential and key files are mode 0600" \
  bash -c "[ \"\$(stat -c %a '$CRED')\" = 600 ] && [ \"\$(stat -c %a '$HOME/.config/relay-adc/workload-key')\" = 600 ]"
check "the workload key is not in the environment" \
  bash -c '[ -z "${PIPELINE_RELAY_WORKLOAD_KEY:-}" ]'
if [ -f "$MOUNTED" ]; then
  echo "info  the Deployment's credential is still mounted at $MOUNTED (expected; unused)"
fi

# --- Project variables -------------------------------------------------------
check "GOOGLE_CLOUD_PROJECT is $PROJECT" bash -c "[ \"\${GOOGLE_CLOUD_PROJECT:-}\" = '$PROJECT' ]"
check "ANTHROPIC_VERTEX_PROJECT_ID is $PROJECT" bash -c "[ \"\${ANTHROPIC_VERTEX_PROJECT_ID:-}\" = '$PROJECT' ]"
check "Claude settings use $PROJECT" \
  python3 -c "import json,os,sys; s=json.load(open(os.path.expanduser('~/.claude/settings.json'))); sys.exit(0 if s.get('vertexProjectId')=='$PROJECT' else 1)"
check "ANTHROPIC_VERTEX_BASE_URL points at Model Relay" \
  bash -c '[[ "${ANTHROPIC_VERTEX_BASE_URL:-}" == *model-relay* ]]'

# --- extra_env precedence -----------------------------------------------------
echo "info  MLFLOW_EXPERIMENT_NAME=${MLFLOW_EXPERIMENT_NAME:-unset}"
check "extra_env wins over the dashboard's own variable" \
  bash -c "[ \"\${MLFLOW_EXPERIMENT_NAME:-}\" = '$EXPECTED_EXPERIMENT' ]"

# --- One small model call through the relay ----------------------------------
echo "--- claude -p (one turn, a few tokens) ---"
reply=$(timeout 180 claude -p "Reply with exactly: relay-ok" --max-turns 1 2>&1)
status=$?
echo "exit=$status reply=$(printf '%s' "$reply" | head -c 200)"
if [ "$status" -eq 0 ] && [[ "$reply" == *relay-ok* ]]; then
  pass "claude call through the relay succeeded"
else
  fail "claude call through the relay succeeded"
fi

echo "=== $( [ $FAILED -eq 0 ] && echo ALL PASS || echo FAILURES ) ==="
exit $FAILED
