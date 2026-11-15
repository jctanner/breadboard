# Task: Initiative-strategy Markov-flow test (strat-creator PR #100)

## Goal

Devise and build a deterministic, emulator-backed end-to-end test of the
`initiative-strategy` work type from strat-creator PR #100, driven by a Markov
workflow in this repo. This is the AISDLC-301 story-3 test bed: the jira
emulator is the named test bed for the Initiative failure cases, and PR #100
currently has no human review. The test must pin the behaviors the 2026-11-04
technical review verified in code, plus the two real bugs it found (expected-fail
pins, so the fixes flip them to green).

## Constraints

- **Read-only toward production.** `JIRA_SERVER` and friends must point at the
  local jira emulator, never `issues.redhat.com`. From this host the emulator
  is `https://jira.local` (see `/etc/hosts`); workflows running in-cluster use
  the `*.ai-pipeline.svc.cluster.local` names, as `var/demos/end-to-end/vars.yaml`
  does. Whatever the transport, the test must refuse a non-local `jira_base`.
  No pushes to upstream remotes: no opendatahub-io or fullsend-ai PRs, no
  GitLab MRs, no fork updates. Pushes to github.local (the local GitHub
  emulator) are expected. Breadboard harness commits are pushed to
  Breadboard's own repository when the user asks, because jobs clone
  Breadboard at a pushed commit. Local scratch worktrees and branches are
  fine. (Reconciled with the plan on 2026-11-04.)
- **No LLM in the deterministic path.** Drive the strat-creator Python scripts
  directly (`shell_exec` or a dashboard script job), not `agent_job` steps.
  A model-gated refine/review pass may exist as a separate, clearly-marked
  workflow but is not part of the pass/fail contract.
- **Do not modify PR #100 to make tests pass.** Results that qualify PR #100
  come from the pristine lane: upstream SHAs, unmodified. A patch that is
  unavoidable goes on a labelled compatibility-lane branch in github.local,
  applied separately to each compared ref, and is recorded with its reason.
  The Claude version-check removal is one such patch. Patches are never
  pushed upstream. See the plan's "Code lanes".

## Inputs — read these first

Program context, already on this machine in
`.ledger/reviews/2026-11-04-initiative-support/` (paths relative to this
repo's root):

- `initiative-support-dossier-2026-11-04.md` — what initiative support is,
  status, and the technical review record (F2/M2, M1, and the minors). The
  scenario list below maps to its findings.
- `initiative-support-evidence-2026-11-04.md` — verbatim sources.
- `initiative-support-tech-review-brief-2026-11-04.md` — how PR #100 was
  reviewed here on 2026-11-04.
- `claude-findings.md` / `codex-findings.md` — the reviewers' full texts,
  including reproductions for F2/M2 and mutation experiments for the pin tests.

Code under test:

- `opendatahub-io/strat-creator` PR **#100** (head `e4fca89` at review time —
  re-check before starting). The existing checkout at
  `checkouts.tmp/jctanner-fullsend-ai/strat-creator` is on a **different
  branch** (`feat/isolate-stale-batch-tickets`, the #93 recovery work) — do
  not disturb it. Fetch PR #100 into its own worktree or clone under
  `checkouts.tmp/` (e.g. `git fetch origin pull/100/head:pr-100`).
  The key files: `types/initiative-strategy/type.yaml`,
  `types/rfe-strategy/type.yaml`, `scripts/push_strategy.py`
  (`_push_same_ticket`), `scripts/pull_strategy.py`, `scripts/import_strategy.py`,
  `scripts/type_registry.py`, `tests/test_epic_handoff.py`,
  `tests/fixtures/epic-decomposer-contract.yaml`, and the pin tests.
- The type contract in brief: source = RHAISTRAT Initiatives; intake gate =
  `initiative-autofix-rubric-pass` label; relation `self` (same ticket);
  strategy lives in the append-only attachment `{issue_key}-strategy.md`;
  description/summary are rfe-creator's and are never read or written on the
  same-ticket path; skip is label-based (`strat-creator-rubric-pass` /
  `-needs-attention` / `-processing`), not attachment-based; local draft
  prefix `ISTRAT-`; `source_ref_field: source_initiative`.

Markov conventions in this repo:

- `var/demos/end-to-end/` — directory-workflow shape: `meta.yaml`, `vars.yaml`
  (emulator endpoints, `jira_projects` incl. RHAISTRAT), `workflows/`,
  `step_types/` (reuse `jira_api`), and the `reset-jira` workflow for
  isolation between scenarios.
- `var/markov-workflows/rfe-to-strategy.yaml` — the single-issue flow shape
  (idempotent steps, `when:` guards, artifact checks).
- `.ledger/tasks/current/strat-workflow-eval-script-mode.md` — the dashboard
  script-job API (`/api/jobs/submit` with `script` + optional `repo`/`ref`
  clone) is one viable way to run the strat-creator scripts from a workflow;
  a plain `shell_exec` in a runner with a mounted workspace is the other.
  Choose one and say why in the README.

Emulator prerequisite check (do this before designing):

- The emulator source is in `checkouts/jira-emulator` (already cloned here).
  Verify it supports what the scripts need: custom issue types (Initiative in
  RHAISTRAT), attachment upload/list/download with revision history
  (append-only, newest-wins), labels, issuelinks (Cloners), and
  description-field PUTs. If something is missing, either extend the emulator
  (preferred, it is ours) or stub at the HTTP layer — record which and where
  the boundary is. A rebuilt emulator image must be re-imported via
  `deploy/scripts/05b-build-jira-emulator.sh` before the K3s service sees it.

## Scenarios

Each scenario is: seed emulator state → run the scripts → assert via
`jira_api` steps and gates. Seeding and assertions are plain scripts, not
agents. Reset (`reset-jira` pattern) between scenarios.

1. **Default-off.** Run the default intake (no `--type`). Assert: no
   Initiative is selected, nothing written under initiative paths, rfe-strategy
   behavior untouched. Also assert the failure mode: an Initiative with a
   Cloners link cannot enter the default flow except via M1's bug (scenario 6).
2. **Intake gate.** With `--type initiative-strategy`: only
   `initiative-autofix-rubric-pass`-labelled Initiatives enter; unlabeled and
   `initiative-autofix-needs-attention` ones are excluded.
3. **Same-ticket create/push.** Assert: newest attachment on the Initiative is
   `{key}-strategy.md` containing the Strategy section and the Staff Engineer /
   SME Input section; description and summary byte-identical before/after;
   no `[DRAFT]` prefix anywhere; `strat-creator-processing`/`-auto-refined`
   labels applied per the descriptor's conventions.
4. **Label-based skip semantics.** Initiative with an existing strategy
   attachment and *no* station labels → imported and refined (SME input in
   the attachment preserved). Same Initiative with `strat-creator-rubric-pass`
   (or `-needs-attention`, `-processing`) → skipped. An attachment alone never
   causes a skip.
5. **F2/M2 pin (expected-fail).** SME edits the newest attachment mid-run →
   the change is invisible until push; at push `verify_staff` raises a plain
   `ValueError`, not `StaleTicket`, so the batch is not isolated the way #93
   isolates description-side edits. Pin as expected-fail.
6. **M1 pin (expected-fail).** An RHAIRFE with a Cloners link to an
   RHAISTRAT Initiative → `find_strat_clones`/the processed-lookup treat the
   Initiative as the RFE's STRAT. Pin as expected-fail.
7. **Handoff pins.** Run the PR's `tests/test_epic_handoff.py` as a sub-step
   and assert the pinned gap set is exactly `{issue_type, target_version}`
   (the Epic-Decomposer never selects an Initiative until AISDLC-61).
8. **(Stretch, note only.)** Concurrent attachment publication: the two-hour
   Initiative schedule overlapping a long batch, host-local `flock` limits
   (Codex F4). Out of scope unless cheap; record as a follow-up either way.

## Deliverables

- `var/demos/rhaistrat-initiative-tests/` — directory workflow: `meta.yaml`,
  `vars.yaml` (emulator-only endpoints; refuse to run against a non-local
  `jira_base`), seed/reset workflows, the main test workflow, `step_types/`
  (reuse `jira_api`), assertion helper scripts, and a README with exact run
  commands and the runner-mechanics choice justified.
- Expected-fail pins implemented as named gate rules or a marker the run
  report surfaces distinctly, so a fix on either side is visible.
- A run record: findings, expected-fail status, emulator gaps found (and how
  bridged), in `var/demos/rhaistrat-initiative-tests/findings.md`; this
  file's Status section links to it.
- Move this file to `tasks/current/` while working; back to `pending/` or
  `done/` per outcome.

## Acceptance criteria

Criteria were updated 2026-11-04 to match the plan's scenario ids. The task's
original scenarios 1–7 correspond to D1, D2, D3, D5, D10, D9 and D11.

- [x] Phase 0 recorded: the inventories, the runner contract, the emulator
      capability report (issue types, attachments with revisions, links,
      labels, request-body audit, attachment-inclusive checkpoints), with any
      gaps bridged and documented.
- [x] *Repeatability:* the no-model scenarios not pinned pass twice, each
      time from its own clean scenario reset, with no LLM calls in the path.
      These are R1–R2, D1–D4, D6, D7-run, D8, D10b, D11, D5s(a), and every
      D5 cell not pinned.
- [x] *Idempotence:* D3's, D6's and D8's no-reset repeats change nothing,
      apart from documented volatile fields.
- [x] The expected failures are pinned, with the exact failure recorded (the
      exception type or exit code, and the ticket state): D5's P-11 cell,
      D5s(b), D7-reg's silent case, D9 and D10.
- [x] D11 asserts the pinned gap set, and any change to it fails the run.
- [x] Qualifying claims about PR #100 come only from pristine-lane runs.
      Compatibility-lane results are labelled as such.
- [x] No pushes, PRs or MRs to upstream remotes. Pushes go only to
      github.local, and to Breadboard's own repository for harness commits,
      when the user asks. Jira writes go only to the local emulator.
- [x] README documents how to run it and how long it takes; the whole
      deterministic path runs in minutes, not hours.
- [x] Every scenario and model result comes from a markovd run (imported with
      `markovd-cli`, started with `runs create`), and is recorded by its run id.
- [x] Set-up, preflight, imports and archiving are workflows too, driven with
      `markovd-cli`; any direct call is recorded as a CLI gap.
- [x] Every workflow, step-type, vars and script file meets the plan's
      "Readable workflows" rule: purpose headers, a description on every step,
      commented sections and variables, scenario ids in names.
- [x] Status section of this file updated with the outcome and follow-ups
      (concurrency, eval dataset seeding, chai-bot surface).

## Status

Done 2026-11-06. Planned 2026-11-04 in
[the test plan](../../plans/initiative-strategy-test-plan.md); every result
and run id is in [the findings log](../../../var/demos/rhaistrat-initiative-tests/findings.md),
and the outcome in the
[final report](../../../var/demos/rhaistrat-initiative-tests/report.md).

- **Outcome:** Initiative support works and doesn't interfere with
  Features (M1 to M7 pass; RFE path unchanged against `pr-100-base`; RFE and
  Initiative batches on the shared project touch only their own tickets).
  One blocking defect, P-15: an Initiative from rfe-creator fails
  validation on `strat-creator-auto-created` (R1, M8). Further defects:
  F2/M2, M1, P-30, P-11, P-14, P-34, P-9 in strat-creator; P-12, P-23 in
  epic-creator PR #40; P-27 in Claude Code 2.1.318.
- **Acceptance notes:** the M4 end-state snapshot was taken with a direct
  emulator admin call (recorded in the findings log); FX now makes the
  fixture snapshot from a workflow. The compatibility lane ran M1 and M2,
  not M4.
- **Bugs:** `.ledger/bugs/open/` (one file per defect above),
  `.ledger/bugs/fixed/rhaistrat-initiative-tests-emulator-and-harness.md`.
- **Upstream:** two request-changes reviews posted 2026-11-06 (verified on
  GitHub 2026-11-07), both from the drafts in
  `.ledger/notes/initiative-upstream-drafts/`:
  - `fullsend-ai/strat-creator#100` (14:53 UTC) from
    `strat-creator-pr100-review.md`, covering P-15/P-33, F2/M2, M1, P-30,
    P-11, P-14 and P-9;
  - `fullsend-ai/epic-creator#40` (16:26 UTC) from
    `epic-creator-pr40-review.md`, covering P-12 (the RHOAIENG/RHAISTRAT
    binding) and P-23 (the four `test_fullsend_package.py` failures).
  Still unfiled: the epic-creator binding issue
  (`epic-creator-pr40-initiative-project.md` — substance covered by the
  posted review), and P-27 (Claude Code 2.1.318; user decision 2026-11-07,
  ignore unless it recurs). P-34 was later revised and filed as #108. The
  earlier 2026-11-05 "not filing" decision is superseded for the two
  reviews.
- **Spend:** $146.88 API-equivalent on relay project
  `rhaistrat-initiative-tests`, in four approved chunks.

**Follow-ups** (not part of this task):
- P-34 filed 2026-11-07 as `fullsend-ai/strat-creator#108` after a
  four-way pre-filing review (`.ledger/reviews/2026-11-07-p34-verification/`);
  P-27 will not be filed unless it recurs (user decision, 2026-11-07);
  optionally file the epic-creator binding issue, whose substance is
  already in the posted #40 review; follow the posted #100, #40 and #108
  items;
- the held Breadboard commit: this directory, the dashboard per-job relay
  and image overrides, the pipeline-agent `CLAUDE_CODE_VERSION` build arg,
  the markovd CA mount, the plan and these ledger files;
- the Initiative eval dataset, a scheduled Initiative job, Fullsend and
  OpenShell integration, and the chai-bot surface;
- emulator seed gaps worked around in the scenarios: RHAI project,
  `Outcome` issue type, Target Version field, Approved transitions;
- not exercised: rfe-creator splits, P-14 with a real needs-attention
  Initiative, an unbroken M8 RFE chain to Epics.
