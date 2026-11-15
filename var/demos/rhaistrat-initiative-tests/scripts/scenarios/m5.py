"""M5: rfe-creator upstream of strat-creator, for Initiatives (plan Phase 3).

From its own reset. Seeds an Outcome (the Initiatives' parent, so the
alignment dimension runs), two opted-in Initiatives under it, and a control
Initiative that is not opted in. Then, as production's rfe-autofixer does
(phase0/inventory-rfe-creator.md section 5):

  1. rfe-creator main, its own clone and venv; bootstrap.sh --type
     initiative vendors the Initiative rubric and scorer from the
     github.local assess-rfe pin (ASSESS_RFE_REPO/REF, vars.yaml sources);
  2. a read-only probe of the JQL fetch, in a copy of the clone (it must
     not seed the real run's change snapshot): it lists the two opted-in
     Initiatives;
  3. the agent: /rfe-auto-fix --type initiative --headless --jql <the
     production JQL>. Checked: it writes nothing to Jira;
  4. scripts/submit.py --type initiative --auto-approve. Checked from the
     emulator's request audit: every write names an opted-in Initiative (or
     a split child it created), PUTs carry only summary, description and
     labels, and comments carry the [Initiative Creator] prefix. The control
     Initiative and the Outcome are untouched. The emulator has no Approved
     transition for an Initiative, so --auto-approve only logs a warning
     (preflight `statuses_and_transitions`);
  5. strat-creator's intake (pr-100, this job's clone): list-rfe-ids.py
     --jql-default --type initiative-strategy and a dry-run prepare batch
     select exactly the rubric-passed Initiatives. One that is also
     flagged initiative-needs-attention is still selected: P-14, pinned.

With SCENARIO_AGENT=stub, steps 3 and 4 do not run a model: the stub adds
initiative-autofix-rubric-pass to the first Initiative by hand (synthetic,
in the log) so step 5 is rehearsed, and submit runs as --dry-run.
"""

import json
import shutil
import subprocess
import uuid

from model_runs import agent as agent_mode
from strat_runs import ticket_snapshot
from tools import agent, agent_ok, clone, read_ids, tool, venv

OPT_IN = "initiative-autofix-opt-in"
PASS = "initiative-autofix-rubric-pass"
ATTENTION = "initiative-needs-attention"
JQL = f"project = RHAISTRAT AND issuetype = Initiative AND labels = {OPT_IN}"
ASSESS_REF = "d8391ae379fba0497164550e3a33495bc2007aa2"
ASSESS_REPO = "https://github.local/fullsend-ai/assess-rfe.git"
PREFIX = "[Initiative Creator]"
PUT_FIELDS = {"summary", "description", "labels"}

OUTCOME = ("M5 Outcome: self-service model serving for regulated industries",
           ["Customers in regulated industries can serve models on OpenShift AI with the audit, "
            "isolation and approval controls their compliance teams require, without bespoke work "
            "from Red Hat consulting."])
INITIATIVES = [
    ("M5 Initiative: audit trail for model deployments",
     ["Objective: give platform administrators a complete, exportable audit trail of every model "
      "deployment, update and rollback on OpenShift AI.",
      "Problem statement: regulated customers (banking, insurance, public sector) must show auditors "
      "who deployed which model version, when, with which approvals. Today this is reconstructed by hand "
      "from cluster events and Git history, which takes days per audit and is often incomplete.",
      "Scope: deployment, update, scale and rollback events for model serving; the identity behind each "
      "change; export in a format auditors accept. Out of scope: training-time lineage and data access "
      "auditing.",
      "Success: an administrator answers an auditor's deployment question for any model in minutes."]),
    ("M5 Initiative: approval gates before a model reaches production",
     ["Objective: let organisations require a recorded approval before a model version is promoted "
      "to a production serving environment on OpenShift AI.",
      "Problem statement: model risk management policies require sign-off from a risk officer before "
      "a model serves production traffic. Customers enforce this today with ad-hoc pipeline scripts that "
      "are easy to bypass, and auditors flag them.",
      "Scope: a promotion step with configurable approvers, recorded decisions, and enforcement at the "
      "serving layer. Out of scope: the content of model validation itself.",
      "Success: no model reaches a production namespace without a recorded approval, and teams that "
      "adopt it retire their bespoke scripts."]),
]
CONTROL = ("M5 Initiative not opted in: shared feature store", ["A control Initiative without the opt-in label."])


def adf_doc(paragraphs):
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": p}]} for p in paragraphs]}


def ensure_outcome_type(ctx):
    """The emulator's seed has no Outcome issue type: add it through the config import."""
    boundary = uuid.uuid4().hex
    config = json.dumps({"version": "1.0", "issue_types": [{"name": "Outcome", "description": "Seeded by M5"}]})
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"outcome.json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{config}\r\n--{boundary}--\r\n").encode()
    r = ctx.jira.request("POST", "/api/admin/import/project-config", raw_body=body,
                         headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    if r.status != 200 or (r.json or {}).get("errors"):
        raise RuntimeError(f"Outcome issue type: HTTP {r.status} {r.text()}")


def body_of(entry):
    try:
        return json.loads(entry.get("body") or "null")
    except ValueError:
        return None


def check_writes(ctx, writes, own):
    """Every submit write names an own Initiative; PUTs carry only rfe-creator's fields."""
    from strat_runs import write_keys
    touched = write_keys(writes)
    foreign = sorted(set(touched) - set(own) - {"<create>"})
    ctx.check("M5 every submit write names an opted-in Initiative (or a split child it created)", not foreign,
              f"foreign {foreign}: {[touched[k][:2] for k in foreign]}")
    ctx.info(f"M5 submit writes: {len(writes)}: " + json.dumps({k: v for k, v in sorted(touched.items())})[:1500])
    bad_put, bad_comment = [], []
    for e in writes:
        body = body_of(e)
        path = e["path"].rstrip("/")
        if e["method"] == "PUT" and "/issue/" in path and isinstance(body, dict):
            fields = set((body.get("fields") or {})) | set((body.get("update") or {}))
            if not fields <= PUT_FIELDS:
                bad_put.append((path, sorted(fields)))
        if e["method"] == "POST" and path.endswith("/comment") and PREFIX not in json.dumps(body):
            bad_comment.append(path)
    ctx.check("M5 issue updates carry only summary, description and labels", not bad_put, f"{bad_put}")
    ctx.check(f"M5 every comment carries the {PREFIX} prefix", not bad_comment, f"{bad_comment}")


def run(ctx):
    # --- seed ----------------------------------------------------------------------
    ensure_outcome_type(ctx)
    outcome = ctx.create_issue("RHAISTRAT", "Outcome", OUTCOME[0], extra={"description": adf_doc(OUTCOME[1])})
    own = [ctx.create_issue("RHAISTRAT", "Initiative", summary, labels=[OPT_IN],
                            extra={"description": adf_doc(text), "priority": {"name": "Major"},
                                   "parent": {"key": outcome}})
           for summary, text in INITIATIVES]
    control = ctx.create_issue("RHAISTRAT", "Initiative", CONTROL[0], extra={
        "description": adf_doc(CONTROL[1]), "priority": {"name": "Major"}, "parent": {"key": outcome}})
    before = {key: ticket_snapshot(ctx, key) for key in (control, outcome)}
    ctx.info(f"seeded Outcome {outcome}; opted-in Initiatives {own}; control {control}; agent {agent_mode()}")

    # --- 1. rfe-creator ----------------------------------------------------------
    rfe, sha = clone(ctx, "rfe-creator", "main")
    bin_dir = venv(ctx, rfe)
    assess = {"ASSESS_RFE_REPO": ASSESS_REPO, "ASSESS_RFE_REF": ASSESS_REF}
    rc, out, err = tool(ctx, rfe, bin_dir, "bash", "scripts/bootstrap.sh", "--type", "initiative", env=assess)
    ctx.check("M5 bootstrap.sh --type initiative vendors the rubric and scorer from github.local",
              rc == 0 and (rfe / ".claude/agents/initiative-scorer.md").exists(), (err or out).strip()[-300:])

    # --- 2. the JQL fetch, read-only, in a copy -------------------------------------
    probe = rfe.parent / "rfe-creator-probe"
    shutil.rmtree(probe, ignore_errors=True)
    subprocess.run(["cp", "-a", str(rfe), str(probe)], check=True)
    mark = ctx.audit_mark()
    rc, out, err = tool(ctx, probe, bin_dir, "python3", "scripts/snapshot_fetch.py", "fetch", JQL, "--type",
                        "initiative", "--ids-file", "tmp/probe-ids.txt", "--changed-file", "tmp/probe-changed.txt")
    listed = read_ids(probe / "tmp/probe-ids.txt")
    ctx.check("M5 the production JQL fetch lists exactly the opted-in Initiatives", rc == 0 and listed == sorted(own),
              f"rc {rc}; listed {listed}; {err.strip()[-300:]}")
    ctx.check("M5 the JQL fetch writes nothing to Jira", not ctx.writes_since(mark))

    # --- 3. auto-fix ----------------------------------------------------------------
    mark = ctx.audit_mark()
    summary = agent(ctx, "m5-auto-fix", rfe, bin_dir, f'/rfe-auto-fix --type initiative --headless --jql "{JQL}"',
                    env={**assess, "RFE_CREATOR_ENABLE_CONTEXT_HOOK": "1"})
    writes = ctx.writes_since(mark)
    if summary is not None:
        ctx.check("M5 the auto-fix agent finished cleanly", agent_ok(summary), json.dumps(summary)[:400])
    ctx.check("M5 auto-fix writes nothing to Jira", not writes, ctx.describe(writes))
    found = sorted(str(p.relative_to(rfe)) for p in (rfe / "artifacts").rglob("*") if p.is_file()) \
        if (rfe / "artifacts").exists() else []
    ctx.info(f"M5 artifacts after auto-fix: {found[:40]}")

    # --- 4. submit ----------------------------------------------------------------------
    if summary is None:
        rc, out, err = tool(ctx, rfe, bin_dir, "python3", "scripts/submit.py", "--type", "initiative", "--dry-run")
        ctx.info(f"M5 stub: submit --dry-run rc {rc}: {(out + err).strip()[-300:]!r}")
        r = ctx.jira.request("PUT", f"/rest/api/3/issue/{own[0]}", {"update": {"labels": [{"add": PASS}]}})
        ctx.info(f"M5 stub: {PASS} added to {own[0]} BY HAND (synthetic, HTTP {r.status})")
    else:
        mark = ctx.audit_mark()
        rc, out, err = tool(ctx, rfe, bin_dir, "python3", "scripts/submit.py", "--type", "initiative", "--auto-approve")
        for line in (out + err).strip().splitlines()[-25:]:
            ctx.info(f"submit: {line[:220]}")
        ctx.check("M5 submit.py --type initiative --auto-approve exits 0", rc == 0, f"rc {rc}")
        check_writes(ctx, ctx.writes_since(mark), own)

    for key, snap in before.items():
        ctx.check(f"M5 {key} ({'control' if key == control else 'Outcome'}) is untouched", ticket_snapshot(ctx, key) == snap)
    labels = {key: ctx.labels(key) for key in own}
    ctx.info(f"M5 labels after rfe-creator: {json.dumps(labels)}")
    passed = sorted(k for k, v in labels.items() if PASS in v)
    flagged = sorted(k for k in passed if ATTENTION in labels[k])
    ctx.info(f"M5 rubric-passed {passed}; of those also {ATTENTION}: {flagged}")

    # --- 5. strat-creator's intake (pr-100) -------------------------------------------
    ctx.arch_context()  # prepare_run.py needs it, as in D2
    rc, out, err = ctx.script("scripts/list-rfe-ids.py", "--jql-default", "--type", "initiative-strategy", "--verbose")
    intake = sorted(set(out.split()))
    ctx.check("M5 strat-creator's intake lists exactly the rubric-passed Initiatives", rc == 0 and intake == passed,
              f"rc {rc}; intake {intake}; rubric-passed {passed}; {err.strip()[-200:]}")
    rc, text, record, writes, _ = ctx.prepare("m5-intake", "batch", STRAT_DRY_RUN="1", STRAT_TYPE="initiative-strategy")
    prepared = sorted(record.get("input_keys") or [])
    ctx.check("M5 a dry-run prepare batch discovers the same", rc in (0, 78) and prepared == intake,
              f"rc {rc}; prepared {prepared}; {text[-300:]}")
    ctx.check("M5 strat-creator's dry-run intake writes nothing", not writes, ctx.describe(writes))
    ctx.check(f"M5 the control Initiative {control} is not in strat-creator's intake", control not in intake)
    for key in flagged:
        ctx.expected_fail(f"M5 strat-creator leaves out {key}, rubric-passed but flagged {ATTENTION}",
                          key in intake, f"{key} selected", "P-14")
