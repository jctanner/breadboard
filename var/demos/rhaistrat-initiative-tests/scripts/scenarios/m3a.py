"""M3a: an Initiative batch with a mid-run description edit (plan Phase 3).

run-strat.sh strat-batch (STRAT_TYPE=initiative-strategy) over four seeded
Initiatives in mixed states, with the real agent (or the stub to rehearse):
  - two new ones; one of them is edited at the pause;
  - one with an earlier strategy attachment whose SME section is empty;
  - one with strat-creator-human-sign-off: discovered, never acquired.
Every Initiative is seeded with strat-creator-auto-created (P-15), and no
attachment holds SME text (F2 would stop create), as in M1.

The run pauses at its push (model_runs.start_batch: the rendezvous hook for
claude, the fixture's pause for the stub). There the scenario writes SME
text into the edited Initiative's description and acks. Expected (#93
recovery): only that ticket is deferred, for its live input change; the two
others are pushed and reviewed (any verdict a model gives); the run
validates and exits 0; the sign-off Initiative is untouched.
"""

import json

from d10b import SME, edited_description
from model_runs import agent, settings_passed, start_batch
from strat_runs import (VALIDATION_PASS, check_batch_locks, newest_strategy, pause_dir, progress, result,
                        run_record, seed_initiative, strategy_attachment, tail, ticket_snapshot, upload_strategy,
                        wait_for_pause)

VERDICTS = {"strat-creator-rubric-pass", "strat-creator-needs-attention"}


def run(ctx):
    created = ["strat-creator-auto-created"]
    edited = seed_initiative(ctx, "M3a Initiative edited mid-batch: shared GPU quota dashboards", labels=created)
    fresh = seed_initiative(ctx, "M3a Initiative: model registry lineage export", labels=created)
    attached = seed_initiative(ctx, "M3a Initiative with an earlier draft: offline batch inference", labels=created)
    signoff = seed_initiative(ctx, "M3a Initiative waiting for sign-off",
                              labels=created + ["strat-creator-human-sign-off"])
    upload_strategy(ctx, attached, strategy_attachment())  # an earlier draft, empty SME section
    signoff_before = ticket_snapshot(ctx, signoff)
    ctx.info(f"seeded {edited} (edited), {fresh}, {attached} (earlier attachment), {signoff} (sign-off); "
             f"agent {agent()}")

    rendezvous = pause_dir(ctx, "m3a")
    thread, holder = start_batch(ctx, "m3a", rendezvous)
    paused = wait_for_pause(rendezvous, thread, timeout=3 * 60 * 60)
    if not ctx.check("M3a the run paused at its push", paused is not None,
                     "" if paused else "the run ended before pausing" if not thread.is_alive() else "timed out"):
        (rendezvous / "ack").write_text("abort\n")
        thread.join(timeout=3600)
        return
    ctx.info(f"paused: {paused}")

    before = ticket_snapshot(ctx, edited)
    r = ctx.jira.request("PUT", f"/rest/api/3/issue/{edited}", {"fields": {"description": edited_description(before["description"])}})
    after_edit = ticket_snapshot(ctx, edited)
    ctx.check("M3a the description edit was saved with its SME text",
              r.status in (200, 204) and SME in json.dumps(after_edit["description"]), f"HTTP {r.status}")
    (rendezvous / "ack").write_text("description edited\n")
    thread.join(timeout=3 * 60 * 60)
    run = holder.get("run")
    if not ctx.check("M3a the run finished", run is not None, repr(holder.get("error"))):
        return
    ctx.check("M3a run-strat.sh gave the agent the rendezvous settings (--settings)", settings_passed(run, rendezvous))

    saved, res = progress(run), result(run)
    deferred = {v["key"]: v["reason"] for v in saved.get("deferred") or []}
    acquired = run_record(run).get("acquired_keys") or []
    ctx.info(f"M3a: acquired {acquired}; deferred {deferred}; push {saved.get('push')}; result action "
             f"{res.get('action')} deferred {res.get('deferred')} errors {res.get('errors')}; summary {run.summary}")
    ctx.check("M3a acquired the three open Initiatives, not the sign-off one",
              sorted(acquired) == sorted([edited, fresh, attached]), f"acquired {acquired}")
    ctx.check(f"M3a only {edited} is deferred, for its live input change",
              list(deferred) == [edited] and "live RFE inputs changed" in deferred.get(edited, ""), f"deferred {deferred}")
    ctx.check("M3a the push covered the two unaffected Initiatives",
              sorted((saved.get("push") or {}).get("strategies") or []) == sorted([fresh, attached]),
              f"push {saved.get('push')}")
    reviewed = sorted(s["strat"] for s in res.get("strategies") or [])
    ctx.check("M3a the result: the two others reviewed, the edited one listed as deferred",
              res.get("action") == "completed" and reviewed == sorted([fresh, attached])
              and [v["key"] for v in res.get("deferred") or []] == [edited],
              f"action {res.get('action')}; reviewed {reviewed}; deferred {res.get('deferred')}")
    validation = run.text("validation.txt")
    ctx.check("M3a validation passed", run.summary.get("validate_rc") == 0 and VALIDATION_PASS in validation,
              validation.strip().replace("\n", " | ")[-500:])
    ok = run.rc == 0 and run.summary.get("post_rc") == 0
    ctx.check("M3a run status 0, post-script passed", ok, f"rc {run.rc}; summary {run.summary}" + ("" if ok else f"; {tail(run, 8)}"))

    now = ticket_snapshot(ctx, edited)
    ctx.check(f"M3a {edited}: the edited description is left as written", now["description"] == after_edit["description"])
    ctx.check(f"M3a {edited}: no strategy pushed, not reviewed",
              not any(a["filename"].endswith(("-strategy.md", "-review.md")) for a in now["attachments"])
              and not (VERDICTS | {"strat-creator-auto-refined"}) & set(now["labels"]),
              f"labels {now['labels']}; attachments {[a['filename'] for a in now['attachments']]}")
    for key in (fresh, attached):
        labels = set(ctx.labels(key))
        _, text = newest_strategy(ctx, key)
        ctx.check(f"M3a {key}: pushed and reviewed (strategy attachment, auto-refined, one verdict)",
                  bool(text) and "strat-creator-auto-refined" in labels and len(VERDICTS & labels) == 1,
                  f"labels {sorted(labels)}")
        ctx.info(f"M3a {key}: verdict {sorted(VERDICTS & labels)}; strategy {len(text)} chars")
    ctx.check(f"M3a {signoff}: the sign-off Initiative is untouched", ticket_snapshot(ctx, signoff) == signoff_before)
    check_batch_locks(ctx, run, [edited, fresh, attached])
