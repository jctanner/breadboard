"""M6: epic-creator main, the control consumer (plan Phase 3, M6a and M6b).

Starts from the FX snapshot (run-model-scenario start_from=<FX snapshot>).
epic-creator main has no workloads and no JQL of its own; production runs
it with the Feature query (epics.FEATURE_JQL) and --skip-if-has-epics.

M6a, intake (no model, no Jira writes):
  - fetch_strategy.py fetch with the production Feature JQL selects exactly
    the approved Features, and no Initiative; each strat-task holds the
    Feature's strategy attachment;
  - recorded, not pinned: the untyped path given a JQL without an issue-type
    clause (a copy of the clone, so the real run is unaffected). Main has no
    type filter and its attachment regex matches any RHAISTRAT-*-strategy.md,
    so it is expected to take the Initiatives too.
M6b, decompose (the model): /epic-decompose --jql <Feature JQL>
  --skip-if-has-epics --headless with real review and real components, then
  scripts/submit.py on the sources whose review passed. Checked: Epics in
  RHAI parented on each Feature, Blocks links among them, the processed
  label, and no write to any Initiative. A source whose review did not pass
  is reported (submit refuses it) and fails the scenario: the plan wants
  Features that decompose.

Intake writes nothing, so M6a and M6b share one restore (the plan's
"restored" between them is a no-op here; the check below proves it).
"""

import subprocess

from model_runs import agent as agent_mode
from epics import FEATURE_JQL, UNTYPED_JQL, Workload, check_epics
from tools import agent_ok, jql_keys, read_ids, tool

SKIP = "--skip-if-has-epics"


def run(ctx):
    features = sorted(jql_keys(ctx, "project = RHAISTRAT AND issuetype = Feature AND labels = strat-creator-human-sign-off"))
    initiatives = sorted(jql_keys(ctx, "project = RHAISTRAT AND issuetype = Initiative"))
    ctx.info(f"M6 on the fixture: approved Features {features}; Initiatives {initiatives}; agent {agent_mode()}")
    if not ctx.check("M6 the fixture has approved Features", bool(features)):
        return

    main = Workload(ctx, "main", "main")

    # --- M6a: intake -----------------------------------------------------------
    mark = ctx.audit_mark()
    rc, ids, err = main.intake(FEATURE_JQL, "pipeline-all-ids.txt", SKIP)
    ctx.check("M6a the production Feature JQL selects exactly the approved Features", rc == 0 and ids == features,
              f"rc {rc}; selected {ids}")
    ctx.check("M6a no Initiative is selected", not set(ids) & set(initiatives))
    main.check_bodies(ids)

    probe = main.path.parent / "epic-creator-main-untyped"
    subprocess.run(["rm", "-rf", str(probe)], check=True)
    subprocess.run(["cp", "-a", str(main.path), str(probe)], check=True)
    # In the copy's own directory: intake writes artifacts/ relative to it.
    rc, out, err = tool(ctx, probe, main.bin, "python3", "scripts/fetch_strategy.py", "fetch", UNTYPED_JQL,
                        "--ids-file", "tmp/untyped-ids.txt", SKIP)
    untyped = read_ids(probe / "tmp/untyped-ids.txt")
    ctx.info(f"M6a recorded: the untyped path with no issue-type clause selects {untyped} (rc {rc}); "
             f"Initiatives among them: {sorted(set(untyped) & set(initiatives))}")
    ctx.check("M6a intake writes nothing to Jira", not ctx.writes_since(mark), ctx.describe(ctx.writes_since(mark)))

    # --- M6b: decompose and submit ---------------------------------------------------
    summary = main.decompose("m6-decompose", FEATURE_JQL, SKIP)
    if summary is None:
        ctx.info("M6b stub rehearsal: decompose and submit not run")
        return
    ctx.check("M6b the decompose agent finished cleanly", agent_ok(summary), str(summary)[:400])
    passing = main.passing(features)
    ctx.check("M6b every approved Feature's decomposition passed review", passing == features,
              f"passing {passing} of {features}")
    if not passing:
        return
    mark = ctx.audit_mark()
    rc = main.submit(passing)
    ctx.check("M6b submit.py exits 0", rc == 0, f"rc {rc}")
    check_epics(ctx, "M6b", passing, ctx.writes_since(mark), forbidden=initiatives)
