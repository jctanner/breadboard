#!/usr/bin/env python3
"""Rendezvous hook (plan 0.7, used by M3a/M3b): pause the run at its push.

A Claude Code PreToolUse hook, passed with `--settings` on the claude
command line; it changes no strat-creator code. For every Bash call it logs
the event's identity fields to RENDEZVOUS_DIR/events.jsonl. When the command
matches RENDEZVOUS_MATCH (default: strat-creator's push script), it writes
RENDEZVOUS_DIR/at-push.json and waits, up to RENDEZVOUS_TIMEOUT seconds, for
the test to create RENDEZVOUS_DIR/ack. The test edits the ticket in between.
It then allows the call (exit 0). On timeout it also allows it, and records
"timed_out" so the test can fail the scenario.

RENDEZVOUS_MARKER names the marker file (default at-push.json). The Phase 3
scenarios set paused.json, the fixture producer's name, so one waiter
(strat_runs.wait_for_pause) serves both the real agent and the stub.
"""

import json
import os
import re
import sys
import time

directory = os.environ["RENDEZVOUS_DIR"]
pattern = re.compile(os.environ.get("RENDEZVOUS_MATCH", r"push_refined_strategies\.py"))
timeout = float(os.environ.get("RENDEZVOUS_TIMEOUT", "600"))

event = json.load(sys.stdin)
command = (event.get("tool_input") or {}).get("command", "")
record = {k: event.get(k) for k in ("session_id", "agent_id", "agent_type", "hook_event_name", "tool_name", "cwd")}
record.update(time=time.time(), command=command[:300], matched=bool(pattern.search(command)))
with open(os.path.join(directory, "events.jsonl"), "a") as log:
    log.write(json.dumps(record) + "\n")

marker_path = os.path.join(directory, os.environ.get("RENDEZVOUS_MARKER", "at-push.json"))
if record["matched"] and not os.path.exists(marker_path):
    staged = marker_path + ".tmp"
    with open(staged, "w") as marker:
        json.dump(record, marker)
    os.replace(staged, marker_path)  # atomic, as the fixture's marker
    ack = os.path.join(directory, "ack")
    deadline = time.time() + timeout
    while not os.path.exists(ack) and time.time() < deadline:
        time.sleep(0.5)
    outcome = "acknowledged" if os.path.exists(ack) else "timed_out"
    with open(os.path.join(directory, "released.json"), "w") as released:
        json.dump({"time": time.time(), "outcome": outcome}, released)
sys.exit(0)
