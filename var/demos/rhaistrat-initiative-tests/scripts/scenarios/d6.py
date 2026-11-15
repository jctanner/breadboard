"""D6: an Initiative batch over Initiatives in different states, with a repeat.

Where it sits: Phase 2 scenario D6 (.ledger/plans/initiative-strategy-test-plan.md),
run by run.py after the coordinator's Jira reset. run-strat.sh strat-batch
(STRAT_TYPE=initiative-strategy, type-default discovery, no CONFIG_FILE) with
the stub claude and the fixture producer (strat_runs.py), live against the
emulator. No model.

Seeded Initiatives, each with initiative-autofix-rubric-pass; the ones meant
to complete also carry strat-creator-auto-created so validation can pass
(P-15; R1 pins the unseeded case). The states, and the effect each must get:
  new        no strategy yet -> acquired, created, refined, pushed (one
             {key}-strategy.md), reviewed: auto-refined and rubric-pass
  attached   an earlier {key}-strategy.md with an empty SME section (the
             F2 path with SME text is D5s's) -> acquired; create imports it;
             the push adds a second attachment and leaves the first as it was
  signoff    strat-creator-human-sign-off (D5: discovered, not acquired) ->
             discovered, skipped by its resume point, never written
  approved   strat-creator-rubric-pass + auto-refined (D5: a skip label) ->
             not discovered, never written
  foreign    strat-creator-processing + strat-creator-owner-<another run>
             (locked by another owner) -> not discovered; its foreign lock
             stays exactly as it was
One ticket's outcome must not change another's: the batch completes for
new and attached, and the request audit shows writes only on those two.

Then:
  repeat     a second batch on the state the first left: discovery finds
             only signoff, which is not acquired, so preparation skips (exit
             78, run status 0) and nothing changes on any ticket
             (attachments and hashes, labels, links, comments) with no writes.
  guard      the derived-lock guard (pipeline.lock.derived_required_label,
             lock_issues.py lock-strat) on shared tickets: run lock-strat on
             new (auto-created, done), on signoff (auto-created + a derived
             blocking label) and on an Initiative without auto-created. Its
             exit codes and messages are recorded; it must write nothing.

Writes: the seeded Initiatives; through strat-creator, the locks, strategy
and review attachments, labels and comments on new and attached.
"""

import json

from strat_runs import (VALIDATION_PASS, check_agent_contract, check_batch_locks, newest_strategy, progress, result,
                        run_record, run_strat, seed_initiative, staff_text, strategy_attachment, tail, ticket_snapshot,
                        upload_strategy, write_keys)

AUTO = "strat-creator-auto-created"


def seed(ctx):
    keys = {
        "new": seed_initiative(ctx, "D6 new Initiative", labels=[AUTO]),
        "attached": seed_initiative(ctx, "D6 Initiative with an earlier strategy", labels=[AUTO]),
        "signoff": seed_initiative(ctx, "D6 Initiative signed off", labels=[AUTO, "strat-creator-human-sign-off"]),
        "approved": seed_initiative(ctx, "D6 Initiative already approved",
                                    labels=[AUTO, "strat-creator-rubric-pass", "strat-creator-auto-refined"]),
        "foreign": seed_initiative(ctx, "D6 Initiative locked by another run",
                                   labels=[AUTO, "strat-creator-processing", "strat-creator-owner-other-run-1"]),
    }
    upload_strategy(ctx, keys["attached"], strategy_attachment())
    return keys


def run(ctx):
    keys = seed(ctx)
    ctx.info("seeded " + ", ".join(f"{state} {key}" for state, key in keys.items()))
    before = {state: ticket_snapshot(ctx, key) for state, key in keys.items()}
    done = [keys["new"], keys["attached"]]
    untouched = ["signoff", "approved", "foreign"]

    # --- The batch -----------------------------------------------------------------------
    mark = ctx.audit_mark()
    batch = run_strat(ctx, "d6-batch", "", agent="strat-batch")
    writes = ctx.writes_since(mark)
    after = {state: ticket_snapshot(ctx, key) for state, key in keys.items()}
    check_agent_contract(ctx, batch, mode="batch")
    record = run_record(batch)
    ctx.info(f"d6-batch: input {record.get('input_keys')}, acquired {record.get('acquired_keys')}, "
             f"skipped {record.get('skipped')}, resume {record.get('resume_points')}")
    ctx.check("D6 discovery: new, attached and signoff; not approved or foreign",
              sorted(record.get("input_keys") or []) == sorted(done + [keys["signoff"]]),
              f"input {record.get('input_keys')}")
    ctx.check("D6 acquired: new and attached, both at resume point create",
              sorted(record.get("acquired_keys") or []) == sorted(done)
              and all((record.get("resume_points") or {}).get(k) == "create" for k in done),
              f"acquired {record.get('acquired_keys')}; resume {record.get('resume_points')}")
    skipped = {s["key"]: s["reason"] for s in record.get("skipped") or []}
    ctx.check("D6 signoff is skipped by preparation, with its reason", keys["signoff"] in skipped,
              f"skipped {skipped}")
    validation = batch.text("validation.txt")
    ctx.check("D6 batch: validation passed", batch.summary.get("validate_rc") == 0 and VALIDATION_PASS in validation,
              validation.strip().replace("\n", " | ")[-500:])
    ctx.check("D6 batch: run status 0, post-script passed", batch.rc == 0 and batch.summary.get("post_rc") == 0,
              f"rc {batch.rc}; summary {batch.summary}" + ("" if batch.rc == 0 else f"; {tail(batch, 8)}"))
    res = result(batch)
    verdicts = {s["strat"]: s["recommendation"] for s in res.get("strategies") or []}
    ctx.check("D6 result: new and attached reviewed (approve), nothing deferred",
              verdicts == {k: "approve" for k in done} and not res.get("deferred"),
              f"strategies {verdicts}; deferred {res.get('deferred')}; errors {res.get('errors')}")
    ctx.info(f"d6-batch: progress deferred {progress(batch).get('deferred')}")
    check_batch_locks(ctx, batch, done)

    # Effects per state.
    for state in ("new", "attached"):
        key, now = keys[state], after[state]
        ctx.check(f"D6 {state}: auto-refined and rubric-pass added, intake kept, no lock labels",
                  {"strat-creator-auto-refined", "strat-creator-rubric-pass", "initiative-autofix-rubric-pass", AUTO}
                  <= set(now["labels"]) and not any(x.startswith(("strat-creator-processing", "strat-creator-owner-"))
                                                    for x in now["labels"]), f"labels {now['labels']}")
        ctx.check(f"D6 {state}: summary and description unchanged",
                  now["summary"] == before[state]["summary"]
                  and json.dumps(now["description"], sort_keys=True) == json.dumps(before[state]["description"],
                                                                                   sort_keys=True))
        files = [a["filename"] for a in now["attachments"]]
        ctx.check(f"D6 {state}: has its review attachment and a review comment",
                  f"{key}-review.md" in files and len(now["comments"]) >= 1, f"attachments {files}")
        _, text = newest_strategy(ctx, key)
        ctx.check(f"D6 {state}: the newest strategy attachment is the refined one, with its SME section",
                  "deterministic fixture strategy" in text and "## Staff Engineer / SME Input" in text
                  and staff_text(text) == "")
    strategy_files = lambda state: [a for a in after[state]["attachments"] if a["filename"] == f"{keys[state]}-strategy.md"]  # noqa: E731
    ctx.check("D6 new: exactly one strategy attachment", len(strategy_files("new")) == 1,
              f"{len(strategy_files('new'))}")
    earlier = [a for a in before["attached"]["attachments"] if a["filename"].endswith("-strategy.md")]
    ctx.check("D6 attached: two strategy attachments, the earlier one byte-identical",
              len(strategy_files("attached")) == 2 and strategy_files("attached")[0]["sha256"] == earlier[0]["sha256"],
              f"{[a['sha256'][:12] for a in strategy_files('attached')]}")
    for state in untouched:
        ctx.check(f"D6 {state}: unchanged by the batch", after[state] == before[state],
                  f"labels {before[state]['labels']} -> {after[state]['labels']}")
    ctx.check("D6 foreign: the other owner's lock is still there",
              {"strat-creator-processing", "strat-creator-owner-other-run-1"} <= set(after["foreign"]["labels"]),
              f"labels {after['foreign']['labels']}")
    touched = write_keys(writes)
    ctx.info(f"D6 batch writes by key: { {k: len(v) for k, v in touched.items()} }")
    ctx.check("D6 batch: writes only on new and attached", set(touched) <= set(done), f"keys {sorted(touched)}")

    # --- Idempotence repeat --------------------------------------------------------------------
    mark = ctx.audit_mark()
    repeat = run_strat(ctx, "d6-repeat", "", agent="strat-batch")
    repeat_writes = ctx.writes_since(mark)
    again = {state: ticket_snapshot(ctx, key) for state, key in keys.items()}
    record = run_record(repeat)
    ctx.info(f"d6-repeat: input {record.get('input_keys')}, acquired {record.get('acquired_keys')}, "
             f"summary {repeat.summary}")
    ctx.check("D6 repeat: discovery finds only signoff, nothing acquired",
              record.get("input_keys") == [keys["signoff"]] and not record.get("acquired_keys"),
              f"input {record.get('input_keys')}; acquired {record.get('acquired_keys')}")
    ctx.check("D6 repeat: skipped by preparation (run status 0)",
              repeat.rc == 0 and repeat.summary.get("pre_skipped") in (True, "true", 1),
              f"rc {repeat.rc}; summary {repeat.summary}")
    for state in keys:
        for part in ("attachments", "labels", "links", "comments", "description", "summary"):
            ctx.check(f"D6 repeat: {state} {part} unchanged", again[state][part] == after[state][part])
    ctx.check("D6 repeat: no Jira writes", not repeat_writes, ctx.describe(repeat_writes))

    # --- The derived-lock guard on shared tickets ------------------------------------------------
    bare = seed_initiative(ctx, "D6 Initiative without auto-created")
    for name, key in (("new (auto-created, done)", keys["new"]), ("signoff (derived blocking label)", keys["signoff"]),
                      ("without auto-created", bare)):
        mark = ctx.audit_mark()
        rc, out, err = ctx.script("scripts/lock_issues.py", "lock-strat", key)
        guard_writes = ctx.writes_since(mark)
        ctx.info(f"D6 guard lock-strat {key} [{name}]: exit {rc}; {(err or out).strip()[-300:]}; "
                 f"writes {ctx.describe(guard_writes)}")
        ctx.check(f"D6 guard: lock-strat on {name} writes nothing and does not succeed",
                  rc != 0 and not guard_writes, f"exit {rc}; writes {ctx.describe(guard_writes)}")
