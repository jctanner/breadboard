"""M8: the full chain from a fresh seed, one Initiative and one RFE (plan Phase 3).

From its own reset. Seeds an Outcome, one opted-in Initiative under it, and
one RHAIRFE RFE targeted at the release (strat-creator-3.6, the human
targeting step end-to-end's run-rfe.yaml also adds). Then each ticket goes
down its chain, with the real agents (or the stub, to rehearse):

  1. rfe-creator main: /rfe-auto-fix --headless <key> (with --type
     initiative for the Initiative), then submit.py, one clone per type;
  2. strat-creator pr-100 (run-strat.sh strat-single), for a ticket that
     rfe-creator passed:
     - the RFE is cloned into a RHAISTRAT Feature, as in M2;
     - the Initiative runs on the same ticket. It carries no
       strat-creator-auto-created (nothing in the chain writes it), so its
       validation is expected to fail: P-15, pinned. The Initiative chain
       stops there, as the plan expects;
  3. the human sign-off STAND-IN (fx.sign_off, synthetic) on a Feature
     that strat-creator approved, with Target Version and the RHAI
     project and components seeded as in FX;
  4. epic-creator pr-40, --workload rhaistrat-strategy, in its own clone:
     the production Feature JQL selects the Feature, /epic-decompose
     decomposes it, submit.py --workload writes Epics parented on it.

A chain that stops on a model verdict (revise, needs-attention, a failing
decomposition review) fails the scenario with the verdict in the detail:
the row passes only on a complete RFE chain and P-15 still pinned.
With the stub, rfe-creator's labels are added by hand (synthetic, logged)
and epic-creator's agent is skipped.
"""

import json
import shutil

from d4 import clone_of
from epics import FEATURE_JQL, Workload, check_epics
from fx import seed_rhai, set_target_version, sign_off
from m5 import ASSESS_REF, ASSESS_REPO, OPT_IN, OUTCOME, adf_doc, ensure_outcome_type
from model_runs import agent as agent_mode
from model_runs import model_run
from tools import agent, agent_ok, clone, tool, venv

INIT_PASS = "initiative-autofix-rubric-pass"
RFE_PASS = "rfe-creator-autofix-rubric-pass"
TARGET = "strat-creator-3.6"
STRAT_PASS = "strat-creator-rubric-pass"

INITIATIVE = ("M8 Initiative: governed access to external foundation models",
              ["Objective: let platform teams offer approved external foundation models (hosted APIs) to "
               "their data scientists through OpenShift AI, with the same access control, quota and audit as "
               "self-hosted models.",
               "Problem statement: teams that want hosted models today hand out personal API keys, which "
               "bypass cost controls and leave no audit trail; security teams block adoption as a result.",
               "Scope: a governed gateway entry for external models, per-project access and quotas, usage "
               "audit. Out of scope: fine-tuning external models.",
               "Success: a platform team enables an external model for a project in minutes, and every call "
               "is attributable and within quota."])
# The first M8 run's RFE (problem and acceptance only) was flagged by
# rfe-creator's review, WHY 0/2: no business justification
# (markov-run-6251b466). The seed now carries a business case.
RFE = ("M8 RFE: per-project usage quotas for model serving endpoints",
       ["As a platform administrator I need to cap how many inference requests and GPU-hours each project can "
        "use on shared model serving, so that one team cannot starve the others.",
        "Business need: shared clusters are oversubscribed at month end; administrators throttle teams by hand.",
        "Business justification: three strategic accounts (a top-five US retail bank, a European telecom "
        "operator and a US federal agency) run OpenShift AI as a shared internal platform and have each "
        "escalated month-end serving outages caused by one team's batch inference. Two of them made "
        "per-project quotas a condition of their next renewal (combined annual subscription value above "
        "USD 4 million), and the federal agency's chargeback policy requires metered, capped usage per "
        "project. Competing managed platforms already offer per-project quotas, which field teams cite as a "
        "reason for losing two evaluations this year. It supports the product strategy of OpenShift AI as a "
        "multi-tenant enterprise AI platform.",
        "Acceptance: an administrator sets a per-project quota; requests over quota are rejected with a clear "
        "error; usage per project is visible."])


def rfe_creator(ctx, case, keys, rfe_type=None):
    """One rfe-creator pass in its own clone: bootstrap, auto-fix on explicit ids, submit."""
    path, _ = clone(ctx, "rfe-creator", "main", label=f"rfe-creator-{case}")
    bin_dir = venv(ctx, path)
    assess = {"ASSESS_RFE_REPO": ASSESS_REPO, "ASSESS_RFE_REF": ASSESS_REF}
    type_flag = ["--type", rfe_type] if rfe_type else []
    rc, out, err = tool(ctx, path, bin_dir, "bash", "scripts/bootstrap.sh", *type_flag, env=assess)
    ctx.check(f"M8 {case}: rfe-creator bootstrap", rc == 0, (err or out).strip()[-300:])
    prompt = f"/rfe-auto-fix {' '.join(type_flag)} --headless {' '.join(keys)}".replace("  ", " ")
    summary = agent(ctx, f"m8-{case}-auto-fix", path, bin_dir, prompt,
                    env={**assess, "RFE_CREATOR_ENABLE_CONTEXT_HOOK": "1"})
    if summary is None:
        return None
    ctx.check(f"M8 {case}: the auto-fix agent finished cleanly", agent_ok(summary), json.dumps(summary)[:400])
    rc, out, err = tool(ctx, path, bin_dir, "python3", "scripts/submit.py", *type_flag, "--auto-approve")
    for line in (out + err).strip().splitlines()[-12:]:
        ctx.info(f"M8 {case} submit: {line[:220]}")
    ctx.check(f"M8 {case}: submit.py exits 0", rc == 0, f"rc {rc}")
    return summary


def run(ctx, chains=("initiative", "rfe")):
    """`chains` picks the chains to run (M8-rfe: the RFE chain only)."""
    # --- seed -----------------------------------------------------------------------
    ensure_outcome_type(ctx)
    outcome = ctx.create_issue("RHAISTRAT", "Outcome", OUTCOME[0], extra={"description": adf_doc(OUTCOME[1])})
    initiative = ctx.create_issue("RHAISTRAT", "Initiative", INITIATIVE[0], labels=[OPT_IN], extra={
        "description": adf_doc(INITIATIVE[1]), "priority": {"name": "Major"}, "parent": {"key": outcome}})
    rfe = ctx.create_issue("RHAIRFE", "Feature Request", RFE[0], labels=[TARGET], extra={
        "description": adf_doc(RFE[1]), "priority": {"name": "Major"}})
    ctx.info(f"seeded Outcome {outcome}, Initiative {initiative}, RFE {rfe}; agent {agent_mode()}")

    # --- 1. rfe-creator ----------------------------------------------------------------
    for case, keys, rfe_type, label in (("initiative", [initiative], "initiative", INIT_PASS),
                                        ("rfe", [rfe], None, RFE_PASS)):
        if case not in chains:
            continue
        summary = rfe_creator(ctx, case, keys, rfe_type)
        if summary is None:
            ctx.jira.request("PUT", f"/rest/api/3/issue/{keys[0]}", {"update": {"labels": [{"add": label}]}})
            ctx.info(f"M8 stub: {label} added to {keys[0]} BY HAND (synthetic)")
    init_labels, rfe_labels = ctx.labels(initiative), ctx.labels(rfe)
    ctx.info(f"M8 after rfe-creator: {initiative} {init_labels}; {rfe} {rfe_labels}")
    init_ok = "initiative" in chains and ctx.check(f"M8 rfe-creator passed the Initiative ({INIT_PASS})",
                                                   INIT_PASS in init_labels)
    rfe_ok = "rfe" in chains and ctx.check(f"M8 rfe-creator passed the RFE ({RFE_PASS})", RFE_PASS in rfe_labels)

    # --- 2. strat-creator ---------------------------------------------------------------
    ctx.arch_context()
    if init_ok:
        run_i = model_run(ctx, "m8-initiative", initiative)
        ctx.expected_fail(f"M8 the Initiative's strat-creator run validates (no {'strat-creator-auto-created'} on it)",
                          run_i.summary.get("validate_rc") != 0,
                          f"validate_rc {run_i.summary.get('validate_rc')}; rc {run_i.rc}; "
                          f"labels {ctx.labels(initiative)}", "P-15")
        ctx.info(f"M8 the Initiative chain stops at strat-creator validation (P-15); its labels "
                 f"{ctx.labels(initiative)}")
    if not rfe_ok:
        return
    shutil.rmtree(ctx.clone / "tmp", ignore_errors=True)
    run_r = model_run(ctx, "m8-rfe", rfe, strat_type="")
    ok = run_r.rc == 0 and run_r.summary.get("validate_rc") == 0
    ctx.check("M8 the RFE's strat-creator run: status 0 with a passing validation", ok,
              f"rc {run_r.rc}; summary {json.dumps(run_r.summary, sort_keys=True)[:300]}")
    feature = clone_of(ctx, rfe)
    feature_labels = ctx.labels(feature) if feature else []
    ctx.info(f"M8 Feature {feature} labels {feature_labels}")
    if not ctx.check(f"M8 strat-creator approved the RFE's Feature ({STRAT_PASS})",
                     bool(feature) and STRAT_PASS in feature_labels, f"feature {feature}; labels {feature_labels}"):
        return

    # --- 3. sign-off stand-in and consumer fields ----------------------------------------
    sign_off(ctx, "M8", [feature])
    set_target_version(ctx, "M8", [feature])
    seed_rhai(ctx, "M8")

    # --- 4. epic-creator pr-40, Feature workload ------------------------------------------
    w = Workload(ctx, "pr-40", "features", "rhaistrat-strategy")
    mark = ctx.audit_mark()
    rc, ids, err = w.intake(FEATURE_JQL, "pipeline-all-ids.txt", "--skip-if-processed")
    ctx.check("M8 epic-creator's Feature intake selects exactly the Feature", rc == 0 and ids == [feature],
              f"rc {rc}; selected {ids}")
    ctx.check("M8 intake writes nothing to Jira", not ctx.writes_since(mark))
    w.check_bodies(ids)
    summary = w.decompose("m8-decompose", FEATURE_JQL, "--skip-if-processed")
    if summary is None:
        ctx.info("M8 stub rehearsal: decompose and submit not run")
        return
    ctx.check("M8 the decompose agent finished cleanly", agent_ok(summary), str(summary)[:400])
    passing = w.passing([feature])
    if not ctx.check("M8 the Feature's decomposition passed review", passing == [feature], f"passing {passing}"):
        return
    mark = ctx.audit_mark()
    rc = w.submit(passing)
    ctx.check("M8 submit.py --workload rhaistrat-strategy exits 0", rc == 0, f"rc {rc}")
    check_epics(ctx, "M8", passing, ctx.writes_since(mark), forbidden=[initiative, outcome, rfe])
