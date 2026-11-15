#!/bin/bash
# Phase 2 scenario job: run one deterministic scenario (no model) against
# strat-creator's own scripts, inside a dashboard script job.
#
#   scenario-job.sh <scenario id> <strat-creator branch on github.local> [claude|stub]
#
# The optional third argument is for the Phase 3 model scenarios (M1, M2):
# `claude` runs the real agent, `stub` rehearses the same scenario with the
# stub and fixture producer (no model). It is exported as SCENARIO_AGENT;
# Phase 2 scenarios ignore it.
#
# It runs from the github.local mirror clone at the markov run's commit, so
# the scripts/ and vars.yaml beside it are the ones that run published. It:
#   1. clones strat-creator at the branch (pr-100 or pr-100-base: the
#      pristine lane) and prepares its Python environment with uv;
#   2. points every Jira client at the emulator (vars.yaml jira_base) and
#      clears the settings that would write to real services
#      (phase1/remote-urls.md);
#   3. runs scripts/scenarios/run.py <scenario> inside that environment, which
#      seeds Jira, drives strat-creator's scripts and prints PASS, FAIL,
#      EXPECTED-FAIL and info lines, ending with "=== ALL PASS ===" when
#      nothing failed.
# The markov coordinator (workflows/run-scenario.yaml) resets Jira first.

set -uo pipefail

SCENARIO="${1:?scenario id}"
BRANCH="${2:?strat-creator branch}"
export SCENARIO_AGENT="${3:-stub}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${PIPELINE_TMP_DIR:-/tmp}/scenario-$SCENARIO"
rm -rf "$WORK" && mkdir -p "$WORK"

read -r GITHUB_BASE ORG JIRA_BASE_VAR JIRA_USER_VAR JIRA_TOKEN_VAR < <(python3 -c '
import sys, yaml
v = yaml.safe_load(open(sys.argv[1]))
print(v["github_base"], v["github_org"], v["jira_base"], v["jira_user"], v["jira_token"])
' "$HERE/vars.yaml") || { echo "FAIL  cannot read $HERE/vars.yaml"; exit 1; }

echo "=== scenario $SCENARIO on strat-creator $BRANCH ==="
CLONE="$WORK/strat-creator"
if ! git clone -q --branch "$BRANCH" "$GITHUB_BASE/$ORG/strat-creator.git" "$CLONE"; then
  echo "FAIL  clone strat-creator $BRANCH"; echo "=== FAILURES ==="; exit 1
fi
echo "info  strat-creator $BRANCH at $(git -C "$CLONE" rev-parse HEAD)"

# Jira: only the emulator, at its own BASE_URL (attachment URLs are built
# from it). Real-service writers stay off (phase1/remote-urls.md).
export JIRA_SERVER="$JIRA_BASE_VAR" JIRA_BASE="$JIRA_BASE_VAR" JIRA_USER="$JIRA_USER_VAR" JIRA_TOKEN="$JIRA_TOKEN_VAR"
unset RESULTS_REPO_URL RESULTS_PUSH_TOKEN ORG_PULSE_URL ORG_PULSE_API_TOKEN
export SCENARIO_CLONE="$CLONE" SCENARIO_WORK="$WORK" SCENARIO_BRANCH="$BRANCH"

if ! (cd "$CLONE" && uv sync -q --frozen) > "$WORK/uv-sync.log" 2>&1; then
  echo "FAIL  uv sync in strat-creator: $(tail -c 300 "$WORK/uv-sync.log")"; echo "=== FAILURES ==="; exit 1
fi
cd "$CLONE" && exec uv run --frozen python "$HERE/scripts/scenarios/run.py" "$SCENARIO"
