#!/usr/bin/env bash
# publish-to-github-local.sh: push this test directory to the github.local
# Breadboard mirror, so markovd can sync it without a push to github.com.
#
# Where it sits: run on the host, from the Breadboard repository root, before
# `markovd-cli projects sync rhaistrat-initiative-tests`. It is the one
# bootstrap step that can't itself be a markovd workflow, because markovd has
# nothing to sync until it has run.
#
# What it does:
#   1. Builds a tree: Breadboard's committed HEAD, with
#      var/demos/rhaistrat-initiative-tests/ replaced by the working copy.
#      It uses a temporary index, so your real index, working tree and other
#      uncommitted work are not touched or included.
#   2. Commits that tree on the local branch $BRANCH, with the branch's
#      previous tip as parent. It does nothing if the tree hasn't changed.
#   3. Pushes the branch to the github.local mirror ($MIRROR_URL). It never
#      force-pushes.
#
# Inputs (environment, all optional):
#   BRANCH             branch name               (default: initiative-tests)
#   MIRROR_REPO        owner/name on github.local (default: admin/breadboard)
#   GITHUB_LOCAL_TOKEN emulator token for the push (default: the emulator's
#                      seeded admin token, as in var/demos/end-to-end/vars.yaml)
#   GITHUB_LOCAL_CA    CA bundle for github.local (default: read from the
#                      live ConfigMap ai-pipeline/internal-ca-cert, as
#                      deploy/scripts/05b-build-agent.sh does; the ignored
#                      deploy/pipeline-agent/internal-ca.crt may be stale)
#
# Output: the pushed commit SHA on stdout. Jobs pass it to scripts as
# breadboard_ref.
#
# Usage: var/demos/rhaistrat-initiative-tests/scripts/publish-to-github-local.sh

set -euo pipefail

BRANCH="${BRANCH:-initiative-tests}"
MIRROR_REPO="${MIRROR_REPO:-admin/breadboard}"
GITHUB_LOCAL_TOKEN="${GITHUB_LOCAL_TOKEN:-ghp_admin_default_token}"
TEST_DIR="var/demos/rhaistrat-initiative-tests"

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
[ -d "$TEST_DIR" ] || { echo "missing $TEST_DIR" >&2; exit 2; }
index="$(mktemp)"
ca_file="$(mktemp)"
trap 'rm -f "$index" "$ca_file"' EXIT
if [ -z "${GITHUB_LOCAL_CA:-}" ]; then
  kubectl get configmap internal-ca-cert -n ai-pipeline \
    -o jsonpath='{.data.ca\.crt}' > "$ca_file"
  GITHUB_LOCAL_CA="$ca_file"
fi

# --- 1. Build the tree in a throwaway index -----------------------------------
export GIT_INDEX_FILE="$index"
git read-tree HEAD
git rm -r -q --cached --ignore-unmatch -- "$TEST_DIR"
git add -- "$TEST_DIR"  # respects .gitignore (keeps __pycache__ and the like out)
tree="$(git write-tree)"
unset GIT_INDEX_FILE

# --- 2. Commit on the branch, only if something changed -----------------------
parent="$(git rev-parse -q --verify "refs/heads/$BRANCH" || true)"
if [ -n "$parent" ] && [ "$(git rev-parse "$parent^{tree}")" = "$tree" ]; then
  commit="$parent"
  echo "no change since $commit" >&2
else
  message="rhaistrat-initiative-tests: publish to github.local

Tree: Breadboard $(git rev-parse --short HEAD) plus the working copy of
$TEST_DIR. Built by $TEST_DIR/scripts/publish-to-github-local.sh.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
  # The first commit starts from Breadboard's HEAD; later ones extend the branch.
  commit="$(git commit-tree "$tree" -p "${parent:-HEAD}" -m "$message")"
  git update-ref "refs/heads/$BRANCH" "$commit" ${parent:+"$parent"}
fi

# --- 3. Push to the mirror (fast-forward only) ---------------------------------
GIT_SSL_CAINFO="$GITHUB_LOCAL_CA" git push -q \
  "https://admin:${GITHUB_LOCAL_TOKEN}@github.local/${MIRROR_REPO}.git" \
  "refs/heads/$BRANCH:refs/heads/$BRANCH"
echo "$commit"
