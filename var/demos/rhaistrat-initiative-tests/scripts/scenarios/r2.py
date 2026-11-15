"""R2: the runner contract's failure paths (wrapper mechanics only).

run-strat.sh strat-single, initiative-strategy, live mode, with a stub
claude, one fresh Initiative per case (phase0/runner-contract.md 5.2):
  R2a   preparation skips (exit 78): the Initiative already has
        strat-creator-auto-refined and strat-creator-rubric-pass. No stub, no
        validation, no post-script, run status 0, no lock record, labels
        unchanged. R2a-gate-only records what rubric-pass alone does (the
        contract's literal setup): it is not a skip for an Initiative.
  R2b   the stub writes no agent-result.json: validation fails ("not
        found"), the sweep reruns it, no post-script, status 1, recovery
        captured. R2b-partial: the fixture runs through the review but not
        `result`, with the same outcome.
  R2c   a schema-invalid result ({"action":"completed"}): validation fails
        with schema lines and the RESUME hint; recovery holds the result.
        R2c-nonjson: the result is not JSON ("unreadable").
  R2d1  the stub exits 3 with no result: as R2b, claude_rc 3.
  R2d2  the full fixture, then exit 3: validation passes, the post-script
        runs, status 0 (a nonzero agent exit does not decide a run with a
        validation_loop), claude_rc 3.
  R2e   the full fixture with STRAT_PUBLISH_DIR a regular file: validation
        passes, the post-script fails (mkdir -p), status 1.
  R2f   (optional) a pre-script hard failure (STRAT_DRY_RUN=bogus): status 1,
        no stub, no validation, nothing locked.
R2d2 and R2e need a passing validation, so their Initiative is seeded with
strat-creator-auto-created (the R1 init-seeded setup; finding P-15).
Every case with a lock checks the lock assertions of contract 5.0, and every
case the stub ran in checks the agent contract it saw.
"""

import json
import os

from strat_runs import (check_agent_contract, check_locks, check_no_post, run_strat, seed_initiative, tail)

AUTO_CREATED = ["strat-creator-auto-created"]


def failed_validation(ctx, run, needles):
    """Validation failed with each needle in its output, the sweep reran, no post, status 1."""
    validation = run.text("validation.txt")
    for line in validation.splitlines():
        ctx.info(f"{run.case} validator: {line}")
    for line in run.text("validation-sweep.txt").splitlines():
        ctx.info(f"{run.case} sweep: {line}")
    missing = [n for n in needles if n not in validation]
    ctx.check(f"{run.case}: validation failed as expected", run.summary.get("validate_rc") not in (0, "", None)
              and not missing, f"validate_rc {run.summary.get('validate_rc')!r}; missing {missing}")
    ctx.check(f"{run.case}: validation feedback written", (run.iteration / "validation-feedback.txt").is_file())
    ctx.check(f"{run.case}: the sweep reran validation and failed",
              run.summary.get("sweep_rc") not in (0, "", None) and bool(run.text("validation-sweep.txt")),
              f"sweep_rc {run.summary.get('sweep_rc')!r}")
    check_no_post(ctx, run)
    ctx.check(f"{run.case}: run status 1", run.rc == 1 and run.summary.get("run_exit") == 1, f"rc {run.rc}")


def recovery_files(run):
    root = run.state / "recovery"
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()) if root.is_dir() else []


def check_recovery(ctx, run, needed=("manifest.json",)):
    files = recovery_files(run)
    missing = [n for n in needed if not any(f.startswith("failed-") and f.endswith(n) for f in files)]
    ctx.check(f"{run.case}: recovery capture under recovery/failed-*/ has {', '.join(needed)}", not missing,
              f"files {files[:12]}")


def case_r2a(ctx):
    # The contract's setup (rubric-pass alone) does not skip an Initiative: for a same-ticket
    # type, resume_point returns create whenever strat-creator-auto-refined is absent and only
    # then reads the gate labels (prepare_run.py:156-163). Recorded as R2a-gate-only below;
    # the skip itself needs both labels, the state a reviewed Initiative is in.
    key = seed_initiative(ctx, "R2a Initiative already approved",
                          labels=["strat-creator-auto-refined", "strat-creator-rubric-pass"])
    before = ctx.labels(key)
    run = run_strat(ctx, "R2a", key)
    pre_out = sorted(run.run_dir.glob("prescript-*.out"))
    text = pre_out[0].read_text() if pre_out else ""
    ctx.check("R2a: pre-script exited 78 and the output file says skipped=true with a reason",
              run.summary.get("pre_rc") == 78 and "skipped=true" in text and "reason=" in text,
              f"pre_rc {run.summary.get('pre_rc')}; file {text.strip()!r}")
    ctx.info(f"R2a: skip reason {run.summary.get('pre_reason')!r}")
    ctx.check("R2a: run status 0 (fullsend run exits 0 on a skip, not 78)", run.rc == 0, f"rc {run.rc}")
    ctx.check("R2a: the stub never ran", run.marker is None)
    ctx.check("R2a: no validation", run.summary.get("validate_rc") == "" and not run.iteration.joinpath(
        "validation.txt").exists())
    check_no_post_skip(ctx, run)
    ctx.check("R2a: run.json written, tmp/strat-input.json absent",
              (run.state / "run.json").is_file() and not (run.work / "target/tmp/strat-input.json").exists())
    ctx.check("R2a: no lock record; release-locks: no lock record, rc 0",
              not (run.state / "owned-rfe-ids.txt").exists() and "release-locks: no lock record" in run.log
              and run.summary.get("release_rc") == 0, f"release_rc {run.summary.get('release_rc')}")
    ctx.check("R2a: labels unchanged", ctx.labels(key) == before, f"before {before}, after {ctx.labels(key)}")

    # R2a-gate-only: rubric-pass without auto-refined (the contract's literal setup). Pinned
    # (P-11): preparation acquires the rubric-passed Initiative for a fresh create. The stub
    # does nothing, so validation fails and the locks must still be released.
    key = seed_initiative(ctx, "R2a Initiative with rubric-pass only", labels=["strat-creator-rubric-pass"])
    run = run_strat(ctx, "R2a-gate-only", key, action="none")
    record = json.loads((run.state / "run.json").read_text()) if (run.state / "run.json").is_file() else {}
    ctx.info(f"R2a-gate-only: pre_rc {run.summary.get('pre_rc')}, acquired {record.get('acquired_keys')}, "
             f"resume_points {record.get('resume_points')}, expected_skips {record.get('expected_skips')}, "
             f"run exit {run.rc}")
    ctx.expected_fail("R2a-gate-only: an Initiative with strat-creator-rubric-pass is skipped by preparation",
                      run.summary.get("pre_rc") == 0 and key in (record.get("acquired_keys") or []),
                      f"pre_rc {run.summary.get('pre_rc')}; acquired {record.get('acquired_keys')}", "P-11")
    check_locks(ctx, run)


def check_no_post_skip(ctx, run):
    ctx.check(f"{run.case}: post-script did not run", run.summary.get("post_rc") == ""
              and not (run.work / "publish/handoff").exists())


def case_r2b(ctx):
    key = seed_initiative(ctx, "R2b Initiative, no result")
    run = run_strat(ctx, "R2b", key, action="none")
    check_agent_contract(ctx, run)
    failed_validation(ctx, run, ["FAIL: output/agent-result.json not found"])
    check_recovery(ctx, run)
    check_locks(ctx, run)

    key = seed_initiative(ctx, "R2b Initiative, partial fixture", labels=AUTO_CREATED)
    run = run_strat(ctx, "R2b-partial", key, fixture_args=["--stop-before-result"])
    check_agent_contract(ctx, run)
    ctx.check("R2b-partial: fixture ran through the review", run.fixture_rc == 0, f"fixture_rc {run.fixture_rc}")
    failed_validation(ctx, run, ["FAIL: output/agent-result.json not found"])
    check_recovery(ctx, run)
    check_locks(ctx, run)


def case_r2c(ctx):
    key = seed_initiative(ctx, "R2c Initiative, schema-invalid result")
    write = {"path": "$FULLSEND_OUTPUT_DIR/agent-result.json", "text": '{"action":"completed"}\n'}
    run = run_strat(ctx, "R2c", key, action="write", write=write)
    check_agent_contract(ctx, run)
    failed_validation(ctx, run, ["FAIL: schema: (root): 'mode' is a required property", "Otherwise Resume:"])
    check_recovery(ctx, run, ("manifest.json", "agent-result.json"))
    check_locks(ctx, run)

    key = seed_initiative(ctx, "R2c Initiative, non-JSON result")
    write = {"path": "$FULLSEND_OUTPUT_DIR/agent-result.json", "text": "not json\n"}
    run = run_strat(ctx, "R2c-nonjson", key, action="write", write=write)
    check_agent_contract(ctx, run)
    failed_validation(ctx, run, ["agent-result.json is unreadable"])
    check_recovery(ctx, run)
    check_locks(ctx, run)


def case_r2d(ctx):
    key = seed_initiative(ctx, "R2d1 Initiative, stub exits 3")
    run = run_strat(ctx, "R2d1", key, action="none", exit_code=3)
    check_agent_contract(ctx, run)
    ctx.check("R2d1: claude_rc 3 recorded", run.summary.get("claude_rc") == 3, f"claude_rc {run.summary.get('claude_rc')}")
    failed_validation(ctx, run, ["FAIL: output/agent-result.json not found"])
    check_locks(ctx, run)

    key = seed_initiative(ctx, "R2d2 Initiative, fixture then exit 3", labels=AUTO_CREATED)
    run = run_strat(ctx, "R2d2", key, exit_code=3)
    check_agent_contract(ctx, run)
    ctx.check("R2d2: fixture completed", run.fixture_rc == 0, f"fixture_rc {run.fixture_rc}" + ("" if run.fixture_rc == 0 else f"; {tail(run, 10)}"))
    ctx.check("R2d2: claude_rc 3 recorded", run.summary.get("claude_rc") == 3, f"claude_rc {run.summary.get('claude_rc')}")
    ctx.check("R2d2: validation passed", run.summary.get("validate_rc") == 0,
              run.text("validation.txt").strip().replace("\n", " | ")[-400:])
    ctx.check("R2d2: post-script ran and passed", run.summary.get("post_rc") == 0, f"post_rc {run.summary.get('post_rc')!r}")
    ctx.check("R2d2: run status 0 despite the agent's exit 3", run.rc == 0, f"rc {run.rc}")
    check_locks(ctx, run)


def case_r2e(ctx):
    key = seed_initiative(ctx, "R2e Initiative, failing post-script", labels=AUTO_CREATED)
    publish_file = ctx.work / "cases/R2e-publish-file"
    publish_file.parent.mkdir(parents=True, exist_ok=True)
    publish_file.write_text("")
    run = run_strat(ctx, "R2e", key, env={"STRAT_PUBLISH_DIR": str(publish_file)})
    check_agent_contract(ctx, run)
    ctx.check("R2e: fixture completed", run.fixture_rc == 0, f"fixture_rc {run.fixture_rc}" + ("" if run.fixture_rc == 0 else f"; {tail(run, 10)}"))
    ctx.check("R2e: validation passed", run.summary.get("validate_rc") == 0,
              run.text("validation.txt").strip().replace("\n", " | ")[-400:])
    post_log = (run.run_dir / "post.log").read_text() if (run.run_dir / "post.log").is_file() else ""
    ctx.info(f"R2e: post-script log tail: {' | '.join(post_log.strip().splitlines()[-4:])}")
    ctx.check("R2e: post-script ran and failed", run.summary.get("post_rc") not in (0, "", None),
              f"post_rc {run.summary.get('post_rc')!r}")
    ctx.check("R2e: run status 1", run.rc == 1, f"rc {run.rc}")
    check_locks(ctx, run)


def case_r2f(ctx):
    key = seed_initiative(ctx, "R2f Initiative, pre-script failure")
    run = run_strat(ctx, "R2f", key, env={"STRAT_DRY_RUN": "bogus"})
    ctx.check("R2f: pre-script failed", run.summary.get("pre_rc") not in (0, 78, "", None),
              f"pre_rc {run.summary.get('pre_rc')!r}")
    ctx.check("R2f: run status 1, no stub, no validation",
              run.rc == 1 and run.marker is None and run.summary.get("validate_rc") == "", f"rc {run.rc}")
    ctx.check("R2f: no host clone, so release is skipped with rc 0 (run-fullsend.sh: [[ -f release ]])",
              not (run.state / "strat-creator").exists() and run.summary.get("release_rc") == 0
              and "nothing to release" in run.log, f"release_rc {run.summary.get('release_rc')}")
    lock_labels = [x for x in ctx.labels(key) if x == "strat-creator-processing" or x.startswith("strat-creator-owner-")]
    ctx.check("R2f: nothing locked", not lock_labels, f"labels {ctx.labels(key)}")


CASES = {"a": case_r2a, "b": case_r2b, "c": case_r2c, "d": case_r2d, "e": case_r2e, "f": case_r2f}


def run(ctx):
    # SCENARIO_CASES (e.g. "ac") runs a subset, for local development; the job runs all.
    only = os.environ.get("SCENARIO_CASES") or "".join(CASES)
    for name, case in CASES.items():
        if name in only:
            case(ctx)
