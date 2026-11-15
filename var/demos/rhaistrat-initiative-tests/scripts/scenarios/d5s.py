"""D5s: SME input in an Initiative's strategy attachment survives import and refine.

Where it sits: Phase 2 scenario D5s (.ledger/plans/initiative-strategy-test-plan.md),
run by run.py inside a scenario job after the coordinator's Jira reset. No
model: strat-creator's own helpers do the work, through the fixture producer
(scripts/fixture_producer.py) either called directly or run by the stub claude
under run-strat.sh (strat_runs.py).

An Initiative keeps its strategy and its Staff Engineer / SME Input only in
its newest {key}-strategy.md attachment (type.yaml body_overflow); the
description is rfe-creator's. Every Initiative here is seeded with
initiative-autofix-rubric-pass and strat-creator-auto-created, so validation
can pass where the run gets that far (P-15), and with such an attachment
carrying non-empty SME text.

Cells, run in this order (each Initiative is seeded just before its cell, so
a batch discovers only its own tickets):
  (b-batch) an Initiative batch (strat-batch, STRAT_TYPE=initiative-strategy)
      over one SME Initiative and one clean new Initiative. Records what the
      SME ticket's create does to the clean ticket. Pinned expected-fail
      (F2) while the SME input is not carried through, and while the clean
      ticket does not complete because of it. Seen (markov-run-4caab1b1):
      record-create defers the SME ticket's StaleTicket only with Jira
      change evidence, finds none, and fails with "create deferral lacks
      independent change evidence", so no create is recorded for either.
  (b) managed: run-strat.sh strat-single on an SME Initiative: preparation
      pins the freshness baseline, then create imports the attachment and
      record-create checks the SME input. Pinned expected-fail (F2) when
      the freshness check compares the local SME section with the
      *description's* (strat_freshness.jira_human/verify_staff) instead of
      the attachment's; the exact failure line is recorded.
  (a) direct (no tmp/strat-input.json, STRAT_MANAGED_RUN unset): the
      same-ticket import of strategy-create, the refine, and push_strategy.py
      run from this process on a clean checkout. Must pass: the newest
      attachment afterwards carries the refined Strategy and the seeded SME
      text, byte for byte in its section.

Writes: the seeded Initiatives and their attachments; through strat-creator:
locks, strategy and review attachments, labels and comments on them.
"""

import json

import fixture_producer as fixture
from strat_runs import (check_batch_locks, check_locks, newest_strategy, progress, result, run_record, run_strat,
                        seed_initiative, staff_text, stderr_lines, strategy_attachment, tail, upload_strategy)

AUTO_CREATED = ["strat-creator-auto-created"]
SME = ("- Use the existing model registry for every artifact; do not add a new storage service.\n"
       "- The SME owner for this Initiative is the platform architecture group.")
# The failure strat_freshness.record raises (as StaleTicket) when the local SME
# section differs from jira_human()'s, which reads the description.
F2_CREATE = "SME input differs from live Jira"


def seed_sme(ctx, summary):
    key = seed_initiative(ctx, summary, labels=AUTO_CREATED)
    upload_strategy(ctx, key, strategy_attachment(SME))
    _, text = newest_strategy(ctx, key)
    if staff_text(text) != staff_text(strategy_attachment(SME).decode()) or SME not in text:
        raise RuntimeError(f"{key}: the seeded attachment does not read back with its SME text")
    return key


def sme_kept(ctx, key):
    """(kept, detail): the newest attachment's SME section still holds the seeded text."""
    newest, text = newest_strategy(ctx, key)
    kept = SME in staff_text(text)
    return kept, f"newest {newest and newest['id']}: SME {'kept' if kept else 'missing'}"


def strategies_of(ctx, key):
    fields = ctx.jira.request("GET", f"/rest/api/3/issue/{key}?fields=attachment").json["fields"]
    return [a for a in fields.get("attachment") or [] if a["filename"] == f"{key}-strategy.md"]


def run(ctx):
    # --- (b-batch): an SME Initiative beside a clean one in one batch --------------------
    sme_key = seed_sme(ctx, "D5s batch Initiative with SME input")
    clean_key = seed_initiative(ctx, "D5s batch Initiative, new", labels=AUTO_CREATED)
    ctx.info(f"b-batch: seeded {sme_key} (SME attachment) and {clean_key} (new)")
    batch = run_strat(ctx, "d5s-b-batch", "", agent="strat-batch", env={"BATCH_SIZE": "10"})
    record = run_record(batch)
    ctx.info(f"b-batch: discovered {record.get('input_keys')}, acquired {record.get('acquired_keys')}")
    ctx.check("b-batch: both Initiatives acquired", sorted(record.get("acquired_keys") or []) == sorted([sme_key, clean_key]),
              f"acquired {record.get('acquired_keys')}")
    for line in stderr_lines(batch, "ERROR", "deferred", "failed create", "failed refine"):
        ctx.info(f"b-batch agent: {line[:400]}")
    saved, res = progress(batch), result(batch)
    ctx.info(f"b-batch: progress create {json.dumps((saved.get('create') or {}))[:300]}; "
             f"deferred {saved.get('deferred')}; result action {res.get('action')} errors {res.get('errors')}")
    kept, detail = sme_kept(ctx, sme_key)
    reviewed = {s["strat"] for s in res.get("strategies") or []}
    sme_done = sme_key in reviewed and kept and len(strategies_of(ctx, sme_key)) == 2
    ctx.expected_fail(f"b-batch: {sme_key} completes with its SME input carried through", not sme_done,
                      f"reviewed {sorted(reviewed)}; {detail}; run exit {batch.rc}; validate_rc "
                      f"{batch.summary.get('validate_rc')}; {'; '.join(stderr_lines(batch, 'ERROR: freshness')[:1])[:300]}", "F2")
    clean_done = clean_key in reviewed and "strat-creator-rubric-pass" in ctx.labels(clean_key)
    ctx.expected_fail(f"b-batch: the clean {clean_key} completes whatever {sme_key} does", not clean_done,
                      f"reviewed {sorted(reviewed)}; {clean_key} labels {ctx.labels(clean_key)}; "
                      f"create recorded {bool(saved.get('create'))}; result errors {res.get('errors')}", "F2")
    kept_after, detail = sme_kept(ctx, sme_key)
    ctx.check(f"b-batch: {sme_key}'s SME attachment is still the newest, unchanged", kept_after, detail)
    check_batch_locks(ctx, batch, [sme_key, clean_key])

    # --- (b): managed preparation and freshness, single run --------------------------------
    key = seed_sme(ctx, "D5s managed Initiative with SME input")
    ctx.info(f"b: seeded {key} with an SME attachment")
    managed = run_strat(ctx, "d5s-b", key)
    lines = stderr_lines(managed, F2_CREATE, "cannot edit SME input", "StaleTicket")
    for line in lines[:4]:
        ctx.info(f"b agent: {line[:400]}")
    res = result(managed)
    kept, detail = sme_kept(ctx, key)
    done = managed.rc == 0 and managed.summary.get("validate_rc") == 0 and kept and len(strategies_of(ctx, key)) == 2
    compared_description = any(F2_CREATE in line for line in lines)
    ctx.expected_fail("b: a managed run imports, refines and pushes the SME input unchanged", not done,
                      f"run exit {managed.rc}; validate_rc {managed.summary.get('validate_rc')}; result action "
                      f"{res.get('action')} errors {res.get('errors')}; {detail}; first failure: "
                      f"{(lines or ['none'])[0][:300]}", "F2")
    if not done:
        ctx.check("b: the failure is the description comparison (record-create's SME check)", compared_description,
                  tail(managed, 6))
    ctx.check(f"b: {key}'s attachments are unchanged (no push over the SME input)",
              len(strategies_of(ctx, key)) == (2 if done else 1) and kept, detail)
    check_locks(ctx, managed)

    # --- (a): direct import and refine, outside a managed run ---------------------------------
    key = seed_sme(ctx, "D5s direct Initiative with SME input")
    ctx.info(f"a: seeded {key} with an SME attachment")
    ctx.clean()  # no tmp/strat-input.json: push_strategy.py takes its standalone path
    try:
        strat = fixture.create("initiative-strategy", key)
        task = ctx.clone / f"artifacts/strat-tasks/{strat}.md"
        imported = task.read_text()
        ctx.check("a: create imported the attachment's SME input into the task file",
                  SME in staff_text(imported), staff_text(imported)[:200])
        fixture.refine(strat)
        refined = task.read_text()
        ctx.check("a: refine replaced the Strategy section and kept the SME input",
                  "deterministic fixture strategy" in refined and SME in staff_text(refined))
        rc, out, err = ctx.script("scripts/push_strategy.py", key, task)
        ctx.check("a: push_strategy.py exited 0", rc == 0, (err or out).strip()[-300:])
    except SystemExit as error:
        ctx.check("a: direct import, refine and push ran", False, str(error))
    newest, text = newest_strategy(ctx, key)
    ctx.check("a: the newest strategy attachment is the pushed one, with the refined Strategy",
              len(strategies_of(ctx, key)) == 2 and "deterministic fixture strategy" in text,
              f"{len(strategies_of(ctx, key))} strategy attachment(s)")
    ctx.check("a: the SME input survives import, refine and push", SME in staff_text(text),
              staff_text(text)[:300])
