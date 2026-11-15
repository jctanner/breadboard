# Review brief: Initiative-strategy test plan

**Date:** 2026-11-04. **Reviewer:** Codex, run non-interactively from the
Breadboard repository root. **This is a read-only review.** Do not edit,
create or delete files; your final message is saved as the review. Do not
push, open PRs, or call any network service (Jira, GitHub, relay, markovd,
Kubernetes). Read files only.

## What you are reviewing

The plan: `.ledger/plans/initiative-strategy-test-plan.md`.

It plans deterministic and model-backed tests of strat-creator PR #100's
`initiative-strategy` work type against the local Jira emulator. The tests run
as Markov workflows in markovd. The plan covers rfe-creator upstream of
strat-creator, and epic-creator (main and PR #40) downstream. Fullsend and
OpenShell are out of scope on purpose.

Related files:

- `.ledger/tasks/pending/initiative-strategy-markov-flow-test.md`: the
  task the plan serves, with its acceptance criteria.
- `var/demos/rhaistrat-initiative-tests/findings.md`: facts recorded
  while planning (P-1 to P-8).
- `.ledger/reviews/2026-11-04-initiative-support/`: the earlier technical
  review of PR #100. Use `claude-findings.md`, `codex-findings.md` and the
  dossier for the M1 and F2/M2 findings the plan pins.

## Code and harnesses to check the plan against

- **PR #100 head:** `/tmp/pr100-review`, a detached worktree at `e4fca89`.
  Its base is `/tmp/pr100-base` at `15b93ac`. Key paths:
  - `types/*/type.yaml`, `scripts/type_registry.py` (`resolve`);
  - `scripts/push_strategy.py`, `scripts/pull_strategy.py`,
    `scripts/import_strategy.py`;
  - `.fullsend/shared/` (`pre-strategy.sh`, `prepare_run.py`,
    `validate-output.sh`, `post-strategy.sh`, `release-locks.sh`);
  - `.fullsend/strat-single/`, `.fullsend/strat-batch/`,
    `.fullsend/plugins/strat-pipeline/`;
  - `tests/test_epic_handoff.py`, `tests/test_initiative_failures.py`,
    `tests/test_workflow_initiative.py`.
- **Jira emulator source:** `checkouts/jira-emulator`.
- **Existing harnesses the plan says it reuses:**
  - `var/benchmarks/strat-workflow/` (`scripts/seed_scenario.py`,
    `mixed_state.py`, `check_run.py`, `run-workflow.sh`, `selfcheck.sh`,
    `archive_run.py`, `workflows/run-test.yaml`, `data/`, `vars/`);
  - `var/demos/end-to-end/` (`workflows/import-repo.yaml`, `reset-jira.yaml`,
    `run-epic-decompose.yaml`, `run-rfe.yaml`, `step_types/`);
  - `var/demos/strat-dashboard-sme-loop-test/`.
- **Dashboard job orchestrator:** `src/dashboard/k8s_orchestrator.py`, for
  the per-job relay project and image questions.
- **markovd CLI usage:** `.ledger/notes/markovd-cli.md`.

epic-creator and rfe-creator are not checked out at the versions the plan
pins. Say where a claim about them can't be verified locally.

## What to assess

Report findings in order of severity, and give each one an evidence pointer
(`path:line`).

1. **Correctness against the code.**
   - Does each scenario (D1–D11, M1–M8) test what the code actually does?
   - Are the planned assertions right: labels, attachment naming,
     newest-wins, byte-identical description and summary, `ResolveError`
     with exit 3, the handoff gap set?
   - Does the "How strat-creator and Claude are started" section match the
     harness steps in `.fullsend/strat-single/strat-single.yaml` and
     `strat-batch`, including the environment those steps need? What would
     differ outside Fullsend that the plan doesn't list?
2. **Goal coverage.** The stated goal is to show Initiative support works,
   that it doesn't interfere with the RFE → Feature flow, and that it works
   for single tickets and batches. What is missing, or too weak to show
   that?
   - Is the reading of "mixed batches" right: rejected in one run, tested
     as a shared project?
3. **Feasibility.** Steps that are likely to fail or need more than the plan
   allows:
   - emulator gaps the plan doesn't anticipate;
   - assumptions about the existing harness scripts that won't hold at
     `pr-100`;
   - the dashboard changes (per-job relay project, per-job image);
   - the plan's Claude version-pin removal and its caveat;
   - the mid-run SME edit for D10 and M3.
4. **Determinism and isolation.**
   - Are the Phase 2 runs genuinely free of models?
   - Is the Jira reset policy, with its idempotence-repeat exception, sound?
   - Can the M6/M7 shared-input restore be done?
   - What can leak between runs?
5. **Process rules.** Are the plan's own rules consistent and workable?
   They are: runs only in markovd, `markovd-cli` instead of ad-hoc shell,
   readable workflows, breakpoints, findings recorded in the var folder, and
   the relay client key kept in `vars.yaml`.
   - Point out any rule that contradicts another part of the plan or the
     task's acceptance criteria.
6. **Sequencing.** Is the phase order right? Is anything done before its
   prerequisite, or deferred too late?

## Output

A single markdown document:
- a one-paragraph verdict;
- a findings table with columns: severity (blocker, major, minor, nit),
  area, finding, evidence, suggested change;
- a short list of what you checked and couldn't verify.

Don't restate the plan.
