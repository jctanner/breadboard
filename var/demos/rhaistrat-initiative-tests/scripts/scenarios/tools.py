"""Shared pieces of the rfe-creator and epic-creator scenarios (FX, M5 to M7).

Where it sits: imported by fx.py, m5.py, m6.py and m7.py, which run inside
the scenario job (scripts/scenario-job.sh) like every other scenario. The
job's own clone is strat-creator (M5 uses it for strat-creator's intake);
these helpers add the other tools under test:

  - clone(ctx, name, branch): a fresh clone of fullsend-ai/<name> on
    github.local, at a branch from vars.yaml `sources`, one directory per
    call (each workload gets its own working directory, P-21);
  - venv(ctx, clone): the tool's own Python environment from its
    requirements.txt, so its scripts never run with strat-creator's;
  - tool(ctx, clone, venv, *args): one of the tool's scripts (no model);
  - agent(ctx, case, clone, venv, prompt, env): one headless Claude Code run
    of a slash command in the clone, as the tools' own harnesses run it
    (`claude -p`, the harness model pin, skip-permissions as approved for
    the test environment). With SCENARIO_AGENT=stub it does not run: the
    scenario then rehearses everything around the agent and reports the
    agent-dependent checks as skipped.

Writes: the clones and environments under the job's work directory, and
the agent's transcript (stream-json) beside each clone, in agent-transcripts/.
"""

import json
import os
import subprocess
from pathlib import Path

from model_runs import agent as agent_mode

GITHUB = "https://github.local/fullsend-ai"
# The model every tool's harness pins (rfe-creator's and epic-creator's
# .fullsend/*.yaml; run-strat.sh for strat-creator).
MODEL = "claude-opus-4-6"
AGENT_TIMEOUT_S = 3 * 60 * 60


def clone(ctx, name, branch, label=None):
    """A fresh clone of fullsend-ai/<name> at `branch`; returns (path, HEAD sha)."""
    dest = ctx.work / f"{label or name}"
    subprocess.run(["rm", "-rf", str(dest)], check=True)
    r = subprocess.run(["git", "clone", "-q", "--branch", branch, f"{GITHUB}/{name}.git", str(dest)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"clone {name} {branch}: {r.stderr.strip()[-300:]}")
    sha = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    ctx.info(f"{name} {branch} at {sha} in {dest.name}")
    return dest, sha


def venv(ctx, path):
    """The clone's own virtualenv with its requirements.txt; returns its bin directory."""
    env_dir = path / ".venv"
    for cmd in (["uv", "venv", "-q", str(env_dir)],
                ["uv", "pip", "install", "-q", "--python", str(env_dir / "bin/python"), "-r",
                 str(path / "requirements.txt")]):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"{' '.join(cmd[:3])} in {path.name}: {(r.stderr or r.stdout).strip()[-300:]}")
    return env_dir / "bin"


def tool_env(bin_dir, extra=None):
    """The environment for the tool's scripts and its agent: its venv first on PATH."""
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH", "UV_PROJECT_ENVIRONMENT")}
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["VIRTUAL_ENV"] = str(bin_dir.parent)
    env.update(extra or {})
    return env


def tool(ctx, path, bin_dir, *args, env=None, timeout=900):
    """Run one of the tool's commands in its clone (python3 is the venv's); returns (rc, out, err)."""
    r = subprocess.run([str(a) for a in args], cwd=path, env=tool_env(bin_dir, env), capture_output=True,
                       text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def agent(ctx, case, path, bin_dir, prompt, env=None, timeout=AGENT_TIMEOUT_S):
    """Run `claude -p <prompt>` headless in the clone; returns a summary dict, or None for the stub.

    The summary has rc, timed_out, the final result event's is_error,
    num_turns and total_cost_usd, and the transcript path.
    """
    if agent_mode() == "stub":
        ctx.info(f"{case}: stub rehearsal, agent not run: {prompt}")
        return None
    out_dir = path.parent / "agent-transcripts"
    out_dir.mkdir(exist_ok=True)
    transcript = out_dir / f"{case}.jsonl"
    # Vertex through the relay, as run-strat.sh sets it: no direct API key.
    extra = {"CLAUDE_CODE_USE_VERTEX": "1", "DISABLE_AUTOUPDATER": "1",
             "CLAUDE_CODE_SUBAGENT_MODEL": MODEL, "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS": "20",
             **(env or {})}
    full = tool_env(bin_dir, extra)
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        full.pop(name, None)
    cmd = ["claude", "-p", prompt, "--model", MODEL, "--output-format", "stream-json", "--verbose",
           "--dangerously-skip-permissions"]
    ctx.info(f"{case}: agent: {' '.join(cmd[:3])!s}... in {path.name}")
    timed_out = False
    with transcript.open("w") as fh:
        proc = subprocess.Popen(cmd, cwd=path, env=full, stdout=fh, stderr=subprocess.STDOUT, text=True)
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc, timed_out = proc.wait(), True
    final = {}
    for line in transcript.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "result":
            final = event
    summary = {"rc": rc, "timed_out": timed_out, "is_error": final.get("is_error"),
               "num_turns": final.get("num_turns"), "total_cost_usd": final.get("total_cost_usd"),
               "result": (final.get("result") or "")[-400:], "transcript": str(transcript)}
    ctx.info(f"{case}: agent rc {rc}; timed out {timed_out}; is_error {summary['is_error']}; "
             f"turns {summary['num_turns']}; cost ${summary['total_cost_usd']}")
    ctx.info(f"{case}: agent result: {summary['result']!r}")
    return summary


def agent_ok(summary):
    return bool(summary) and summary["rc"] == 0 and not summary["timed_out"] and not summary["is_error"]


def jql_keys(ctx, jql, fields="labels"):
    """Every issue a JQL query returns (enhanced search, all pages): {key: fields}."""
    found, token = {}, None
    while True:
        body = {"jql": jql, "maxResults": 100, "fields": fields.split(",")}
        if token:
            body["nextPageToken"] = token
        r = ctx.jira.request("POST", "/rest/api/3/search/jql", body)
        if r.status != 200:
            raise RuntimeError(f"search {jql!r}: HTTP {r.status} {r.text()[:200]}")
        for issue in r.json.get("issues", []):
            found[issue["key"]] = issue.get("fields", {})
        token = r.json.get("nextPageToken")
        if r.json.get("isLast", True) or not token:
            return found


def read_ids(path):
    """The keys in an IDs file the tools write (one per line, or whitespace separated)."""
    return sorted(path.read_text().split()) if path.exists() else []
