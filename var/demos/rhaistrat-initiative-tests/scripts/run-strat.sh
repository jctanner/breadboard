#!/usr/bin/env bash
# run-strat.sh: run strat-creator PR #100's strat-single or strat-batch
# harness the way `fullsend run` (Fullsend v0.47.1) and its CI wrapper
# (.fullsend/ci/run-fullsend.sh) do, minus the OpenShell sandbox.
#
#   run-strat.sh strat-single|strat-batch
#
# Where it sits: started by the Phase 2 scenarios R1 and R2
# (scripts/scenarios/r1.py, r2.py) inside a dashboard script job, with a stub
# `claude`, and later by Phase 3 with the real one. The specification is
# phase0/runner-contract.md: section 1 (the stages), 4.2-4.4 (this script's
# inputs, layout and ordered steps). Each step below names its contract step.
#
# Inputs (environment; contract 4.2):
#   STRAT_CREATOR_REPO   https://github.local/... mirror of strat-creator (required)
#   STRAT_CREATOR_REF    40-character commit to run (required)
#   STRAT_TYPE           empty for rfe-strategy, or initiative-strategy
#   RFE_KEY              the input ticket (strat-single)
#   BATCH_SIZE, BATCH_OFFSET, BATCH_EXPECTED_KEYS, CONFIG_FILE, RFE_FILTER   (strat-batch)
#   STRAT_DRY_RUN        0 live, 1 dry run (default 1, as run-fullsend.sh)
#   STRAT_ARCHITECTURE_CONTEXT_PATH   the pinned architecture snapshot (required)
#   STRAT_RUN_ID         run and lock owner (default $PIPELINE_JOB_NAME)
#   STRAT_PREVIOUS_PROGRESS           default empty
#   STRAT_CLAUDE_BIN     the claude to run (default `claude`; R1/R2: the stub)
#   STRAT_CLAUDE_SETTINGS  optional settings file passed as `--settings` to
#                        claude: the test's rendezvous hook (M3a/M3b). Fullsend
#                        passes its own security hooks.json there; this
#                        wrapper passes only what a test asks for.
#   STRAT_PUBLISH_DIR    default $W/publish (R2e points it at a regular file)
#   STRAT_OUTPUT_DIR     where the run's record is copied (default
#                        $FULLSEND_OUTPUT_DIR/<run id>, i.e. the job artifacts)
#   JIRA_SERVER, JIRA_USER, JIRA_TOKEN   the Jira *emulator* only (refused otherwise)
#   RESULTS_REPO_URL, RESULTS_PUSH_TOKEN, RESULTS_GIT_USER, ORG_PULSE_URL,
#   ORG_PULSE_API_TOKEN  normally empty; a results URL must be github.local or
#                        gitlab.local and ORG_PULSE_URL must be empty
#                        (phase1/remote-urls.md: never a real service)
#   GOOGLE_APPLICATION_CREDENTIALS, ANTHROPIC_VERTEX_PROJECT_ID, CLOUD_ML_REGION,
#   GOOGLE_CLOUD_PROJECT, ANTHROPIC_VERTEX_BASE_URL   Vertex / relay settings
#   PIPELINE_TMP_DIR     from scripts/run_script.sh (the job's tmp)
#
# Layout (contract 4.3), W=$PIPELINE_TMP_DIR/run-strat/$STRAT_RUN_ID:
#   $W/target/                trusted clone at STRAT_CREATOR_REF (TARGET_REPO_DIR)
#   $W/state/                 STRAT_STATE_DIR, host only (run.json, lock record, recovery/)
#   $W/publish/               STRAT_PUBLISH_DIR (post-script handoff/, bundle/, results/)
#   $W/runtime/               the --fullsend-dir copy of .fullsend/; scripts run from here
#   $W/runs/<run>/            runDir: prescript-*.out, prescript.log, post.log
#   $W/runs/<run>/iteration-1/  output/ (agent output), output.jsonl, claude-stderr.log,
#                             claude-debug.log, validation.txt, validation-feedback.txt,
#                             validation-sweep.txt
#   $W/sandbox/               the sandbox analogue: workspace/{target,output,bin,.env,
#                             .env.d,.fullsend}, claude-config/, tmp/; deleted after
#                             validation, as Fullsend deletes the sandbox before post
#   $W/download/target/       hostRepositoryDownloadDir analogue (validation, post REPO_DIR)
#
# Writes: Jira through strat-creator's own pre-, validation and post-scripts
# and lock release (live mode only), and whatever the agent writes; nothing else.
# Output: the record in $STRAT_OUTPUT_DIR (host-state/, iteration-1/ with the
# agent's transcripts in agent-transcripts/, download/,
# publish/, target-artifacts/, exit-status.json, run-summary.json) and a last
# stdout line "run-strat: summary {...}".
#
# Exit status (contract 4.4 step 12-13, as `fullsend run` then run-fullsend.sh):
#   2  bad arguments or inputs (before anything runs)
#   0  success, or a pre-script skip (exit 78 or skipped=true)
#   1  preflight, environment reference, pre-script, validation or post-script
#      failure, or a transcript error
#   otherwise the release status when the run itself succeeded.
#
# Deviations from Fullsend, each deliberate (contract 4.4 and 6):
#   - no OpenShell sandbox, network policy, mint token, security hooks
#     (--settings hooks.json), plugin marketplace registration or redaction;
#     the agent's isolation is a clean environment only (env -i);
#   - ANTHROPIC_VERTEX_BASE_URL and GOOGLE_CLOUD_PROJECT are kept for the
#     Model Relay, and the relay, telemetry and CA variables are passed to the
#     agent;
#   - the credentials file is copied to $W/sandbox/tmp/.gcp-credentials.json
#     (not the shared pod's /tmp), and GOOGLE_APPLICATION_CREDENTIALS is
#     rewritten to it in the agent's .env after the .env.d files are sourced;
#   - the agent's HOME is $W/sandbox, the analogue of /sandbox;
#   - the agent's python3 is the job's (the strat-creator uv environment on
#     PATH), not the sandbox image's;
#   - with no lock release script in $W/state/strat-creator (the clone was
#     never made), release is skipped with status 0, as run-fullsend.sh does
#     (`[[ -f "$release" ]]`); only a clone at the wrong commit gives 1.

set +x
set -Euo pipefail
umask 077

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HELPER=(python3 "$HERE/strat_harness.py")
log() { echo "run-strat: $*"; }
die2() { echo "run-strat: ERROR: $*" >&2; exit 2; }

# --- 4.4 step 1: arguments --------------------------------------------------------
AGENT="${1:-}"
case "$AGENT" in
  strat-single) STRAT_MODE=single ;;
  strat-batch) STRAT_MODE=batch ;;
  *) echo 'Expected strat-single or strat-batch' >&2; exit 2 ;;
esac
[[ $# -eq 1 ]] || die2 "one argument expected"

# --- 4.4 step 2: defaults, as run-fullsend.sh:16-49 ------------------------------------
export STRAT_MODE
export STRAT_TYPE="${STRAT_TYPE:-}" CONFIG_FILE="${CONFIG_FILE:-}" RFE_FILTER="${RFE_FILTER:-}"
export STRAT_DRY_RUN="${STRAT_DRY_RUN:-1}"
export BATCH_SIZE="${BATCH_SIZE:-10}" BATCH_OFFSET="${BATCH_OFFSET:-0}"
export BATCH_EXPECTED_KEYS="${BATCH_EXPECTED_KEYS:-}" STRAT_PREVIOUS_PROGRESS="${STRAT_PREVIOUS_PROGRESS:-}"
export STRAT_RUN_ID="${STRAT_RUN_ID:-${PIPELINE_JOB_NAME:-}}"
export RESULTS_REPO_URL="${RESULTS_REPO_URL:-}" RESULTS_PUSH_TOKEN="${RESULTS_PUSH_TOKEN:-}"
export RESULTS_GIT_USER="${RESULTS_GIT_USER:-oauth2}"
export ORG_PULSE_URL="${ORG_PULSE_URL:-}" ORG_PULSE_API_TOKEN="${ORG_PULSE_API_TOKEN:-}"
export ANTHROPIC_VERTEX_PROJECT_ID="${ANTHROPIC_VERTEX_PROJECT_ID:-}"
export GOOGLE_CLOUD_PROJECT="${GOOGLE_CLOUD_PROJECT:-$ANTHROPIC_VERTEX_PROJECT_ID}"
export CLOUD_ML_REGION="${CLOUD_ML_REGION:-global}"
# The production path uses Vertex ADC (run-fullsend.sh:93-95). Deviation: the
# relay's ANTHROPIC_VERTEX_BASE_URL and GOOGLE_CLOUD_PROJECT are kept.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_BASE_URL
unset FULLSEND_MODEL FULLSEND_FALLBACK_MODELS FULLSEND_RUNTIME
export CLAUDE_CODE_USE_VERTEX=1 DISABLE_AUTOUPDATER=1

# Input checks (exit 2, nothing has run yet).
[[ "$STRAT_RUN_ID" =~ ^[A-Za-z0-9._-]{1,100}$ ]] || die2 "STRAT_RUN_ID must match ^[A-Za-z0-9._-]{1,100}\$"
[[ "${STRAT_CREATOR_REPO:-}" =~ ^https://github\.local/ ]] || die2 "STRAT_CREATOR_REPO must be a https://github.local/ mirror"
[[ "${STRAT_CREATOR_REF:-}" =~ ^[0-9a-f]{40}$ ]] || die2 "STRAT_CREATOR_REF must be a 40-character commit"
[[ -d "${STRAT_ARCHITECTURE_CONTEXT_PATH:-}" ]] || die2 "STRAT_ARCHITECTURE_CONTEXT_PATH must name the snapshot directory"
[[ -n "${PIPELINE_TMP_DIR:-}" ]] || die2 "PIPELINE_TMP_DIR is not set (run from a dashboard script job)"
: "${JIRA_SERVER:?}" "${JIRA_USER:?}" "${JIRA_TOKEN:?}"
case "$(python3 -c 'import sys, urllib.parse; print(urllib.parse.urlsplit(sys.argv[1]).hostname or "")' "$JIRA_SERVER")" in
  jira.local|jira-emulator|jira-emulator.ai-pipeline.svc.cluster.local) ;;
  *) die2 "JIRA_SERVER must be the Jira emulator, got $JIRA_SERVER" ;;
esac
[[ -z "$RESULTS_REPO_URL" || "$RESULTS_REPO_URL" =~ ^https://(github|gitlab)\.local/ ]] \
  || die2 "RESULTS_REPO_URL must be empty or a github.local/gitlab.local repository"
[[ -z "$ORG_PULSE_URL" ]] || die2 "ORG_PULSE_URL must be empty (no Org Pulse writes from tests)"
[[ -f "${GOOGLE_APPLICATION_CREDENTIALS:-}" ]] \
  || die2 "GOOGLE_APPLICATION_CREDENTIALS must name a file (run-fullsend.sh:85 requires it)"
CLAUDE_BIN="$(command -v "${STRAT_CLAUDE_BIN:-claude}" || true)"  # pinned, as FULLSEND_CLAUDE_BIN
[[ -n "$CLAUDE_BIN" ]] || die2 "claude binary not found: ${STRAT_CLAUDE_BIN:-claude}"

W="$PIPELINE_TMP_DIR/run-strat/$STRAT_RUN_ID"
# As run-fullsend.sh:37: an existing prepared run is preserved, never reused.
[[ ! -e "$W" ]] || { echo "run-strat: $W exists: preserve the existing prepared run before retrying" >&2; exit 1; }
mkdir -p "$W"
export TARGET_REPO_DIR="$W/target" STRAT_STATE_DIR="$W/state"
export STRAT_PUBLISH_DIR="${STRAT_PUBLISH_DIR:-$W/publish}"
RUNTIME="$W/runtime"
SBX="$W/sandbox"
DOWNLOAD="$W/download/target"
SLUG=opendatahub-io-strat-creator
RUN_NAME="fs-$SLUG-$(printf %s "$STRAT_RUN_ID" | sha256sum | cut -c1-8)"  # sandboxName analogue
RUN_DIR="$W/runs/$RUN_NAME"
IT="$RUN_DIR/iteration-1"
OUT="${STRAT_OUTPUT_DIR:-${FULLSEND_OUTPUT_DIR:-$W/output}/$STRAT_RUN_ID}"
HARNESS="$RUNTIME/$AGENT/$AGENT.yaml"
mkdir -p "$STRAT_STATE_DIR" "$IT/output" "$OUT"

# Every stage's status; "" means the stage did not run.
env_rc="" preflight_rc="" pre_rc="" pre_skipped=false pre_reason="" claude_rc="" timed_out=false
validate_rc="" sweep_rc="" transcript_error=false post_rc="" release_rc="" run_exit=1

# --- 4.4 step 13: cleanup, always (run-fullsend.sh:51-83) -------------------------------
cleanup() {
  local rc=$?
  trap - EXIT HUP INT TERM
  set +e
  # A signal or unexpected exit before the run status was decided is a failure.
  [[ "$rc" != 0 ]] && run_exit=$rc
  local clone="$STRAT_STATE_DIR/strat-creator"
  local release="$clone/.fullsend/shared/release-locks.sh"
  release_rc=0
  if [[ -f "$release" ]]; then
    if [[ "$(git -C "$clone" rev-parse HEAD 2>/dev/null)" == "$STRAT_CREATOR_REF" ]]; then
      # release-locks.sh uses only its first argument; run-fullsend.sh passes two.
      bash "$release" "$STRAT_STATE_DIR" "$TARGET_REPO_DIR" 2>&1
      release_rc=${PIPESTATUS[0]}
    else
      echo 'Unverified host clone: reconcile owned claims before manual cleanup' >&2
      release_rc=1
    fi
  else
    log "no host clone at $clone; nothing to release"
  fi
  mkdir -p "$OUT/host-state"
  for item in run.json owned-rfe-ids.txt owned-rfe-ids.txt.owner.json owned-rfe-ids.txt.released recovery; do
    [[ ! -e "$STRAT_STATE_DIR/$item" ]] || cp -R "$STRAT_STATE_DIR/$item" "$OUT/host-state/"
  done
  [[ ! -d "$RUN_DIR" ]] || cp -R "$RUN_DIR" "$OUT/run-dir"
  for dir in tmp artifacts; do
    [[ ! -d "$DOWNLOAD/$dir" ]] || { mkdir -p "$OUT/download"; cp -R "$DOWNLOAD/$dir" "$OUT/download/"; }
  done
  [[ ! -d "$STRAT_PUBLISH_DIR" ]] || cp -R "$STRAT_PUBLISH_DIR" "$OUT/publish"
  [[ ! -d "$TARGET_REPO_DIR/artifacts" ]] || cp -R "$TARGET_REPO_DIR/artifacts" "$OUT/target-artifacts"
  printf '{"run_exit":%s,"release_exit":%s}\n' "$run_exit" "$release_rc" >"$OUT/exit-status.json"
  local final=$run_exit
  [[ "$final" != 0 ]] || final=$release_rc
  "${HELPER[@]}" json run_id="$STRAT_RUN_ID" agent="$AGENT" type="$STRAT_TYPE" work_dir="$W" run_dir="$RUN_DIR" \
    output_dir="$OUT" env_rc="$env_rc" preflight_rc="$preflight_rc" pre_rc="$pre_rc" pre_skipped="$pre_skipped" \
    pre_reason="$pre_reason" claude_rc="$claude_rc" claude_timed_out="$timed_out" validate_rc="$validate_rc" \
    sweep_rc="$sweep_rc" transcript_error="$transcript_error" post_rc="$post_rc" release_rc="$release_rc" \
    run_exit="$run_exit" exit="$final" >"$OUT/run-summary.json"
  log "summary $(cat "$OUT/run-summary.json")"
  exit "$final"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

# The child script environment (childScriptEnv, run.go:5119-5142): the host
# environment without JIRA_TOKEN/JIRA_USER_EMAIL, then env.runner (which puts
# JIRA_TOKEN back), then PYTHONDONTWRITEBYTECODE=1.
child() { env -u JIRA_TOKEN -u JIRA_USER_EMAIL "${RUNNER_ENV[@]}" PYTHONDONTWRITEBYTECODE=1 "$@"; }

# --- 4.4 step 3: the trusted clone and the runtime copy ---------------------------------
log "cloning $STRAT_CREATOR_REPO at $STRAT_CREATOR_REF"
git init -q "$TARGET_REPO_DIR" \
  && git -C "$TARGET_REPO_DIR" fetch -q --depth 1 "$STRAT_CREATOR_REPO" "$STRAT_CREATOR_REF" \
  && git -C "$TARGET_REPO_DIR" -c advice.detachedHead=false checkout -q FETCH_HEAD \
  || { log "FAIL: clone of $STRAT_CREATOR_REPO at $STRAT_CREATOR_REF"; exit 1; }
[[ "$(git -C "$TARGET_REPO_DIR" rev-parse HEAD)" == "$STRAT_CREATOR_REF" ]] \
  || { log "FAIL: target clone is not at $STRAT_CREATOR_REF"; exit 1; }
"${HELPER[@]}" copy-runtime "$TARGET_REPO_DIR/.fullsend" "$RUNTIME" || exit 1
[[ -f "$HARNESS" ]] || { log "FAIL: no harness $HARNESS"; exit 1; }

# --- 4.4 step 4: environment references, then expand env.runner -------------------------
"${HELPER[@]}" check-env "$HARNESS"
env_rc=$?
[[ "$env_rc" == 0 ]] || { log "FAIL: harness environment references are unset"; exit 1; }
RUNNER_ENV=()
mapfile -d '' RUNNER_ENV < <("${HELPER[@]}" runner-env "$HARNESS")
PREFLIGHT="$("${HELPER[@]}" get "$HARNESS" validation_loop.preflight_check)"
TIMEOUT_MIN="$("${HELPER[@]}" get "$HARNESS" timeout_minutes)"
ROLE="$("${HELPER[@]}" get "$HARNESS" role)"
SCHEMA="$RUNTIME/$("${HELPER[@]}" get "$HARNESS" validation_loop.schema)"

# --- 4.4 step 5: preflight, before any pre-script or lock (run.go:1312-1328) -------------
if [[ -n "$PREFLIGHT" ]]; then
  log "preflight: $PREFLIGHT"
  child sh -c "$PREFLIGHT"
  preflight_rc=$?
  [[ "$preflight_rc" == 0 ]] || { log "FAIL: preflight check exited $preflight_rc"; exit 1; }
fi

# --- 4.4 step 6: the pre-script on the host ---------------------------------------------
PRE_OUT="$(mktemp "$RUN_DIR/prescript-XXXXXX.out")"
log "pre-script"
child TARGET_REPO_DIR="$TARGET_REPO_DIR" FULLSEND_PRESCRIPT_OUTPUT="$PRE_OUT" \
  bash "$RUNTIME/shared/pre-strategy.sh" 2>&1 | tee "$RUN_DIR/prescript.log"
pre_rc=${PIPESTATUS[0]}
if [[ "$pre_rc" == 78 ]]; then
  # Exit 78 wins over the file; the reason is the file's, else stdout's last line.
  pre_skipped=true
  pre_reason="$("${HELPER[@]}" prescript "$PRE_OUT" 2>/dev/null | cut -f2)"
  [[ -n "$pre_reason" ]] || pre_reason="$(tail -n 1 "$RUN_DIR/prescript.log")"
elif [[ "$pre_rc" == 0 ]]; then
  if ! parsed="$("${HELPER[@]}" prescript "$PRE_OUT")"; then
    log "FAIL: malformed pre-script output file"; exit 1
  fi
  [[ "${parsed%%$'\t'*}" == 1 ]] && { pre_skipped=true; pre_reason="${parsed#*$'\t'}"; }
else
  log "FAIL: pre-script exited $pre_rc"; exit 1
fi
if [[ "$pre_skipped" == true ]]; then
  # No sandbox, agent, validation or post-script; `fullsend run` exits 0 (run.go:1836-1848).
  log "pre-script skipped the run: $pre_reason"
  run_exit=0
  exit 0
fi

# --- 4.4 step 7: stage the sandbox analogue ---------------------------------------------
WS="$SBX/workspace"
mkdir -p "$WS/target" "$WS/output" "$WS/bin" "$WS/.env.d" "$WS/.security" "$WS/.fullsend" \
  "$SBX/claude-config/agents" "$SBX/claude-config/plugins" "$SBX/tmp"
# The repository as uploaded after the pre-script (run.go:2085-2091), with its tmp/strat-input.json.
cp -a "$TARGET_REPO_DIR/." "$WS/target/"
printf '.agentready/\n.fullsend-workspace/\n' >>"$WS/target/.git/info/exclude"
# host_files: a /sandbox/... destination maps to $SBX/..., /tmp/... to $SBX/tmp/...
mapfile -d '' HOST_FILES < <("${HELPER[@]}" host-files "$HARNESS" "$RUNTIME")
for ((i = 0; i < ${#HOST_FILES[@]}; i += 3)); do
  src="${HOST_FILES[i]}" dest="${HOST_FILES[i+1]}" expand="${HOST_FILES[i+2]}"
  case "$dest" in
    /sandbox/*) local_dest="$SBX/${dest#/sandbox/}" ;;
    /tmp/*) local_dest="$SBX/tmp/${dest#/tmp/}" ;;
    *) log "FAIL: host_files destination outside /sandbox and /tmp: $dest"; exit 1 ;;
  esac
  mkdir -p "$(dirname "$local_dest")"
  if [[ "$expand" == 1 ]]; then
    "${HELPER[@]}" expand-file "$src" >"$local_dest" || exit 1
  else
    cp "$src" "$local_dest" || exit 1
  fi
done
cp "$SCHEMA" "$WS/.fullsend/output-schema.json"
cp "$HERE/fullsend-check-output" "$WS/bin/fullsend-check-output"
chmod 0755 "$WS/bin/fullsend-check-output"
# The agent definition is prompt.md unchanged (no harness skills to inject,
# claude.go:71-126). It must never go into the repository's .claude/agents,
# a freshness source tree.
cp "$RUNTIME/$AGENT/prompt.md" "$SBX/claude-config/agents/$AGENT.md"
cp -R "$RUNTIME/plugins/strat-pipeline" "$SBX/claude-config/plugins/strat-pipeline"
DEADLINE=$(( $(date +%s) + TIMEOUT_MIN * 60 ))
TRACEPARENT_VALUE="00-$(head -c16 /dev/urandom | od -An -tx1 | tr -d ' \n')-$(head -c8 /dev/urandom | od -An -tx1 | tr -d ' \n')-01"
printf 'export FULLSEND_TIMEOUT_MINUTES=%d\nexport FULLSEND_ITERATION_DEADLINE=%d\nexport TRACEPARENT=%s\n' \
  "$TIMEOUT_MIN" "$DEADLINE" "$TRACEPARENT_VALUE" >"$WS/.fullsend/iteration.env"

# The agent's .env, in bootstrapEnv's order (run.go:3637-3712, 3395-3445).
{
  echo "export PATH=/usr/local/go/bin:\$HOME/go/bin:\$PATH:$WS/bin"
  echo 'if ( FULLSEND_RUNNER_PATH= ) 2>/dev/null; then FULLSEND_RUNNER_PATH="$PATH"; readonly FULLSEND_RUNNER_PATH; fi'
  echo "export CLAUDE_CONFIG_DIR=$SBX/claude-config"
  echo "export FULLSEND_OUTPUT_DIR=$WS/output"
  echo "export FULLSEND_TARGET_REPO_DIR=$WS/target"
  echo "export FULLSEND_ROLE='$ROLE'"
  echo "export FULLSEND_SLUG='$SLUG'"
  echo "export FULLSEND_OUTPUT_SCHEMA=$WS/.fullsend/output-schema.json"
  echo "for f in $WS/.env.d/*.env; do [ -f \"\$f\" ] && . \"\$f\"; done"
  "${HELPER[@]}" sandbox-env-lines "$HARNESS"
  # Deviation: the credentials copy is private to this run, not the pod's /tmp.
  echo "case \"\${GOOGLE_APPLICATION_CREDENTIALS:-}\" in /tmp/*) export GOOGLE_APPLICATION_CREDENTIALS=\"$SBX/tmp/\${GOOGLE_APPLICATION_CREDENTIALS#/tmp/}\" ;; esac"
  # Deviation: relay, telemetry and CA settings from the job (run_script.sh).
  for name in $(compgen -e | grep -E '^(ANTHROPIC_VERTEX_BASE_URL|OTEL_[A-Z0-9_]+|CLAUDE_CODE_ENABLE_TELEMETRY|MLFLOW_[A-Z0-9_]+|SSL_CERT_FILE|REQUESTS_CA_BUNDLE|NODE_EXTRA_CA_CERTS|GIT_SSL_CAINFO)$' | sort); do
    printf "export %s='%s'\n" "$name" "$(printf %s "${!name}" | sed "s/'/'\\\\''/g")"
  done
  echo 'export PATH="$FULLSEND_RUNNER_PATH${PATH:+:$PATH}"'
  echo "if [ -f $WS/.fullsend/iteration.env ]; then . $WS/.fullsend/iteration.env; fi"
} >"$WS/.env"

# --- 4.4 step 8: the agent, in a clean environment ----------------------------------------
# As buildRunCommand (claude.go:387-476): cd to the repository, source .env,
# drop the loader variables, then claude with the CI flags (run-fullsend.sh:112-114).
SETTINGS_ARGS=()
if [[ -n "${STRAT_CLAUDE_SETTINGS:-}" ]]; then
  [[ -f "$STRAT_CLAUDE_SETTINGS" ]] || die2 "STRAT_CLAUDE_SETTINGS must name a file: $STRAT_CLAUDE_SETTINGS"
  SETTINGS_ARGS=(--settings "$STRAT_CLAUDE_SETTINGS")
fi
log "agent: $CLAUDE_BIN --agent $AGENT ${SETTINGS_ARGS[*]} (timeout ${TIMEOUT_MIN}m)"
env -i HOME="$SBX" USER="${USER:-$(id -un)}" LANG="${LANG:-C.UTF-8}" PATH="$PATH" \
  bash -c 'cd "$1" && . "$2" && unset -f claude 2>/dev/null; unset LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT PYTHONPATH PYTHONHOME PYTHONSTARTUP NODE_OPTIONS NODE_PATH BUN_OPTIONS && shift 2 && exec "$@"' \
  run-agent "$WS/target" "$WS/.env" \
  timeout "$((TIMEOUT_MIN * 60))" "$CLAUDE_BIN" \
  --print --verbose --output-format stream-json "${SETTINGS_ARGS[@]}" \
  --debug-file "$IT/claude-debug.log" --debug 'api,hooks' \
  --model 'claude-opus-4-6' --effort 'high' \
  --plugin-dir "$SBX/claude-config/plugins/strat-pipeline" \
  --agent "$AGENT" --dangerously-skip-permissions 'Run the agent task' \
  2>"$IT/claude-stderr.log" | tee "$IT/output.jsonl"
claude_rc=${PIPESTATUS[0]}
[[ "$claude_rc" == 124 ]] && timed_out=true
log "agent exited $claude_rc (recorded; with a validation_loop it does not decide the run)"
"${HELPER[@]}" transcript-error "$IT/output.jsonl" && transcript_error=true

# --- 4.4 step 9: extract the output and download the repository ---------------------------
# SafeDownload's sanitisation is not reproduced: a plain copy.
cp -a "$WS/output/." "$IT/output/"
mkdir -p "$DOWNLOAD"
cp -a "$WS/target/." "$DOWNLOAD/"
# The agent's transcripts, including every Workflow step agent's
# (claude-config/projects/.../subagents), for diagnosis: Fullsend extracts the
# transcript too. Taken now, because the sandbox is deleted after validation.
# The tmp/ and artifacts/ the agent wrote are already in the download copy.
if [[ -d "$SBX/claude-config/projects" ]]; then
  cp -R "$SBX/claude-config/projects" "$IT/agent-transcripts" 2>/dev/null || true
fi

# --- 4.4 step 10: validation on the downloaded copy, then the sweep on failure --------------
log "validation"
(cd "$IT" && child TARGET_REPO_DIR="$DOWNLOAD" FULLSEND_RUN_DIR="$RUN_DIR" FULLSEND_OUTPUT_SCHEMA="$SCHEMA" \
  bash "$RUNTIME/shared/validate-output.sh") >"$IT/validation.txt" 2>&1
validate_rc=$?
sed 's/^/validation: /' "$IT/validation.txt"
REPO_DIR_FOR_POST="$DOWNLOAD"
validation_passed=false
if [[ "$validate_rc" == 0 ]]; then
  validation_passed=true
else
  cp "$IT/validation.txt" "$IT/validation-feedback.txt"
  # The post-loop sweep reruns the script with TARGET_REPO_DIR="" (run.go:4055-4076).
  (cd "$IT" && child TARGET_REPO_DIR= FULLSEND_RUN_DIR="$RUN_DIR" FULLSEND_OUTPUT_SCHEMA="$SCHEMA" \
    bash "$RUNTIME/shared/validate-output.sh") >"$IT/validation-sweep.txt" 2>&1
  sweep_rc=$?
  sed 's/^/validation sweep: /' "$IT/validation-sweep.txt"
  if [[ "$sweep_rc" == 0 ]]; then
    validation_passed=true
    REPO_DIR_FOR_POST=""  # the sweep validated with no downloaded repository
  fi
fi

# --- Sandbox deletion: Fullsend deletes the sandbox before the post-script ------------------
rm -rf "$SBX"

# --- 4.4 step 11: the post-script, only when validation passed ------------------------------
if [[ "$validation_passed" == true && "$transcript_error" == false ]]; then
  log "post-script"
  (cd "$RUN_DIR" && child TARGET_REPO_DIR="$TARGET_REPO_DIR" REPO_DIR="$REPO_DIR_FOR_POST" \
    FULLSEND_VALIDATED_ITERATION_DIR="$IT/output" FULLSEND_OUTPUT_SCHEMA="$SCHEMA" \
    bash "$RUNTIME/shared/post-strategy.sh") 2>&1 | tee "$RUN_DIR/post.log"
  post_rc=${PIPESTATUS[0]}
else
  log "post-script skipped: validation did not pass"
fi

# --- 4.4 step 12: the run status, as `fullsend run` decides it ------------------------------
if [[ "$validation_passed" != true || "$transcript_error" == true ]]; then
  run_exit=1
elif [[ -n "$post_rc" && "$post_rc" != 0 ]]; then
  run_exit=1
else
  run_exit=0
fi
exit "$run_exit"
