"""D10: an SME edit in a newer strategy attachment during a run (F2/M2 pin).

Where it sits: Phase 2 scenario D10 (.ledger/plans/initiative-strategy-test-plan.md),
run by run.py after the coordinator's Jira reset. One run-strat.sh
strat-single run (STRAT_TYPE=initiative-strategy) with the stub claude and
the fixture producer, which pauses between refine and push
(--pause-before-push): the stub-level analogue of the plan's rendezvous.
No model.

The Initiative is seeded with strat-creator-auto-created (P-15) and an
earlier {key}-strategy.md whose SME section is empty: with SME text there,
create already fails on F2 (D5s (b)), and the run would never reach the push.

Sequence:
  1. preparation, create (which imports the attachment), refine;
  2. at the pause, this scenario uploads a newer same-name
     {key}-strategy.md with changed SME text, and checks that it is now the
     newest one with that text;
  3. ack: the fixture pushes the unchanged local artifact.
Expected (the pin, finding F2/M2): push_strategy.py's same-ticket path
compares the local SME section with the newest attachment's, and
strat_freshness.verify_staff raises a plain ValueError ("managed pipeline
cannot edit SME input"), not StaleTicket, so the edit is treated as the
pipeline's own forbidden write rather than a ticket input change that
defers the ticket. Pinned with ctx.expected_fail while that happens; the
exception type and line, the run's exit, result and ticket state are
recorded. Checked either way: the SME edit stays the newest attachment
(nothing pushed over it) and the lock is released.

Writes: the seeded Initiative and its two attachments; through
strat-creator, the lock (released) and whatever the run gets to write.
"""

from strat_runs import (check_locks, newest_strategy, pause_dir, progress, result, start_strat, staff_text,
                        stderr_lines, strategy_attachment, upload_strategy, wait_for_pause, seed_initiative)

SME = "- SME edit during the run: keep the existing serving runtime; no new operator."
RAISED = "cannot edit SME input"


def run(ctx):
    key = seed_initiative(ctx, "D10 Initiative, SME attachment edit mid-run", labels=["strat-creator-auto-created"])
    first = upload_strategy(ctx, key, strategy_attachment())
    ctx.info(f"seeded {key} with an earlier strategy attachment {first.get('id')} (empty SME section)")

    rendezvous = pause_dir(ctx, "d10")
    thread, holder = start_strat(ctx, "d10", key,
                                 fixture_args=["--pause-before-push", str(rendezvous), "--pause-timeout", "600"])
    paused = wait_for_pause(rendezvous, thread)
    if not ctx.check("D10 the fixture paused before the push", paused is not None,
                     "" if paused else "the run ended before pausing" if not thread.is_alive() else "timed out"):
        (rendezvous / "ack").write_text("abort\n")
        thread.join(timeout=900)
        return
    ctx.info(f"paused: {paused}")

    # At the pause: a newer same-name attachment with changed SME text.
    newer = upload_strategy(ctx, key, strategy_attachment(SME))
    newest, text = newest_strategy(ctx, key)
    ctx.check("D10 the edit is the newest strategy attachment and carries the SME text",
              newest is not None and newest["id"] == newer.get("id") and SME in staff_text(text),
              f"newest {newest and newest['id']}, uploaded {newer.get('id')}")
    (rendezvous / "ack").write_text("attachment edited\n")
    thread.join(timeout=1500)
    run = holder.get("run")
    if not ctx.check("D10 the run finished", run is not None, repr(holder.get("error"))):
        return

    raised = stderr_lines(run, RAISED, "StaleTicket", "Traceback", "push failed")
    for line in raised[:6]:
        ctx.info(f"D10 agent: {line[:400]}")
    value_error = any(line.startswith("ValueError:") and RAISED in line for line in run.text("claude-stderr.log").splitlines())
    stale = any("StaleTicket" in line for line in raised)
    saved, res = progress(run), result(run)
    labels = ctx.labels(key)
    newest_after, text_after = newest_strategy(ctx, key)
    state = (f"run exit {run.rc}; validate_rc {run.summary.get('validate_rc')}; result action {res.get('action')} "
             f"errors {res.get('errors')}; progress push {saved.get('push')} deferred {saved.get('deferred')}; "
             f"labels {labels}; newest attachment {newest_after and newest_after['id']}")
    ctx.info(f"D10 state: {state}")
    ctx.expected_fail("D10 an attachment SME edit defers the ticket (StaleTicket), not a ValueError",
                      value_error and not stale,
                      f"exception {'ValueError: freshness: managed pipeline cannot edit SME input' if value_error else 'none'}"
                      f"{' / StaleTicket' if stale else ''}; {state}", "F2/M2")
    ctx.check("D10 the SME edit is still the newest attachment (nothing pushed over it)",
              newest_after is not None and newest_after["id"] == newer.get("id") and SME in staff_text(text_after),
              f"newest {newest_after and newest_after['id']}")
    ctx.check("D10 no auto-refined label without a push", "strat-creator-auto-refined" not in labels, f"labels {labels}")
    check_locks(ctx, run)
