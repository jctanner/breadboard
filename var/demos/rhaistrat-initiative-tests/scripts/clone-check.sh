#!/bin/bash
# Phase 1.6 check, run inside a dashboard script job: can a job reach the code
# under test on github.local, and the Jira emulator, and do the unit tests
# pass there?
#
# For every branch in vars.yaml's sources table, it clones the repo
# from github.local and checks the branch's commit: an unpatched branch must
# be its pinned commit; a patched branch must sit directly on its pin with a
# "Test patch:" commit. Then it checks jira.local answers, and runs:
#   - strat-creator's unit suite (its `make test-unit` set) at pr-100;
#   - epic-creator's suite at pr-40 and at the RHAISTRAT patch branch.
# No model call, no Jira write.
#
#   clone-check.sh
#
# It runs from the github.local mirror clone at the markov run's own commit,
# so the vars.yaml beside it is the one that run imported from.
#
# Exit 0 when every check passes. The job's credentials come from its own
# environment (job setup); nothing here prints a token.

set -uo pipefail

VARS="$(cd "$(dirname "$0")/.." && pwd)/vars.yaml"
read -r GITHUB_BASE ORG < <(python3 -c '
import sys, yaml
v = yaml.safe_load(open(sys.argv[1]))
print(v["github_base"], v["github_org"])
' "$VARS") || { echo "FAIL  cannot read $VARS"; exit 1; }
WORK="${PIPELINE_TMP_DIR:-/tmp}/clone-check"
FAILED=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; FAILED=1; }

rm -rf "$WORK" && mkdir -p "$WORK"
echo "=== clone-check: $ORG on $GITHUB_BASE ==="

# --- Clones and commits -------------------------------------------------------
# One line per branch: repo, branch, pinned commit, number of patches.
python3 -c '
import sys, yaml
for repo in yaml.safe_load(open(sys.argv[1]))["sources"]:
    for ref in repo["refs"]:
        print(repo["name"], ref["branch"], ref["sha"], len(ref.get("patches") or []))
' "$VARS" > "$WORK/refs.txt" || { echo "FAIL  sources unreadable in $VARS"; exit 1; }

while read -r repo branch pin patches; do
  dir="$WORK/$repo/${branch//\//_}"
  if ! git clone -q --branch "$branch" "$GITHUB_BASE/$ORG/$repo.git" "$dir" 2>"$WORK/clone.err"; then
    fail "$repo $branch: clone failed: $(head -c 200 "$WORK/clone.err")"
    continue
  fi
  head=$(git -C "$dir" rev-parse HEAD)
  if [ "$patches" = 0 ]; then
    [ "$head" = "$pin" ] && pass "$repo $branch is $pin" || fail "$repo $branch is $head, not $pin"
  else
    parent=$(git -C "$dir" rev-parse HEAD^ 2>/dev/null)
    subject=$(git -C "$dir" log -1 --format=%s)
    if [ "$parent" = "$pin" ] && [[ "$subject" == "Test patch:"* ]]; then
      pass "$repo $branch is one test patch on $pin (${head:0:12}: $subject)"
    else
      fail "$repo $branch: ${head:0:12} (parent ${parent:0:12}, '$subject') is not one test patch on $pin"
    fi
  fi
done < "$WORK/refs.txt"

# --- Jira emulator -------------------------------------------------------------
if curl -fsS --max-time 10 "${JIRA_SERVER:-https://jira.local}/rest/api/2/serverInfo" >/dev/null 2>&1; then
  pass "Jira emulator answers at ${JIRA_SERVER:-https://jira.local}"
else
  fail "Jira emulator unreachable at ${JIRA_SERVER:-https://jira.local}"
fi

# --- Unit tests ----------------------------------------------------------------
run_tests() {  # run_tests <description> <dir> <command...>
  local desc="$1" dir="$2"; shift 2
  [ -d "$dir" ] || { fail "$desc: no clone"; return; }
  echo "--- $desc ---"
  local log="$WORK/$(echo "$desc" | tr ' /' '__').log"
  ( cd "$dir" && "$@" ) > "$log" 2>&1
  local status=$?
  tail -n 3 "$log"
  [ $status -eq 0 ] && pass "$desc" || fail "$desc (exit $status; log $log)"
}

run_tests "strat-creator pr-100 unit tests" "$WORK/strat-creator/pr-100" \
  uv run pytest tests/ -q --tb=line -p no:cacheprovider --ignore=tests/test_strat_pipeline_workflow.py
# PR #40's four packaging-test failures are finding P-23 (its fixtures copy a
# fixed script list without the new modules; they pass on main). They are
# deselected by name, so any other failure still fails this check.
# epic-creator has no pytest config of its own, so pytest would take the
# nearest parent pyproject.toml (the image's /app, Breadboard) as rootdir and
# config: node ids would not match the deselects, and Breadboard's settings
# would apply. --rootdir=. -c /dev/null runs it as its own repo.
P23=(
  "tests/test_fullsend_package.py::test_sandbox_bootstrap_reuses_prepared_inputs"
  "tests/test_fullsend_package.py::test_project_compact_hook_activation[epic-creator-False-True]"
  "tests/test_fullsend_package.py::test_project_compact_hook_activation[epic-creator-True-True]"
  "tests/test_fullsend_package.py::test_project_hook_does_not_duplicate_plugin_hook"
)
DESELECT=()
for t in "${P23[@]}"; do DESELECT+=(--deselect "$t"); done
echo "info  epic-creator: deselecting ${#P23[@]} known P-23 failures"
for branch in pr-40 test/initiative/pr-40/initiatives-in-rhaistrat; do
  run_tests "epic-creator $branch unit tests" "$WORK/epic-creator/${branch//\//_}" \
    uv run --no-project --with-requirements requirements-dev.txt python -m pytest tests -q --tb=line -p no:cacheprovider \
      --rootdir=. -c /dev/null "${DESELECT[@]}"
done

echo "=== $( [ $FAILED -eq 0 ] && echo ALL PASS || echo FAILURES ) ==="
exit $FAILED
