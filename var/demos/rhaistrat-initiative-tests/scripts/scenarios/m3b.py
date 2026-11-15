"""M3b: an Initiative batch with a mid-run SME attachment edit (expected-fail).

The same four Initiatives as M3a, from their own seed, with the real agent
(or the stub to rehearse). At the pause, one acquired Initiative gets a newer
same-name {key}-strategy.md whose SME section has text, and the scenario
checks it is the newest before acking.

Pinned (F2/M2, as D10): the unchanged local artifact's push raises
`ValueError: freshness: managed pipeline cannot edit SME input` instead of
deferring that ticket (StaleTicket). The partial state of every ticket is
recorded: which strategies were pushed, which were reviewed, the labels,
and whether the SME edit is still the newest attachment.
"""

from d10 import RAISED, SME
from model_runs import agent, settings_passed, start_batch
from strat_runs import (check_batch_locks, newest_strategy, pause_dir, progress, result, run_record, seed_initiative,
                        stderr_lines, strategy_attachment, ticket_snapshot, upload_strategy, wait_for_pause)

VERDICTS = {"strat-creator-rubric-pass", "strat-creator-needs-attention"}


def run(ctx):
    created = ["strat-creator-auto-created"]
    edited = seed_initiative(ctx, "M3b Initiative whose SME input changes mid-batch: shared GPU quota dashboards",
                             labels=created)
    fresh = seed_initiative(ctx, "M3b Initiative: model registry lineage export", labels=created)
    attached = seed_initiative(ctx, "M3b Initiative with an earlier draft: offline batch inference", labels=created)
    signoff = seed_initiative(ctx, "M3b Initiative waiting for sign-off",
                              labels=created + ["strat-creator-human-sign-off"])
    upload_strategy(ctx, attached, strategy_attachment())
    ctx.info(f"seeded {edited} (SME edit), {fresh}, {attached} (earlier attachment), {signoff} (sign-off); "
             f"agent {agent()}")

    rendezvous = pause_dir(ctx, "m3b")
    thread, holder = start_batch(ctx, "m3b", rendezvous)
    paused = wait_for_pause(rendezvous, thread, timeout=3 * 60 * 60)
    if not ctx.check("M3b the run paused at its push", paused is not None,
                     "" if paused else "the run ended before pausing" if not thread.is_alive() else "timed out"):
        (rendezvous / "ack").write_text("abort\n")
        thread.join(timeout=3600)
        return

    newer = upload_strategy(ctx, edited, strategy_attachment(SME))
    newest, text = newest_strategy(ctx, edited)
    ctx.check("M3b the newer SME attachment is the newest, with its text",
              newest is not None and newest["id"] == newer["id"] and SME in text, f"newest {newest and newest['id']}")
    (rendezvous / "ack").write_text("attachment edited\n")
    thread.join(timeout=3 * 60 * 60)
    run = holder.get("run")
    if not ctx.check("M3b the run finished", run is not None, repr(holder.get("error"))):
        return
    ctx.check("M3b run-strat.sh gave the agent the rendezvous settings (--settings)", settings_passed(run, rendezvous))

    saved, res = progress(run), result(run)
    deferred = {v["key"]: v["reason"] for v in saved.get("deferred") or []}
    # The push runs as a Bash call inside a step agent with claude (its output
    # is in the stream), or in the fixture with the stub (its stderr).
    stream = run.text("output.jsonl") + run.text("claude-stderr.log")
    # With claude the push runs inside a Workflow step agent, whose output is
    # only in its own transcript (run-strat.sh archives agent-transcripts/).
    transcripts = run.iteration / "agent-transcripts"
    if transcripts.is_dir():
        stream += "".join(p.read_text(errors="replace") for p in transcripts.rglob("*.jsonl"))
    raised_value_error = RAISED in stream
    ctx.info(f"M3b: acquired {run_record(run).get('acquired_keys')}; deferred {deferred}; push {saved.get('push')}; "
             f"result action {res.get('action')} errors {(res.get('errors') or [])[:4]}; summary {run.summary}")
    for line in stderr_lines(run, RAISED, "StaleTicket", "deferred", "push failed")[:6]:
        ctx.info(f"M3b agent: {line[:300]}")
    ctx.expected_fail(f"M3b an attachment SME edit defers only {edited} (StaleTicket) and the batch completes",
                      not (list(deferred) == [edited] and res.get("action") == "completed"),
                      f"ValueError '{RAISED}' seen: {raised_value_error}; deferred {deferred}; result "
                      f"{res.get('action')}; run exit {run.rc}", "F2/M2")

    # The partial state, per ticket.
    for key in (edited, fresh, attached, signoff):
        labels = sorted(ctx.labels(key))
        snap = ticket_snapshot(ctx, key)
        names = [a["filename"] for a in snap["attachments"]]
        ctx.info(f"M3b {key}: labels {labels}; attachments {names}")
    newest, text = newest_strategy(ctx, edited)
    ctx.check(f"M3b {edited}: the SME edit is still the newest attachment",
              newest is not None and newest["id"] == newer["id"] and SME in text)
    check_batch_locks(ctx, run, [edited, fresh, attached])
