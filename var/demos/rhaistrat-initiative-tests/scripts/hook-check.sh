#!/bin/bash
# Plan 0.7 (moved to Phase 1.6), run inside a dashboard script job: does a
# test-supplied PreToolUse hook pause a Workflow step agent at strat-creator's
# push, with strat-creator's own plugin hooks loaded?
#
# It clones strat-creator pr-100 from github.local and runs claude -p from
# that clone, as the strat runs will, with:
#   - strat-creator's plugin (.fullsend/plugins/strat-pipeline: its
#     SessionStart version check and PreToolUse/PostToolUse/SubagentStop
#     hooks);
#   - this directory's plugins/rendezvous-probe, whose one Workflow step agent
#     runs a harmless command shaped like the push;
#   - scripts/rendezvous_hook.py through --settings, as M3a/M3b will use it.
# A background acknowledger plays the test: it waits for the hook's at-push
# marker, holds for HOLD_S seconds (where M3 edits the ticket), then acks.
#
#   hook-check.sh
#
# Needs the pristine-lane image (strat-creator requires Claude Code
# 2.1.296). Makes a few small model calls; writes nothing outside the job.

set -uo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"   # this directory in the mirror clone
VARS="$HERE/vars.yaml"
WORK="${PIPELINE_TMP_DIR:-/tmp}/hook-check"
HOLD_S=5
FAILED=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; FAILED=1; }
info() { echo "info  $1"; }

rm -rf "$WORK" && mkdir -p "$WORK/rendezvous"
export RENDEZVOUS_DIR="$WORK/rendezvous" RENDEZVOUS_TIMEOUT=300
echo "=== hook-check: rendezvous hook in a Workflow step agent ==="
info "claude $(claude --version 2>&1 | head -1)"

read -r GITHUB_BASE ORG < <(python3 -c '
import sys, yaml
v = yaml.safe_load(open(sys.argv[1]))
print(v["github_base"], v["github_org"])
' "$VARS")
CLONE="$WORK/strat-creator"
if ! git clone -q --branch pr-100 "$GITHUB_BASE/$ORG/strat-creator.git" "$CLONE"; then
  fail "clone strat-creator pr-100"; echo "=== FAILURES ==="; exit 1
fi

SETTINGS="$WORK/rendezvous-settings.json"
python3 -c '
import json, sys
hook = {"type": "command", "command": "python3 " + sys.argv[1], "timeout": 900}
json.dump({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook]}]}}, open(sys.argv[2], "w"), indent=2)
' "$HERE/scripts/rendezvous_hook.py" "$SETTINGS"

# The test's side: wait for the marker, hold, acknowledge.
(
  for _ in $(seq 1 600); do [ -f "$RENDEZVOUS_DIR/at-push.json" ] && break; sleep 0.5; done
  if [ -f "$RENDEZVOUS_DIR/at-push.json" ]; then
    sleep "$HOLD_S"
    date +%s.%N > "$RENDEZVOUS_DIR/ack-time"
    touch "$RENDEZVOUS_DIR/ack"
  fi
) &
ACKER=$!

cd "$CLONE" || exit 1
timeout 600 claude --print --verbose --output-format stream-json \
  --settings "$SETTINGS" \
  --plugin-dir "$CLONE/.fullsend/plugins/strat-pipeline" \
  --plugin-dir "$HERE/plugins/rendezvous-probe" \
  --dangerously-skip-permissions \
  'Call the Workflow tool with name "rendezvous-probe:rendezvous-probe" and no other arguments. When it finishes, reply with its result and stop.' \
  > "$WORK/stream.jsonl" 2> "$WORK/stderr.txt"
status=$?
wait "$ACKER" 2>/dev/null
info "claude exit $status; $(wc -l < "$WORK/stream.jsonl") stream lines"

[ $status -eq 0 ] && pass "claude -p with strat-creator's plugin hooks loaded finished" \
                  || fail "claude -p exited $status: $(tail -c 300 "$WORK/stderr.txt")"

# --- The hook fired inside a Workflow step agent -----------------------------
if [ -f "$RENDEZVOUS_DIR/at-push.json" ]; then
  agent=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("agent_id") or "")' "$RENDEZVOUS_DIR/at-push.json")
  pass "rendezvous hook matched the push-shaped command"
  [ -n "$agent" ] && pass "it fired inside a step agent (agent_id $agent)" \
                  || fail "it fired without an agent_id (main session, not a Workflow step agent)"
else
  fail "rendezvous hook never matched (no at-push marker)"
fi
info "hook events: $(wc -l < "$RENDEZVOUS_DIR/events.jsonl" 2>/dev/null || echo 0) Bash calls seen"

# --- It held the call until the acknowledgement --------------------------------
outcome=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["outcome"])' "$RENDEZVOUS_DIR/released.json" 2>/dev/null)
[ "$outcome" = acknowledged ] && pass "the hook was released by the acknowledgement" \
                              || fail "the hook was not released by an acknowledgement (${outcome:-no release record})"
if [ -f "$RENDEZVOUS_DIR/probe-ran" ] && [ -f "$RENDEZVOUS_DIR/ack-time" ]; then
  python3 -c '
import sys
ran, ack = float(open(sys.argv[1]).read()), float(open(sys.argv[2]).read())
sys.exit(0 if ran >= ack else 1)
' "$RENDEZVOUS_DIR/probe-ran" "$RENDEZVOUS_DIR/ack-time" \
    && pass "the step agent's command ran only after the acknowledgement" \
    || fail "the step agent's command ran before the acknowledgement"
else
  fail "no probe-ran or ack-time record"
fi

# --- strat-creator's own hooks in the same session ------------------------------
plugin_hooks=$(grep -c -E 'check_claude_runtime|review_scope|strat_freshness_guard|review_composition' "$WORK/stream.jsonl" 2>/dev/null)
info "stream lines naming strat-creator's plugin hooks: ${plugin_hooks:-0}"
# Which hooks the stream reports, by event and name.
python3 -c '
import json, sys
seen = {}
for line in open(sys.argv[1]):
    try:
        m = json.loads(line)
    except ValueError:
        continue
    if str(m.get("subtype", "")).startswith("hook_"):
        key = (m.get("subtype"), m.get("hook_event") or m.get("hook_event_name"), m.get("hook_name") or m.get("name"))
        seen[key] = seen.get(key, 0) + 1
for (sub, event, name), n in sorted(seen.items(), key=str):
    print(f"info  stream {sub} event={event} name={name} x{n}")
' "$WORK/stream.jsonl"
grep -o '"subtype":"hook_started"[^}]*' "$WORK/stream.jsonl" 2>/dev/null | head -3 | cut -c1-300 | sed 's/^/info  raw /'

echo "=== $( [ $FAILED -eq 0 ] && echo ALL PASS || echo FAILURES ) ==="
exit $FAILED
