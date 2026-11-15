"""D8: one shared RHAISTRAT project, three sequential batches from one reset.

Where it sits: Phase 2 scenario D8 (.ledger/plans/initiative-strategy-test-plan.md),
run by run.py after the coordinator's (single) Jira reset. Three run-strat.sh
strat-batch runs, one after the other, with the stub claude and the fixture
producer (strat_runs.py), live against the emulator. No model.
  1. rfe-1   an RFE batch (STRAT_TYPE empty, rfe-strategy): discovery from
             config/pipeline-settings.yaml over two seeded RHAIRFEs; each is
             cloned into a RHAISTRAT Feature (Path B)
  2. init    an Initiative batch (STRAT_TYPE=initiative-strategy, type-default
             discovery, no CONFIG_FILE) over two seeded Initiatives, which
             carry strat-creator-auto-created so validation can pass (P-15)
  3. rfe-2   a second RFE batch, after a third RHAIRFE is seeded: the first
             two RFEs, already done, are not acquired again
Production runs one batch job per type, sharing only the RHAISTRAT project
their writes land in (plan, "Batch model"); this checks that sharing:
  - each run's audited writes name only its own tickets (its acquired
    inputs and the strategies its result lists; for RFE runs, one issue
    create per clone);
  - after each later run, every earlier Feature, RFE and Initiative keeps
    its labels, links, attachments and comments exactly.
The Initiatives are seeded before the first run, so an RFE run could reach
them if anything crossed over.

Writes: the seeded RFEs and Initiatives; through strat-creator, the Feature
clones and everything the three runs write.
"""

from strat_runs import (RFE_LABELS, check_batch_locks, result, run_record, run_strat, seed_initiative, seed_rfe, tail,
                        ticket_snapshot, write_keys)

KEPT = ("labels", "links", "attachments", "comments")


def batch(ctx, case, strat_type, expect_acquired):
    """One batch run; checks its own outcome and returns (run, its own tickets, its writes)."""
    mark = ctx.audit_mark()
    run = run_strat(ctx, case, "", agent="strat-batch", strat_type=strat_type)
    writes = ctx.writes_since(mark)
    record = run_record(run)
    acquired = record.get("acquired_keys") or []
    ctx.info(f"{case}: input {record.get('input_keys')}, acquired {acquired}, skipped {record.get('skipped')}")
    ctx.check(f"D8 {case}: acquired exactly {sorted(expect_acquired)}", sorted(acquired) == sorted(expect_acquired),
              f"acquired {acquired}")
    ok = run.rc == 0 and run.summary.get("validate_rc") == 0 and run.summary.get("post_rc") == 0
    ctx.check(f"D8 {case}: run status 0 with a passing validation and post-script", ok,
              f"rc {run.rc}; summary {run.summary}" + ("" if ok else f"; {tail(run, 8)}"))
    res = result(run)
    pairs = [(s["rfe"], s["strat"]) for s in res.get("strategies") or []]
    ctx.check(f"D8 {case}: every acquired ticket reviewed (approve)",
              sorted(r for r, _ in pairs) == sorted(acquired)
              and all(s["recommendation"] == "approve" for s in res.get("strategies") or []),
              f"strategies {res.get('strategies')}; errors {res.get('errors')}")
    check_batch_locks(ctx, run, acquired)
    own = set(acquired) | {s for _, s in pairs}
    touched = write_keys(writes)
    ctx.info(f"{case}: writes by key { {k: len(v) for k, v in touched.items()} }")
    foreign = sorted(set(touched) - own - {"<create>"})
    ctx.check(f"D8 {case}: writes only on its own tickets {sorted(own)}", not foreign,
              f"other keys {foreign}: {[touched[k][:3] for k in foreign]}")
    creates = len(touched.get("<create>", []))
    clones = len([1 for r, s in pairs if r != s])
    ctx.check(f"D8 {case}: one issue create per clone ({clones})", creates == clones, f"{creates} create(s)")
    return run, own


def unchanged(ctx, case, snapshots):
    """Every ticket in snapshots keeps its labels, links, attachments and comments."""
    for key, before in snapshots.items():
        now = ticket_snapshot(ctx, key)
        changed = [part for part in KEPT if now[part] != before[part]]
        ctx.check(f"D8 after {case}: {key} keeps its labels, links, attachments and comments", not changed,
                  f"changed {changed}")


def run(ctx):
    rfes = [seed_rfe(ctx, f"D8 RFE {n}") for n in (1, 2)]
    initiatives = [seed_initiative(ctx, f"D8 Initiative {n}", labels=["strat-creator-auto-created"]) for n in (1, 2)]
    ctx.info(f"seeded RFEs {rfes} ({', '.join(RFE_LABELS)}) and Initiatives {initiatives}")

    # 1. The first RFE batch. The Initiatives must come through untouched.
    seen = {key: ticket_snapshot(ctx, key) for key in initiatives}
    _, own = batch(ctx, "rfe-1", "", rfes)
    unchanged(ctx, "rfe-1", seen)
    features = sorted(own - set(rfes))
    ctx.check("D8 rfe-1: two Features cloned", len(features) == 2, f"features {features}")

    # 2. The Initiative batch. The RFEs and their Features must come through untouched.
    seen = {key: ticket_snapshot(ctx, key) for key in rfes + features}
    _, own = batch(ctx, "init", "initiative-strategy", initiatives)
    ctx.check("D8 init: the Initiatives are their own strategies", own == set(initiatives), f"own {sorted(own)}")
    unchanged(ctx, "init", seen)

    # 3. The second RFE batch, over a newly seeded RFE. Everything earlier stays.
    third = seed_rfe(ctx, "D8 RFE 3")
    ctx.info(f"seeded {third} for the second RFE batch")
    seen = {key: ticket_snapshot(ctx, key) for key in rfes + features + initiatives}
    _, own = batch(ctx, "rfe-2", "", [third])
    unchanged(ctx, "rfe-2", seen)
    ctx.check("D8 rfe-2: one new Feature cloned", len(own - {third}) == 1 and not (own & set(features)),
              f"own {sorted(own)}")
