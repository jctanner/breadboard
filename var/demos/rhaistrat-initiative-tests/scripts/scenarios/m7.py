"""M7: epic-creator PR #40, the Initiative consumer (plan Phase 3, M7a and M7b).

Starts from the FX snapshot. Two workloads, as two production jobs would run
them, each in its own fresh clone and working directory (P-21):

  - features:    pr-40, --workload rhaistrat-strategy, the production
                 Feature JQL (as main's);
  - initiatives: test/initiative/pr-40/initiatives-in-rhaistrat (the
                 Initiative workload bound to RHAISTRAT, P-12),
                 --workload rhai-initiative, docs/workload-intake.md's JQL.

M7a, intake (no model, no Jira writes):
  - each workload selects exactly its own approved tickets;
  - each strat-task holds the ticket's strategy attachment (the typed path
    also checks frontmatter `type` against the workload's handoff type);
  - unpatched pr-40 with --workload rhai-initiative on the same RHAISTRAT
    Initiatives refuses them: pinned P-12 (an expected failure, not a pass).
M7b, decompose (the model), one agent per workload in its own directory:
  /epic-decompose --jql <its JQL> --workload <W> --skip-if-processed
  --headless, then scripts/submit.py --workload <W> on the sources whose
  review passed. Checked per workload: Epics in RHAI parented on the source
  (the Feature, or the Initiative itself), Blocks links among them, the
  processed label, and no write to the other workload's tickets.
"""

from model_runs import agent as agent_mode
from epics import FEATURE_JQL, INITIATIVE_JQL, Workload, check_epics
from tools import agent_ok, jql_keys

SKIP = "--skip-if-processed"
PATCHED = "test/initiative/pr-40/initiatives-in-rhaistrat"


def run(ctx):
    features = sorted(jql_keys(ctx, "project = RHAISTRAT AND issuetype = Feature AND labels = strat-creator-human-sign-off"))
    initiatives = sorted(jql_keys(ctx, "project = RHAISTRAT AND issuetype = Initiative AND labels = strat-creator-human-sign-off"))
    ctx.info(f"M7 on the fixture: approved Features {features}; approved Initiatives {initiatives}; agent {agent_mode()}")
    if not ctx.check("M7 the fixture has approved Features and Initiatives", bool(features) and bool(initiatives)):
        return

    lanes = {"features": (Workload(ctx, "pr-40", "features", "rhaistrat-strategy"), FEATURE_JQL, features, initiatives),
             "initiatives": (Workload(ctx, PATCHED, "initiatives", "rhai-initiative"), INITIATIVE_JQL, initiatives,
                             features)}

    # --- M7a: intake per workload -------------------------------------------------
    mark = ctx.audit_mark()
    for name, (w, jql, own, other) in lanes.items():
        rc, ids, err = w.intake(jql, "pipeline-all-ids.txt", SKIP)
        ctx.check(f"M7a {name} ({w.branch}, --workload {w.workload}) selects exactly its approved tickets",
                  rc == 0 and ids == own, f"rc {rc}; selected {ids}; {err.strip()[-200:]}")
        ctx.check(f"M7a {name}: nothing of the other workload is selected", not set(ids) & set(other))
        w.check_bodies(ids)

    unpatched = Workload(ctx, "pr-40", "initiatives-unpatched", "rhai-initiative")
    rc, ids, err = unpatched.intake(INITIATIVE_JQL, "pipeline-all-ids.txt", SKIP)
    ctx.expected_fail("M7a unpatched pr-40 --workload rhai-initiative selects the RHAISTRAT Initiatives",
                      ids != initiatives, f"rc {rc}; selected {ids}; {err.strip()[-200:]}", "P-12")
    ctx.check("M7a intake writes nothing to Jira", not ctx.writes_since(mark), ctx.describe(ctx.writes_since(mark)))

    # --- M7b: decompose and submit per workload -----------------------------------------
    for name, (w, jql, own, other) in lanes.items():
        summary = w.decompose(f"m7-{name}-decompose", jql, SKIP)
        if summary is None:
            ctx.info(f"M7b {name}: stub rehearsal, decompose and submit not run")
            continue
        ctx.check(f"M7b {name}: the decompose agent finished cleanly", agent_ok(summary), str(summary)[:400])
        passing = w.passing(own)
        ctx.check(f"M7b {name}: every approved source's decomposition passed review", passing == own,
                  f"passing {passing} of {own}")
        if not passing:
            continue
        mark = ctx.audit_mark()
        rc = w.submit(passing)
        ctx.check(f"M7b {name}: submit.py --workload {w.workload} exits 0", rc == 0, f"rc {rc}")
        check_epics(ctx, f"M7b {name}", passing, ctx.writes_since(mark), forbidden=other)
