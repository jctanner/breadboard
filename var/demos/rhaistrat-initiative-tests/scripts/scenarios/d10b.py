"""D10b: an SME edit in one Initiative's description during a batch (#93 recovery).

Where it sits: Phase 2 scenario D10b (.ledger/plans/initiative-strategy-test-plan.md),
run by run.py after the coordinator's Jira reset. One run-strat.sh
strat-batch run (STRAT_TYPE=initiative-strategy) over two new Initiatives,
with the stub claude and the fixture producer pausing between refine and
push (--pause-before-push), as D10 does. No model.

Both Initiatives carry strat-creator-auto-created so validation can pass
(P-15). At the pause, this scenario adds a Staff Engineer / SME Input
section to the *description* of one of them (edited), checks it reads back,
and acks. The description is a live input of an Initiative (strat_freshness
RFE_FIELDS), so strat-creator's batch recovery (CLAUDE.md "Freshness on
recovery", README "Input changes during a batch") must:
  - defer only the edited ticket (StaleTicket, reason "live RFE inputs
    changed"): not pushed, not reviewed, listed under the result's deferred,
    its edited description left as the person wrote it, its lock released;
  - complete the other ticket (kept): pushed, reviewed, auto-refined and
    rubric-pass, its strategy attachment;
  - pass validation and the post-script (run status 0).
Must pass; anything else is recorded exactly.

Writes: the two seeded Initiatives and the description edit; through
strat-creator, the locks, and the kept ticket's strategy, review and labels.
"""

import json

from strat_runs import (VALIDATION_PASS, check_batch_locks, newest_strategy, pause_dir, progress, result, run_record,
                        seed_initiative, start_strat, stderr_lines, tail, ticket_snapshot, wait_for_pause)

SME = "SME correction during the batch: the Initiative must reuse the existing pipelines runtime."


def edited_description(description):
    """The seeded ADF description plus a Staff Engineer / SME Input heading and paragraph."""
    doc = json.loads(json.dumps(description))
    doc["content"] += [
        {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "Staff Engineer / SME Input"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": SME}]}]
    return doc


def run(ctx):
    edited = seed_initiative(ctx, "D10b Initiative edited mid-batch", labels=["strat-creator-auto-created"])
    kept = seed_initiative(ctx, "D10b Initiative left alone", labels=["strat-creator-auto-created"])
    ctx.info(f"seeded {edited} (to be edited) and {kept}")

    rendezvous = pause_dir(ctx, "d10b")
    thread, holder = start_strat(ctx, "d10b", "", agent="strat-batch",
                                 fixture_args=["--pause-before-push", str(rendezvous), "--pause-timeout", "600"])
    paused = wait_for_pause(rendezvous, thread)
    if not ctx.check("D10b the fixture paused before the push", paused is not None,
                     "" if paused else "the run ended before pausing" if not thread.is_alive() else "timed out"):
        (rendezvous / "ack").write_text("abort\n")
        thread.join(timeout=900)
        return
    ctx.info(f"paused: {paused}")
    ctx.check("D10b both Initiatives were created and refined before the pause",
              sorted(p["strat"] for p in paused.get("strategies") or []) == sorted([edited, kept]),
              f"strategies {paused.get('strategies')}")

    # At the pause: the SME edit goes into one ticket's description.
    before = ticket_snapshot(ctx, edited)
    new_description = edited_description(before["description"])
    r = ctx.jira.request("PUT", f"/rest/api/3/issue/{edited}", {"fields": {"description": new_description}})
    after_edit = ticket_snapshot(ctx, edited)
    ctx.check("D10b the description edit was saved with its SME text",
              r.status in (200, 204) and SME in json.dumps(after_edit["description"]), f"HTTP {r.status}")
    (rendezvous / "ack").write_text("description edited\n")
    thread.join(timeout=1500)
    run = holder.get("run")
    if not ctx.check("D10b the run finished", run is not None, repr(holder.get("error"))):
        return

    for line in stderr_lines(run, "deferred", "StaleTicket", "ERROR", "[SKIP]", "failed ")[:8]:
        ctx.info(f"D10b agent: {line[:400]}")
    saved, res = progress(run), result(run)
    deferred = {v["key"]: v["reason"] for v in saved.get("deferred") or []}
    ctx.info(f"D10b: acquired {run_record(run).get('acquired_keys')}; progress deferred {deferred}; push "
             f"{saved.get('push')}; result action {res.get('action')} deferred {res.get('deferred')} "
             f"errors {res.get('errors')}; summary {run.summary}")
    ctx.check(f"D10b only {edited} is deferred, for its live input change",
              list(deferred) == [edited] and "live RFE inputs changed" in deferred.get(edited, ""),
              f"deferred {deferred}")
    ctx.check(f"D10b the push covered {kept} only", (saved.get("push") or {}).get("strategies") == [kept],
              f"push {saved.get('push')}")
    verdicts = {s["strat"]: s["recommendation"] for s in res.get("strategies") or []}
    ctx.check(f"D10b the result: {kept} reviewed (approve), {edited} listed as deferred",
              res.get("action") == "completed" and verdicts == {kept: "approve"}
              and [v["key"] for v in res.get("deferred") or []] == [edited],
              f"action {res.get('action')}; strategies {verdicts}; deferred {res.get('deferred')}")
    validation = run.text("validation.txt")
    ctx.check("D10b validation passed", run.summary.get("validate_rc") == 0 and VALIDATION_PASS in validation,
              validation.strip().replace("\n", " | ")[-500:])
    ok = run.rc == 0 and run.summary.get("post_rc") == 0
    ctx.check("D10b run status 0, post-script passed", ok, f"rc {run.rc}; summary {run.summary}"
              + ("" if ok else f"; {tail(run, 8)}"))

    # Ticket state.
    now = ticket_snapshot(ctx, edited)
    ctx.check(f"D10b {edited}: the edited description is left as written", now["description"] == after_edit["description"])
    ctx.check(f"D10b {edited}: no strategy pushed, not reviewed, no auto-refined or rubric-pass",
              not any(a["filename"].endswith(("-strategy.md", "-review.md")) for a in now["attachments"])
              and not {"strat-creator-auto-refined", "strat-creator-rubric-pass"} & set(now["labels"]),
              f"labels {now['labels']}; attachments {[a['filename'] for a in now['attachments']]}")
    labels = ctx.labels(kept)
    _, text = newest_strategy(ctx, kept)
    ctx.check(f"D10b {kept}: pushed and reviewed (strategy attachment, auto-refined, rubric-pass)",
              "deterministic fixture strategy" in text
              and {"strat-creator-auto-refined", "strat-creator-rubric-pass"} <= set(labels), f"labels {labels}")
    check_batch_locks(ctx, run, [edited, kept])
