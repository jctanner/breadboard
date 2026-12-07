"""Allowlisted comparison progress events, safe to show beside private inputs."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

EVENTS = {
    "worker_started": "Comparison worker started",
    "arm_started": "Starting version",
    "staging": "Staging the pinned inputs",
    "sandbox_starting": "Starting OpenShell sandbox",
    "sandbox_ready": "OpenShell sandbox ready",
    "creating_workspace": "Creating case workspace",
    "unpacking_inputs": "Unpacking pinned inputs",
    "preparing_cases": "Preparing exact case selection",
    "executing": "Running selected cases",
    "collecting": "Collecting case artifacts",
    "judging": "Scoring case outputs with the fixed judge",
    "text_scoring": "Generating the answer and scoring it through Model Relay",
    "retrieving_scores": "Retrieving scores",
    "sandbox_cleanup": "Closing sandbox",
    "arm_finished": "Version results saved",
    "arm_failed": "Version stopped without a usable result",
    "report_saved": "Comparison report saved",
}
ARM_LABELS = {"base": "A · Baseline", "candidate": "B · Candidate"}


def emit(event, arm=None, path=None):
    if event not in EVENTS or (arm is not None and arm not in ARM_LABELS):
        raise ValueError("Unknown comparison progress event")
    path = path or os.environ.get("BREADBOARD_EVAL_PROGRESS")
    if path:
        entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "event": event, "arm": arm}
        try:
            with Path(path).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry) + "\n")
        except OSError:
            # Progress must not abort the eval if the artifact sink is temporarily unavailable.
            pass


def read_events(path):
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            stream.seek(max(0, stream.tell() - 32_768))
            lines = stream.read().splitlines()
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            entry = json.loads(line)
            message = EVENTS[entry["event"]]
            arm = ARM_LABELS.get(entry["arm"])
            at = datetime.fromisoformat(entry["at"])
        except (ValueError, KeyError, TypeError):
            continue
        events.append({"at": at.isoformat(), "message": f"{arm} · {message}" if arm else message})
    return events
