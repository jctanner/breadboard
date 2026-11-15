"""Shared pieces of the Phase 3 model scenarios (M1, M2).

Where it sits: imported by m1.py and m2.py. A model scenario runs
run-strat.sh exactly as Phase 2 does (strat_runs.run_strat), but with the
real claude as the agent when SCENARIO_AGENT=claude (scripts/scenario-job.sh
third argument). With SCENARIO_AGENT=stub the same scenario runs with the
stub and fixture producer, which rehearses the wiring without a model call.

The lane is chosen by the coordinator (workflows/run-model-scenario.yaml): it
picks the job's image (Claude Code 2.1.296 or 2.1.318) and the strat-creator
branch (pr-100, or its no-claude-version-pin test branch). Model calls are
billed to the tests' relay project through the dashboard's per-job relay
project, so the job's environment already points the agent there.

Batches (M3a, M3b, M4) start in a background thread with start_batch, which
can pause the run at its push for a mid-run edit (the rendezvous).

Writes: whatever strat_runs.run_strat writes; nothing else.
"""

import json
import os
import subprocess
from pathlib import Path

from strat_runs import run_strat, start_strat

HOOK = Path(__file__).resolve().parent.parent / "rendezvous_hook.py"
# How long the paused agent waits for the scenario's ack (both agents).
PAUSE_TIMEOUT_S = 1800

# A model run is bounded by the harness's own timeout (strat-single: 90 min);
# this is the outer guard around run-strat.sh.
MODEL_TIMEOUT_S = 2 * 60 * 60

# The lane's base branch for each head branch (vars.yaml `sources`).
BASE_BRANCH = {
    "pr-100": "pr-100-base",
    "test/initiative/pr-100/no-claude-version-pin": "test/initiative/pr-100-base/no-claude-version-pin",
}


def agent():
    """'claude' for a model run, 'stub' for a rehearsal."""
    value = os.environ.get("SCENARIO_AGENT", "stub")
    if value not in ("claude", "stub"):
        raise RuntimeError(f"SCENARIO_AGENT must be claude or stub, got {value!r}")
    return value


def model_run(ctx, case, key, *, strat_type="initiative-strategy", ref=None):
    """run-strat.sh strat-single for one ticket, with the real claude or the stub."""
    env = {}
    if agent() == "claude":
        env["STRAT_CLAUDE_BIN"] = "claude"
    if ref:
        env["STRAT_CREATOR_REF"] = ref
    run = run_strat(ctx, case, key, strat_type=strat_type, env=env, timeout=MODEL_TIMEOUT_S)
    ctx.info(f"{case}: agent {agent()}; claude_rc {run.summary.get('claude_rc')}; "
             f"timed out {run.summary.get('claude_timed_out')}")
    return run


def start_batch(ctx, case, rendezvous=None, strat_type="initiative-strategy", ref=None):
    """Start run-strat.sh strat-batch in a background thread; returns (thread, holder).

    With `rendezvous` (a strat_runs.pause_dir), the run pauses at its push
    and writes `rendezvous`/paused.json, then waits for `rendezvous`/ack:
      - claude: scripts/rendezvous_hook.py through `--settings`
        (STRAT_CLAUDE_SETTINGS), a PreToolUse hook on the step agent's Bash
        call to push_refined_strategies.py (plan 0.7, checked in check-hook);
      - stub: the fixture producer's --pause-before-push.
    The hook's settings carry its directory in the command itself, because
    the agent's environment is rebuilt from scratch (env -i).
    """
    env, fixture_args = {}, []
    if ref:
        env["STRAT_CREATOR_REF"] = ref
    if agent() == "claude":
        env["STRAT_CLAUDE_BIN"] = "claude"
    if rendezvous:
        # The hook's settings go to the agent in both modes: the stub ignores
        # them, but a rehearsal then shows run-strat.sh hands them over
        # (settings_passed), so only the hook itself is untried until a
        # model run (check-hook proves it fires in Workflow step agents).
        settings = Path(rendezvous) / "settings.json"
        command = (f"RENDEZVOUS_DIR={rendezvous} RENDEZVOUS_MARKER=paused.json "
                   f"RENDEZVOUS_TIMEOUT={PAUSE_TIMEOUT_S} python3 {HOOK}")
        settings.write_text(json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": command, "timeout": PAUSE_TIMEOUT_S + 60}]}]}}))
        env["STRAT_CLAUDE_SETTINGS"] = str(settings)
        if agent() == "stub":
            fixture_args = ["--pause-before-push", str(rendezvous), "--pause-timeout", str(PAUSE_TIMEOUT_S)]
    return start_strat(ctx, case, "", strat_type=strat_type, agent="strat-batch", env=env,
                       fixture_args=fixture_args, timeout=MODEL_TIMEOUT_S)


def settings_passed(run, rendezvous):
    """Whether run-strat.sh gave the agent --settings with the rendezvous settings file."""
    expected = f"--settings {Path(rendezvous) / 'settings.json'}"
    in_log = any(line.startswith("run-strat: agent:") and expected in line for line in run.log.splitlines()) \
        or expected in run.log
    argv = (run.marker or {}).get("argv") or []
    in_argv = "--settings" in argv and str(Path(rendezvous) / "settings.json") in argv
    return in_log or in_argv


def base_ref(ctx):
    """The commit of this lane's base branch on github.local."""
    base = BASE_BRANCH.get(ctx.branch)
    if base is None:
        raise RuntimeError(f"no base branch known for {ctx.branch!r}")
    remote = subprocess.run(["git", "-C", str(ctx.clone), "remote", "get-url", "origin"],
                            capture_output=True, text=True).stdout.strip()
    out = subprocess.run(["git", "ls-remote", remote, f"refs/heads/{base}"], capture_output=True, text=True).stdout
    sha = out.split()[0] if out.strip() else ""
    if len(sha) != 40:
        raise RuntimeError(f"cannot resolve {base} on {remote}: {out.strip()!r}")
    return base, sha


def section(text, heading):
    """The body of a `## heading` section in markdown (empty if absent)."""
    lines, inside, body = text.splitlines(), False, []
    for line in lines:
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip().startswith(heading)
            continue
        if inside:
            body.append(line)
    return "\n".join(body).strip()
