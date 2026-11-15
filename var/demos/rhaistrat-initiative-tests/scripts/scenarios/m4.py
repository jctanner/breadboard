"""M4: an RFE batch and an Initiative batch on the shared project, overlapping.

One reset, then two run-strat.sh strat-batch runs started together, with
the real agent (or the stub to rehearse):
  - the RFE batch (STRAT_TYPE empty) over two seeded RHAIRFEs, which it
    clones into RHAISTRAT Features;
  - the Initiative batch (initiative-strategy) over two seeded RHAISTRAT
    Initiatives (strat-creator-auto-created seeded, P-15; no SME text, F2).
Each run has its own work directory and clones, so they share only Jira.

Checked as D8, adapted to overlap (Codex review F4):
  - both runs validate and exit 0, and each acquired exactly its own
    tickets: the Initiative batch's discovery (issue type Initiative) never
    picks up the Features the RFE batch is creating in the same project,
    and the RFE batch never touches an Initiative;
  - every audited write names a seeded ticket or a Feature cloned from one
    of the RFEs (writes interleave, so this is checked for the union);
  - afterwards no ticket carries a processing or owner label (both lock
    sets released), Initiatives have no Cloners links, each RFE has its
    Feature, and every ticket has its strategy and one verdict.
"""

import json

from d4 import clone_of
from model_runs import agent, start_batch
from strat_runs import check_batch_locks, run_record, seed_initiative, seed_rfe, write_keys

VERDICTS = {"strat-creator-rubric-pass", "strat-creator-needs-attention"}


def run(ctx):
    rfes = [seed_rfe(ctx, "M4 RFE: notebook image provenance reports"),
            seed_rfe(ctx, "M4 RFE: per-namespace serving quotas")]
    initiatives = [seed_initiative(ctx, "M4 Initiative: cross-cluster model catalog", labels=["strat-creator-auto-created"]),
                   seed_initiative(ctx, "M4 Initiative: evaluation results retention policy",
                                   labels=["strat-creator-auto-created"])]
    ctx.info(f"seeded RFEs {rfes}, Initiatives {initiatives}; agent {agent()}")

    mark = ctx.audit_mark()
    rfe_thread, rfe_holder = start_batch(ctx, "m4-rfe", strat_type="")
    init_thread, init_holder = start_batch(ctx, "m4-initiative")
    rfe_thread.join(timeout=4 * 60 * 60)
    init_thread.join(timeout=4 * 60 * 60)
    writes = ctx.writes_since(mark)
    runs = {"rfe": rfe_holder.get("run"), "initiative": init_holder.get("run")}
    for name, holder in (("rfe", rfe_holder), ("initiative", init_holder)):
        if not ctx.check(f"M4 the {name} batch finished", runs[name] is not None, repr(holder.get("error"))):
            return

    for name, own in (("rfe", rfes), ("initiative", initiatives)):
        run = runs[name]
        acquired = run_record(run).get("acquired_keys") or []
        ctx.check(f"M4 {name} batch: run status 0 with a passing validation",
                  run.rc == 0 and run.summary.get("validate_rc") == 0, f"rc {run.rc}; summary {json.dumps(run.summary)[:300]}")
        ctx.check(f"M4 {name} batch acquired exactly its own tickets", sorted(acquired) == sorted(own),
                  f"acquired {acquired}")
        check_batch_locks(ctx, run, own)

    features = {rfe: clone_of(ctx, rfe) for rfe in rfes}
    ctx.check("M4 each RFE was cloned into its own Feature",
              all(features.values()) and len(set(features.values())) == len(rfes), f"features {features}")
    allowed = set(rfes) | set(initiatives) | {f for f in features.values() if f} | {"<create>"}
    touched = write_keys(writes)
    foreign = sorted(set(touched) - allowed)
    ctx.check("M4 every write names a seeded ticket or a Feature cloned from one", not foreign,
              f"foreign {foreign}: {[touched[k][:2] for k in foreign]}")
    ctx.info(f"M4 writes: {len(writes)}; per ticket {json.dumps({k: len(v) for k, v in sorted(touched.items())})}")

    for key in initiatives:
        f = ctx.jira.request("GET", f"/rest/api/3/issue/{key}?fields=issuelinks,labels").json["fields"]
        links = [link.get("type", {}).get("name") for link in f.get("issuelinks") or []]
        labels = set(f["labels"])
        ctx.check(f"M4 Initiative {key}: no Cloners link, strategy reviewed with one verdict",
                  "Cloners" not in links and "strat-creator-auto-refined" in labels and len(VERDICTS & labels) == 1,
                  f"links {links}; labels {sorted(labels)}")
    for rfe, feature in features.items():
        if feature:
            labels = set(ctx.labels(feature))
            ctx.check(f"M4 Feature {feature} (from {rfe}): strategy reviewed with one verdict",
                      "strat-creator-auto-refined" in labels and len(VERDICTS & labels) == 1, f"labels {sorted(labels)}")
    for key in rfes + initiatives + [f for f in features.values() if f]:
        leftover = [x for x in ctx.labels(key) if x == "strat-creator-processing" or x.startswith("strat-creator-owner-")]
        ctx.check(f"M4 {key}: no processing or owner label left", not leftover, f"{leftover}")
