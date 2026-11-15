"""Shared pieces of the scenarios that run run-strat.sh with a stub claude.

Where it sits: imported by r1.py, r2.py, d3.py, d4.py and the batch and
freshness scenarios d5s.py, d6.py, d8.py, d10.py and d10b.py (this package;
see harness.py for the scenario framework). Each case:
  1. seeds its own input ticket in the Jira emulator (contract 5.0 seed);
  2. writes a case directory with a copy of scripts/stub-claude and its
     stub-case.json (the stub reads its action from there, so its argv and
     environment are exactly what run-strat.sh gave it);
  3. runs scripts/run-strat.sh strat-single (or strat-batch, agent=...)
     with the contract 4.2 inputs and its own STRAT_RUN_ID, so every case
     has its own work directory $PIPELINE_TMP_DIR/run-strat/<run id>;
     start_strat() runs the same in a background thread, for the cases that
     edit Jira at the fixture's pause (wait_for_pause());
  4. returns a Run with the log, run-summary.json and the stub marker, for
     the case's checks, plus the shared checks of contract 5.0 and 5.2:
     the lock assertions, the agent contract seen by the stub, and "no
     post-script without a passing validation".
Also here, for the batch scenarios: check_batch_locks(), ticket_snapshot(),
write_keys() (the issue keys a run's audited writes touched) and
progress()/result() (the run's saved progress and validated result).

Writes: Jira tickets (seed) and, through run-strat.sh, whatever
strat-creator's own scripts write; files under the scenario work directory
and $PIPELINE_TMP_DIR/run-strat/.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from harness import ARCH_SNAPSHOT

SCRIPTS = Path(__file__).resolve().parent.parent  # this test directory's scripts/
RUN_STRAT = SCRIPTS / "run-strat.sh"
STUB = SCRIPTS / "stub-claude"
FIXTURE = SCRIPTS / "fixture_producer.py"
REPO = "https://github.local/fullsend-ai/strat-creator.git"
INITIATIVE_LABEL = "initiative-autofix-rubric-pass"
# An RHAIRFE that passes config/pipeline-settings.yaml: a required (release)
# label, a quality label, and a status outside excluded_statuses.
RFE_LABELS = ["strat-creator-3.6", "rfe-creator-autofix-rubric-pass"]
VALIDATION_PASS = "PASS: result matches the run record, progress, artifacts and scores"
# The agent argv of contract 2.1, minus --settings (not reproduced) and with our paths.
SANDBOX_ENV = {"STRAT_MANAGED_RUN": "1", "RFE_SKIP_BOOTSTRAP": "1", "DISABLE_AUTOUPDATER": "1",
               "CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS": "10",
               "ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-4-6", "CLAUDE_CODE_SUBAGENT_MODEL": "claude-opus-4-6",
               "FULLSEND_ROLE": "triage", "FULLSEND_SLUG": "opendatahub-io-strat-creator",
               "CLAUDE_CODE_USE_VERTEX": "1", "NO_GCE_CHECK": "true", "METADATA_SERVER_DETECTION": "none"}
HOST_ONLY = ("STRAT_STATE_DIR", "STRAT_PUBLISH_DIR", "STRAT_CREATOR_REF", "STRAT_CREATOR_REPO", "TARGET_REPO_DIR",
             "RESULTS_REPO_URL", "RESULTS_PUSH_TOKEN", "RESULTS_GIT_USER", "ORG_PULSE_URL", "ORG_PULSE_API_TOKEN",
             "STRAT_RUN_ID", "STRAT_ARCHITECTURE_CONTEXT_PATH", "FULLSEND_PRESCRIPT_OUTPUT", "JOB_ARTIFACT_DIR")


@dataclass
class Run:
    case: str
    key: str
    rc: int
    log: str
    summary: dict
    marker: dict | None
    work: Path              # $W
    out: Path               # STRAT_OUTPUT_DIR
    extra: dict = field(default_factory=dict)

    @property
    def state(self):
        return self.work / "state"

    @property
    def run_dir(self):
        return Path(self.summary.get("run_dir") or self.work / "runs/none")

    @property
    def iteration(self):
        return self.run_dir / "iteration-1"

    def text(self, relative):
        path = self.iteration / relative
        return path.read_text() if path.is_file() else ""

    @property
    def fixture_rc(self):
        return (self.marker or {}).get("fixture_rc")


def strat_ref(ctx):
    ref = subprocess.run(["git", "-C", str(ctx.clone), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", ref):
        raise RuntimeError(f"cannot read the strat-creator clone's HEAD: {ref!r}")
    return ref


def seed_initiative(ctx, summary, labels=()):
    return ctx.create_issue("RHAISTRAT", "Initiative", summary,
                            description=f"{summary}. Business need: a deterministic fixture Initiative.",
                            labels=[INITIATIVE_LABEL, *labels], extra={"priority": {"name": "Major"}})


def seed_rfe(ctx, summary):
    return ctx.create_issue("RHAIRFE", "Feature Request", summary,
                            description=f"{summary}. Business need: a deterministic fixture RFE.",
                            labels=RFE_LABELS, extra={"priority": {"name": "Major"}})


def credentials(ctx):
    """run-strat.sh requires a credentials file; the stub never uses it."""
    current = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
    if current and Path(current).is_file():
        return current
    dummy = ctx.work / "dummy-gcp-credentials.json"
    dummy.write_text("{}\n")
    return str(dummy)


def run_strat(ctx, case, key, *, strat_type="initiative-strategy", action="fixture", exit_code=0,
              fixture_args=(), write=None, env=None, timeout=1500, agent="strat-single"):
    """Run run-strat.sh <agent> for one case; return a Run.

    agent strat-batch runs discovery instead of RFE_KEY (pass key=""); the
    Run's key is then "" and check_batch_locks() replaces check_locks().
    """
    case_dir = ctx.work / "cases" / case
    if case_dir.exists():
        shutil.rmtree(case_dir)
    case_dir.mkdir(parents=True)
    stub = case_dir / "claude"
    shutil.copy(STUB, stub)
    stub.chmod(0o755)
    marker = case_dir / "marker.json"
    (case_dir / "stub-case.json").write_text(json.dumps({
        "marker": str(marker), "action": action, "exit": exit_code, "fixture": str(FIXTURE),
        "fixture_args": list(fixture_args), "write": write}))
    run_id = re.sub(r"[^A-Za-z0-9._-]", "-", f"{ctx.scenario}-{case}-{os.getpid()}").lower()
    # The run's record goes to the job's artifacts (a volume) when there is one, so a
    # failed case can be read after the pod is gone.
    artifacts = os.environ.get("JOB_ARTIFACT_DIR")
    out = Path(artifacts) / "run-strat" / case if artifacts else case_dir / "out"
    run_env = {**os.environ,
               "STRAT_CREATOR_REPO": REPO, "STRAT_CREATOR_REF": strat_ref(ctx), "STRAT_TYPE": strat_type,
               "RFE_KEY": key, "STRAT_DRY_RUN": "0",
               "STRAT_ARCHITECTURE_CONTEXT_PATH": os.environ.get("SCENARIO_ARCH_SNAPSHOT", ARCH_SNAPSHOT),
               "STRAT_RUN_ID": run_id, "STRAT_CLAUDE_BIN": str(stub), "STRAT_OUTPUT_DIR": str(out),
               "GOOGLE_APPLICATION_CREDENTIALS": credentials(ctx),
               "RESULTS_REPO_URL": "", "ORG_PULSE_URL": "", "ORG_PULSE_API_TOKEN": "",
               **(env or {})}
    for name in ("STRAT_PUBLISH_DIR", "STRAT_PREVIOUS_PROGRESS", "BATCH_EXPECTED_KEYS"):
        if name not in (env or {}):
            run_env.pop(name, None)
    proc = subprocess.run(["bash", str(RUN_STRAT), agent], env=run_env, cwd=case_dir,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout)
    (case_dir / "run-strat.log").write_text(proc.stdout)
    if out.is_dir():
        (out / "run-strat.log").write_text(proc.stdout)
        if marker.is_file():
            shutil.copy(marker, out / "stub-marker.json")
    summary_path = out / "run-summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.is_file() else {}
    run = Run(case=case, key=key, rc=proc.returncode, log=proc.stdout, summary=summary,
              marker=json.loads(marker.read_text()) if marker.is_file() else None,
              work=Path(os.environ["PIPELINE_TMP_DIR"]) / "run-strat" / run_id, out=out)
    ctx.info(f"{case}: run-strat.sh exited {run.rc}; summary {json.dumps(summary, sort_keys=True)}")
    for line in run.log.splitlines():
        if line.startswith(("validation: FAIL", "validation: PASS", "fixture: FAIL", "run-strat: FAIL")):
            ctx.info(f"{case}: {line}")
    # The fixture writes to the agent's stderr (iteration-1/claude-stderr.log),
    # not to the wrapper's log: show its outcome lines here.
    for line in run.text("claude-stderr.log").splitlines():
        if line.startswith(("fixture: FAIL", "fixture: failed", "fixture: deferred", "fixture: completed",
                            "fixture: [SKIPPED]", "fixture: [IMPORT]", "fixture: review ", "fixture: refine ")):
            ctx.info(f"{case}: {line[:400]}")
    if summary.get("release_rc") not in (0, None):
        # Show the cleanup's own output: everything after the post-script or validation.
        lines = run.log.splitlines()
        start = max((i for i, line in enumerate(lines) if line.startswith("release-locks")), default=len(lines) - 20)
        for line in lines[max(0, start - 5):][:40]:
            ctx.info(f"{case} cleanup: {line[:400]}")
    ctx.info(f"{case}: record in {out}")
    return run


def tail(run, lines=25):
    return " | ".join(run.log.strip().splitlines()[-lines:])


def check_locks(ctx, run):
    """Contract 5.0: the lock was taken and released, and no lock label remains."""
    labels = ctx.labels(run.key)
    lock_labels = [x for x in labels if x == "strat-creator-processing" or x.startswith("strat-creator-owner-")]
    ctx.check(f"{run.case}: no processing or owner label on {run.key} afterwards", not lock_labels, f"labels {labels}")
    ctx.check(f"{run.case}: lock record released",
              not (run.state / "owned-rfe-ids.txt").exists()
              and (run.state / "owned-rfe-ids.txt.released").is_file()
              and (run.state / "owned-rfe-ids.txt.owner.json").is_file(),
              f"state {sorted(p.name for p in run.state.iterdir()) if run.state.is_dir() else 'missing'}")
    ctx.check(f"{run.case}: release_rc 0", run.summary.get("release_rc") == 0, f"release_rc {run.summary.get('release_rc')}")
    ctx.check(f"{run.case}: log shows release-locks: releasing {run.key}",
              f"release-locks: releasing {run.key}" in run.log)


def check_agent_contract(ctx, run, mode="single"):
    """Contract 5.2: what the stub saw is the agent contract of 1.3 and 2.1."""
    marker = run.marker
    if not ctx.check(f"{run.case}: the stub ran and wrote its marker", marker is not None):
        return
    sandbox = run.work / "sandbox"
    ws = sandbox / "workspace"
    env = marker["env"]
    plugin = sandbox / "claude-config/plugins/strat-pipeline"
    want_argv = ["--print", "--verbose", "--output-format", "stream-json",
                 "--debug-file", str(run.iteration / "claude-debug.log"), "--debug", "api,hooks",
                 "--model", "claude-opus-4-6", "--effort", "high", "--plugin-dir", str(plugin),
                 "--agent", f"strat-{mode}", "--dangerously-skip-permissions", "Run the agent task"]
    ctx.check(f"{run.case}: agent argv as contract 2.1", marker["argv"] == want_argv, f"argv {marker['argv']}")
    ctx.check(f"{run.case}: agent cwd is the sandbox repository copy", marker["cwd"] == str(ws / "target"),
              marker["cwd"])
    leaked = [name for name in HOST_ONLY if name in env]
    ctx.check(f"{run.case}: no host-only variables in the agent environment", not leaked, f"present {leaked}")
    ctx.check(f"{run.case}: FULLSEND_OUTPUT_DIR is the sandbox output",
              env.get("FULLSEND_OUTPUT_DIR") == str(ws / "output"), env.get("FULLSEND_OUTPUT_DIR"))
    ctx.check(f"{run.case}: fullsend-check-output on PATH from the sandbox bin",
              marker.get("check_output") == str(ws / "bin/fullsend-check-output"), marker.get("check_output"))
    expected = {**SANDBOX_ENV, "CLAUDE_CONFIG_DIR": str(sandbox / "claude-config"),
                "FULLSEND_TARGET_REPO_DIR": str(ws / "target"),
                "FULLSEND_OUTPUT_SCHEMA": str(ws / ".fullsend/output-schema.json"),
                "GOOGLE_APPLICATION_CREDENTIALS": str(sandbox / "tmp/.gcp-credentials.json"),
                "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "5400000" if mode == "single" else "17700000",
                "FULLSEND_TIMEOUT_MINUTES": "90" if mode == "single" else "295"}
    wrong = {k: env.get(k) for k, v in expected.items() if env.get(k) != v}
    ctx.check(f"{run.case}: agent environment has the sandbox .env values", not wrong, f"differs {wrong}")
    ctx.check(f"{run.case}: agent has the Jira emulator settings",
              env.get("JIRA_SERVER") == os.environ.get("JIRA_SERVER") and env.get("JIRA_TOKEN") == "<masked>",
              f"JIRA_SERVER {env.get('JIRA_SERVER')}")


def check_no_post(ctx, run):
    """Contract 5.2: the post-script never ran without a passing validation."""
    publish = run.work / "publish"
    ctx.check(f"{run.case}: post-script did not run",
              run.summary.get("post_rc") == "" and not (run.run_dir / "post.log").exists()
              and not (publish / "handoff").exists() and "run-strat: post-script skipped" in run.log,
              f"post_rc {run.summary.get('post_rc')!r}")


def check_post_ok(ctx, run, strat):
    """R1's expected outcome: the post-script ran and assembled the bundle, pushing nothing."""
    publish = run.work / "publish"
    ctx.check(f"{run.case}: post-script ran and passed", run.summary.get("post_rc") == 0,
              f"post_rc {run.summary.get('post_rc')!r}")
    ctx.check(f"{run.case}: publish handoff/ and bundle/ exist",
              (publish / "handoff").is_dir() and (publish / "bundle").is_dir())
    ctx.check(f"{run.case}: trusted target has artifacts/strat-tasks/{strat}.md",
              (run.work / f"target/artifacts/strat-tasks/{strat}.md").is_file())
    ctx.check(f"{run.case}: post-script pushed nothing", "nothing pushed" in run.log)


# --- batch and freshness scenarios ---------------------------------------------------------

def start_strat(ctx, case, key, **kw):
    """run_strat in a background thread; returns (thread, holder), holder["run"] when done."""
    holder = {}

    def target():
        try:
            holder["run"] = run_strat(ctx, case, key, **kw)
        except Exception as exc:  # reported by the scenario after join()
            holder["error"] = exc

    thread = threading.Thread(target=target, name=f"run-strat-{case}", daemon=True)
    thread.start()
    return thread, holder


def wait_for_pause(directory, thread, timeout=900):
    """Wait for the fixture's DIR/paused.json; None if the run ended (or timed out) first."""
    marker = Path(directory) / "paused.json"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if marker.is_file():
            return json.loads(marker.read_text())
        if not thread.is_alive():
            return None
        time.sleep(1)
    return None


def pause_dir(ctx, case):
    """A fresh rendezvous directory the agent (same pod, same user) can write to."""
    path = ctx.work / "pause" / case
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    path.chmod(0o777)
    return path


def check_batch_locks(ctx, run, keys):
    """check_locks for a batch: every acquired key released, no lock label left on any."""
    for key in keys:
        labels = ctx.labels(key)
        lock_labels = [x for x in labels if x == "strat-creator-processing" or x.startswith("strat-creator-owner-")]
        ctx.check(f"{run.case}: no processing or owner label on {key} afterwards", not lock_labels, f"labels {labels}")
    ctx.check(f"{run.case}: lock record released",
              not (run.state / "owned-rfe-ids.txt").exists()
              and (run.state / "owned-rfe-ids.txt.released").is_file(),
              f"state {sorted(p.name for p in run.state.iterdir()) if run.state.is_dir() else 'missing'}")
    ctx.check(f"{run.case}: release_rc 0", run.summary.get("release_rc") == 0, f"release_rc {run.summary.get('release_rc')}")
    line = next((x for x in run.log.splitlines() if x.startswith("release-locks: releasing")), "")
    ctx.check(f"{run.case}: release-locks released {' '.join(keys)}", all(k in line.split() for k in keys), line)


def run_record(run):
    """The trusted run record prepare_run.py wrote (host state), or {}."""
    path = run.state / "run.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def progress(run):
    """The agent's saved progress, from the downloaded repository copy, or {}."""
    path = run.work / "download/target/tmp/strat-progress.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def result(run):
    """The validated agent-result.json, or {}."""
    path = run.iteration / "output/agent-result.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def ticket_snapshot(ctx, key):
    """A ticket's comparable state; ids and timestamps are left out (as d3.py's snapshot)."""
    r = ctx.jira.request("GET", f"/rest/api/3/issue/{key}?fields=summary,description,labels,attachment,comment,issuelinks")
    fields = r.json["fields"]
    attachments = []
    for a in sorted(fields.get("attachment") or [], key=lambda a: (a["created"], a["id"])):
        body = ctx.jira.request("GET", a["content"]).body
        attachments.append({"filename": a["filename"], "sha256": hashlib.sha256(body).hexdigest(), "id": a["id"],
                            "text": body.decode("utf-8", "replace")})
    comments = [c.get("body") for c in (fields.get("comment") or {}).get("comments", [])]
    links = sorted(f"{link.get('type', {}).get('name')}:"
                   f"{(link.get('inwardIssue') or link.get('outwardIssue') or {}).get('key')}"
                   for link in fields.get("issuelinks") or [])
    return {"summary": fields["summary"], "description": fields["description"], "labels": sorted(fields["labels"]),
            "attachments": attachments, "comments": comments, "links": links}


KEY_RE = re.compile(r"\b[A-Z][A-Z0-9]*-\d+\b")


def write_keys(entries):
    """The issue keys each audited write names, in its path or (issue links) its body.

    An issue create (POST /rest/api/3/issue) names no key yet: it is counted
    under "<create>".
    """
    keys = {}
    for e in entries:
        named = set(KEY_RE.findall(e["path"]))
        if not named and e["path"].rstrip("/").endswith("/issueLink"):
            named = set(KEY_RE.findall(e.get("body") or ""))
        if not named and e["method"] == "POST" and e["path"].rstrip("/").endswith("/issue"):
            named = {"<create>"}
        for key in named or {"<none>"}:
            keys.setdefault(key, []).append(f"{e['method']} {e['path']}")
    return keys


def staff_text(markdown):
    """The Staff Engineer / SME Input section's body, without the template line, stripped."""
    match = re.search(r"^## Staff Engineer / SME Input[^\n]*\n(.*?)(?=^## (?!#)|\Z)", markdown, re.M | re.S)
    body = match.group(1) if match else ""
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    return "\n".join(line for line in body.splitlines() if not line.startswith("*Add technical corrections")).strip()


def strategy_attachment(sme=""):
    """A {key}-strategy.md as push_strategy.py writes one: an earlier Strategy section, then
    the Staff Engineer / SME Input section (the template line, plus `sme` when given)."""
    import fixture_producer as fixture
    strategy = (fixture.STRATEGY_HEADING + "\n"
                "<!-- DO NOT manually modify this section. It is generated and maintained by the pipeline. -->\n\n"
                "### TL;DR\nAn earlier strategy draft, seeded by the scenario.\n")
    staff = fixture.STAFF_TEMPLATE.rstrip("\n") + (f"\n\n{sme}\n" if sme else "\n")
    return f"{strategy}\n{staff}".encode()


def upload_strategy(ctx, key, content):
    """Attach content as {key}-strategy.md; return the new attachment's metadata."""
    r = ctx.jira.upload_attachment(key, f"{key}-strategy.md", content)
    if r.status != 200:
        raise RuntimeError(f"{key}: strategy attachment HTTP {r.status} {r.text()}")
    return (r.json or [{}])[0]


def newest_strategy(ctx, key):
    """The newest {key}-strategy.md as strat-creator picks it (attachment_sort_key: created, then id)."""
    fields = ctx.jira.request("GET", f"/rest/api/3/issue/{key}?fields=attachment").json["fields"]
    candidates = [a for a in fields.get("attachment") or [] if a["filename"] == f"{key}-strategy.md"]
    if not candidates:
        return None, ""
    newest = max(candidates, key=lambda a: (a["created"], int(a["id"]) if str(a["id"]).isdigit() else a["id"]))
    return newest, ctx.jira.request("GET", newest["content"]).body.decode("utf-8", "replace")


def stderr_lines(run, *needles):
    """Lines of the agent's stderr (the fixture's output) containing any needle."""
    return [line for line in run.text("claude-stderr.log").splitlines() if any(n in line for n in needles)]
