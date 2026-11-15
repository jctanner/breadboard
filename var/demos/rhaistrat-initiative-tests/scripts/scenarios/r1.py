"""R1: the runner contract's success path, with the production validator.

run-strat.sh strat-single with a stub claude that runs the fixture producer
(scripts/fixture_producer.py): strat-creator's own helpers create, refine,
push, score, review and publish one strategy, and write the result
(phase0/runner-contract.md 5.1). The production validate-output.sh and
validate_result.py run unchanged; then the post-script and lock release.

Cases (live mode, STRAT_DRY_RUN=0, Jira emulator, no results repository):
  init-unseeded  initiative-strategy, an Initiative as contract 5.0 seeds it.
                 Expected to fail validation with "missing Jira label(s)
                 strat-creator-auto-created": nothing in PR #100 adds it on
                 the same-ticket path (finding P-15), so it is pinned.
  init-seeded    the same, with strat-creator-auto-created seeded on the
                 Initiative so the rest of the contract is qualified
                 (preparation gates on neither label, prepare_run.py:68-73).
  rfe            rfe-strategy (STRAT_TYPE empty) from an RHAIRFE that passes
                 config/pipeline-settings.yaml; the fixture clones it into
                 a RHAISTRAT Feature (strategy-create Path B). Must pass.
Every case checks the stub's view of the agent contract and the lock
assertions of contract 5.0.
"""

from strat_runs import (VALIDATION_PASS, check_agent_contract, check_locks, check_no_post, check_post_ok,
                        run_strat, seed_initiative, seed_rfe, tail)

P15 = "is missing Jira label(s) strat-creator-auto-created"


def strategy_key(run):
    """The strategy the fixture created, from the validated result (or the progress record)."""
    import json
    for path in (run.iteration / "output/agent-result.json", run.work / "download/target/tmp/strat-progress.json"):
        if path.is_file():
            data = json.loads(path.read_text())
            pairs = data.get("strategies") or (data.get("create") or {}).get("strategies") or []
            if pairs:
                return pairs[0]["strat"]
    return None


def check_success(ctx, run, strat, same_ticket):
    """Contract 5.1 expected outcome, for a case expected to pass."""
    validation = run.text("validation.txt")
    ctx.check(f"{run.case}: fixture producer completed every step", run.fixture_rc == 0,
              f"fixture_rc {run.fixture_rc}")
    ctx.check(f"{run.case}: validation passed", run.summary.get("validate_rc") == 0 and VALIDATION_PASS in validation,
              validation.strip().replace("\n", " | ")[-600:])
    order = [run.log.find(m) for m in ("run-strat: preflight", "run-strat: pre-script", "run-strat: agent:",
                                       "run-strat: validation", "run-strat: post-script")]
    ctx.check(f"{run.case}: preflight, pre-script, agent, validation and post-script ran in order",
              all(i >= 0 for i in order) and order == sorted(order), f"positions {order}")
    check_post_ok(ctx, run, strat)
    ok = run.rc == 0 and run.summary.get("run_exit") == 0
    ctx.check(f"{run.case}: run status 0", ok, f"rc {run.rc}" + ("" if ok else f"; {tail(run, 8)}"))
    labels = ctx.labels(strat)
    want = {"strat-creator-auto-refined", "strat-creator-rubric-pass", "strat-creator-auto-created"}
    ctx.check(f"{run.case}: {strat} keeps the station's labels", want <= set(labels), f"labels {labels}")
    issue = ctx.jira.request("GET", f"/rest/api/3/issue/{strat}?fields=attachment,comment").json or {}
    fields = issue.get("fields", {})
    files = {a.get("filename") for a in fields.get("attachment") or []}
    # The Initiative's strategy lives only in an attachment (type.yaml body_overflow); an
    # rfe-strategy push writes the strategy into the Feature's description instead.
    want = {f"{strat}-review.md"} | ({f"{strat}-strategy.md"} if same_ticket else set())
    ctx.check(f"{run.case}: {strat} has the {' and '.join(sorted(want))} attachment(s)", want <= files,
              f"attachments {sorted(files)}")
    comments = (fields.get("comment") or {}).get("comments") or []
    ctx.check(f"{run.case}: {strat} has the review summary comment", bool(comments), f"{len(comments)} comment(s)")


def run(ctx):
    # --- init-unseeded: expected to fail validation (P-15) -----------------------------
    key = seed_initiative(ctx, "R1 Initiative, unseeded")
    ctx.info(f"init-unseeded: seeded Initiative {key}")
    first = run_strat(ctx, "init-unseeded", key)
    check_agent_contract(ctx, first)
    ok = first.fixture_rc == 0
    ctx.check("init-unseeded: fixture producer completed every step", ok,
              f"fixture_rc {first.fixture_rc}" + ("" if ok else f"; {tail(first, 12)}"))
    validation = first.text("validation.txt")
    for line in validation.splitlines():
        ctx.info(f"init-unseeded validator: {line}")
    blocked = first.summary.get("validate_rc") not in (0, "", None) and f"{key} {P15}" in validation
    ctx.expected_fail("init-unseeded: Initiative validation passes without a seeded auto-created label", blocked,
                      f"validate_rc {first.summary.get('validate_rc')}; run exit {first.rc}", "P-15")
    if blocked:
        ctx.check("init-unseeded: the validation sweep ran after the failure",
                  first.summary.get("sweep_rc") not in ("", None), f"sweep_rc {first.summary.get('sweep_rc')!r}")
        check_no_post(ctx, first)
        ctx.check("init-unseeded: run status 1", first.rc == 1, f"rc {first.rc}")
    check_locks(ctx, first)

    # --- init-seeded: the label seeded, the rest of the contract qualified ------------------
    key = seed_initiative(ctx, "R1 Initiative, auto-created seeded", labels=["strat-creator-auto-created"])
    ctx.info(f"init-seeded: seeded Initiative {key} with strat-creator-auto-created")
    seeded = run_strat(ctx, "init-seeded", key)
    check_agent_contract(ctx, seeded)
    check_success(ctx, seeded, key, same_ticket=True)
    check_locks(ctx, seeded)

    # --- rfe: rfe-strategy, STRAT_TYPE empty --------------------------------------------------
    rfe = seed_rfe(ctx, "R1 RFE")
    ctx.info(f"rfe: seeded RFE {rfe} with labels strat-creator-3.6, rfe-creator-autofix-rubric-pass")
    third = run_strat(ctx, "rfe", rfe, strat_type="")
    check_agent_contract(ctx, third)
    strat = strategy_key(third)
    ctx.info(f"rfe: strategy {strat} for {rfe}")
    if ctx.check("rfe: the fixture created a RHAISTRAT strategy", bool(strat), strat or tail(third, 12)):
        check_success(ctx, third, strat, same_ticket=False)
    check_locks(ctx, third)
