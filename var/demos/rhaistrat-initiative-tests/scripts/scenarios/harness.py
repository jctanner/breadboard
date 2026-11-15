"""Shared helpers for the Phase 2 scenarios (no model).

A scenario is a module in this package with a `run(ctx)` function. It runs
inside a dashboard job (scripts/scenario-job.sh), in strat-creator's own uv
environment, from a strat-creator clone at the ref under test. The markov
coordinator has already reset Jira.

`ctx` gives the scenario:
  - reporting: ctx.check(name, ok, detail), ctx.expected_fail(name, failed,
    detail, finding), ctx.info(text). A check that fails fails the scenario;
    an expected failure that *passes* is reported as XPASS and also fails
    it, so a fix is noticed and the pin flipped;
  - strat-creator: ctx.prepare(run_id, mode, **env) runs prepare_run.py
    as pre-strategy.sh would (clean checkout state, own state directory,
    locks released); ctx.script(*args, env=...) runs one of its scripts (a
    .py file or "-m module" with this interpreter, anything else with bash); ctx.arch_context() loads the pinned architecture
    snapshot the way pre-strategy.sh does;
  - Jira: ctx.jira (scripts/jiralib.py), ctx.create_issue(...),
    ctx.labels(key), and ctx.audit_mark() / ctx.writes_since(mark) over the
    emulator's request audit (GET /api/admin/requests).
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # scripts/, for jiralib
import jiralib  # noqa: E402

# Pinned architecture-context snapshot on the pipeline-context volume, as the
# strat-workflow benchmark uses (contains LATEST_VERSION rhoai-3.6-ea.2).
ARCH_SNAPSHOT = "/app/.context/snapshots/architecture-context/7d61f097a9220aeb1280837b66b532177ec558b6"


class Ctx:
    def __init__(self, scenario):
        self.scenario = scenario
        self.clone = Path(os.environ["SCENARIO_CLONE"])
        self.work = Path(os.environ["SCENARIO_WORK"])
        self.branch = os.environ["SCENARIO_BRANCH"]
        self.jira = jiralib
        self.failed = False
        jiralib.require_emulator()

    # --- reporting -----------------------------------------------------------

    def info(self, text):
        print(f"info  {text}", flush=True)

    def check(self, name, ok, detail=""):
        print(f"{'PASS' if ok else 'FAIL'}  {name}{f' ({detail})' if detail else ''}", flush=True)
        if not ok:
            self.failed = True
        return ok

    def expected_fail(self, name, failed, detail, finding):
        """A pinned defect: `failed` is True while the defect is still there."""
        if failed:
            print(f"EXPECTED-FAIL  {name} [{finding}] ({detail})", flush=True)
        else:
            print(f"XPASS  {name} [{finding}]: the pinned failure no longer happens ({detail}); "
                  "flip the pin", flush=True)
            self.failed = True

    # --- strat-creator ---------------------------------------------------------

    def script(self, *args, env=None, cwd=None, stdin=None, timeout=600):
        """Run a strat-creator script with this interpreter; return (rc, stdout, stderr)."""
        python = str(args[0]).endswith(".py") or args[0] == "-m"
        cmd = [sys.executable if python else "bash", *map(str, args)]
        result = subprocess.run(cmd, cwd=cwd or self.clone, env={**os.environ, **(env or {})},
                                input=stdin, capture_output=True, text=True, timeout=timeout)
        return result.returncode, result.stdout, result.stderr

    def arch_context(self, target=None):
        """Load the pinned snapshot into <target>/.context, as pre-strategy.sh does."""
        target = Path(target or self.clone)
        rc, out, err = self.script(self.clone / "scripts/fetch-architecture-context.sh", ARCH_SNAPSHOT,
                                   cwd=target, env={"RFE_SKIP_BOOTSTRAP": ""})
        version = (target / ".context/architecture-context/LATEST_VERSION")
        if rc != 0 or not version.exists():
            raise RuntimeError(f"architecture context: rc {rc}: {(err or out)[-300:]}")
        return version.read_text().strip()

    def clean(self):
        """Remove what pre-strategy.sh removes from the checkout (P-32): run files, tmp, artifacts."""
        for name in ("artifacts/strat-tasks", "artifacts/strat-reviews", "artifacts/strat-originals",
                     "artifacts/reports", "tmp"):
            shutil.rmtree(self.clone / name, ignore_errors=True)
        for name in ("artifacts/strat-skipped.md", "artifacts/strat-tickets.md", "artifacts/pipeline-data.json",
                     "artifacts/strat-progress.json"):
            (self.clone / name).unlink(missing_ok=True)

    def prepare(self, run_id, mode, release=True, **env):
        """Run .fullsend/shared/prepare_run.py once, as pre-strategy.sh would.

        First removes what pre-strategy.sh removes from the checkout
        (artifacts/strat-*, artifacts/reports, tmp and the run files), so one
        run's tmp/strat-input.json never leaks into the next: the write
        guards read it. Each run gets its own STRAT_RUN_ID and state
        directory. Live by default (STRAT_DRY_RUN=0); any lock taken is
        released afterwards unless release=False. Returns (rc, text, run
        record, Jira writes, state directory).
        """
        self.clean()
        state = self.work / f"state-{run_id}"
        base = {"STRAT_RUN_ID": run_id, "STRAT_STATE_DIR": str(state), "TARGET_REPO_DIR": str(self.clone),
                "STRAT_DRY_RUN": "0", "STRAT_MODE": mode, "STRAT_TYPE": "", "RFE_KEY": "", "CONFIG_FILE": "",
                "STRAT_RESUME_KEY": "", "FULLSEND_PRESCRIPT_OUTPUT": str(self.work / f"{run_id}.prescript.out")}
        mark = self.audit_mark()
        rc, out, err = self.script(".fullsend/shared/prepare_run.py", mode, env={**base, **env})
        record = json.loads((state / "run.json").read_text()) if (state / "run.json").exists() else {}
        writes = self.writes_since(mark)
        if release and (state / "owned-rfe-ids.txt").exists():
            self.script(".fullsend/shared/release-locks.sh", str(state))
        return rc, (out + err).strip().replace("\n", " "), record, writes, state

    # --- Jira ---------------------------------------------------------------------

    def create_issue(self, project, issue_type, summary, description="", labels=(), extra=None):
        fields = {"project": {"key": project}, "issuetype": {"name": issue_type}, "summary": summary,
                  "description": jiralib.adf(description or f"{summary}: seeded by {self.scenario}"),
                  "labels": list(labels)}
        fields.update(extra or {})
        r = jiralib.request("POST", "/rest/api/3/issue", {"fields": fields})
        if r.status not in (200, 201) or not (r.json or {}).get("key"):
            raise RuntimeError(f"create {project}/{issue_type}: HTTP {r.status} {r.text()[:300]}")
        return r.json["key"]

    def labels(self, key):
        r = jiralib.request("GET", f"/rest/api/3/issue/{key}?fields=labels")
        return sorted((r.json or {}).get("fields", {}).get("labels", []))

    def audit_mark(self):
        r = jiralib.request("GET", "/api/admin/requests?limit=1")
        if r.status != 200:
            raise RuntimeError(f"request audit unavailable: HTTP {r.status}")
        return r.json["last_seq"]

    def writes_since(self, mark):
        """Write requests (non-GET) the emulator recorded after `mark`, excluding searches."""
        r = jiralib.request("GET", f"/api/admin/requests?since={mark}")
        return [e for e in r.json["requests"]
                if not e["path"].rstrip("/").endswith(("/search", "/search/jql"))]

    @staticmethod
    def describe(entries):
        return ", ".join(f"{e['method']} {e['path']}" for e in entries) or "none"


def load_json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None
