# Review brief, round 2: revised Initiative-strategy test plan

**Date:** 2026-11-04. **Reviewer:** Codex, run non-interactively from the
Breadboard repository root. **This is a read-only review.** Do not edit,
create or delete files; your final message is saved as the review. Do not
push, open PRs, or call any network service (Jira, GitHub, relay, markovd,
Kubernetes). Read files only.

## Context

Earlier today you reviewed the plan. Your review is in
`var/demos/rhaistrat-initiative-tests/reviews/codex-plan-review-2026-11-04.md`.
It had 8 major and 5 minor findings. The plan has since been rewritten to
address them:

- the plan: `.ledger/plans/initiative-strategy-test-plan.md`;
- the task, with its pushes and patch policy reconciled:
  `.ledger/tasks/current/initiative-strategy-markov-flow-test.md`;
- the findings log, which gains P-9 to P-11 from your review:
  `var/demos/rhaistrat-initiative-tests/findings.md`.

The code and harness locations are the same as in round 1
(`plan-review-brief-2026-11-04.md` in the same folder):

- PR #100 is in `/tmp/pr100-review` (`e4fca89`), and its base in
  `/tmp/pr100-base` (`15b93ac`);
- the Jira emulator is in `checkouts/jira-emulator`;
- the harnesses are in `var/benchmarks/strat-workflow/`,
  `var/demos/end-to-end/` and `var/demos/strat-dashboard-sme-loop-test/`;
- the orchestrator is `src/dashboard/k8s_orchestrator.py`;
- the CLI notes are `.ledger/notes/markovd-cli.md`;
- the Fullsend source is in `checkouts.tmp/jctanner-fullsend-ai/fullsend`.

## What to assess

1. **Disposition of each round 1 finding.** For each of the 13, say whether
   the revision resolves it, partly resolves it, or does not. Give the plan
   lines that show it, and anything still missing.
2. **New problems introduced by the revision.** Check especially:
   - the revised D7 cases against `type_registry.py` and `prepare_run.py`:
     does `prepare_run.py` actually produce the exit codes and refusals the
     plan expects?
   - the runner-contract list against the Fullsend runner source and the
     harness scripts;
   - the R1 and R2 stub-Claude runs;
   - the proposed `PreToolUse` rendezvous hook: can a `--settings` hook fire
     for tool calls made inside Workflow step agents, and does it coexist
     with the plugin's hooks? Say if this can't be determined from local
     sources;
   - the checkpoint and request-audit requirements against the emulator code;
   - the two-lane design (pristine on 2.1.296, compatibility on latest) and
     the per-ref patch branches;
   - the M6a/M6b/M7a/M7b split, and the M4 checkpoint as producer fixture;
   - D5's coverage of P-11;
   - consistency between the plan's rules and sections, and with the task.
3. **Anything still missing for the goal:** Initiative support works,
   doesn't interfere with RFE → Feature, and works for single tickets and
   batches.

## Output

A single markdown document:
- a one-paragraph verdict on whether the plan is ready for Phase 0;
- a table of the round 1 findings: finding, disposition, evidence,
  remaining gap;
- a table of new findings: severity (blocker, major, minor, nit), area,
  finding, evidence (`path:line`), suggested change;
- a short list of what you couldn't verify.

Don't restate the plan.
