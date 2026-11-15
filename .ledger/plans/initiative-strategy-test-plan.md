# Initiative-strategy testing (strat-creator PR #100)

**Status:** proposed 2026-11-04. Revised the same day after two Codex reviews:
[round 1](../../var/demos/rhaistrat-initiative-tests/reviews/codex-plan-review-2026-11-04.md)
and
[round 2](../../var/demos/rhaistrat-initiative-tests/reviews/codex-plan-review-2026-11-04-r2.md).
Decisions are at the end. Phase 0 started 2026-11-04; **done 2026-11-06**, Phases 0 to 4.
Outcome: [final report](../../var/demos/rhaistrat-initiative-tests/report.md).

**Task:**
[initiative-strategy-markov-flow-test](../tasks/done/initiative-strategy-markov-flow-test.md).
**Background:** [initiative-support review](../reviews/2026-11-04-initiative-support/).
**Findings log:**
[`var/demos/rhaistrat-initiative-tests/findings.md`](../../var/demos/rhaistrat-initiative-tests/findings.md).

## Goal

Show that Initiative support in strat-creator works, and that it does not
interfere with the existing RFE → STRAT (Feature) flow. Cover:

- one ticket at a time, for each type;
- batches of each type;
- both types working against the same Jira project, RHAISTRAT.

The chain under test is:

1. rfe-creator, which reviews Initiatives and labels them;
2. strat-creator, which writes the Initiative strategy;
3. epic-creator, which plans Epics from the strategy.

The RFE → Feature flow runs through the same three tools beside it.

Fullsend, `fullsend run` and OpenShell are not used anywhere in this plan;
they are later integration work. Everything runs as Markov workflows in
markovd, using Breadboard's dashboard jobs, the Jira emulator and the GitHub
emulator.

## What "mixed" means here

A real run can't be given both types.
- **Managed preparation** (`.fullsend/shared/prepare_run.py`) takes the type
  from `STRAT_TYPE`; empty means `rfe-strategy`.
- **Single mode** takes one `RFE_KEY` and checks it against that type's
  input pattern. Batch mode uses the type's own discovery JQL.
- **No `resolve()` call:** preparation never calls `type_registry.resolve()`,
  so it never sees a list of ids (P-9, corrected).

The registry's id rules are reached only through its CLI,
`scripts/type_registry.py resolve`. The strategy-signoff skill calls it with
one artifact and one id. Both descriptors use the key prefix `RHAISTRAT-`,
and the registry never looks up a ticket's Jira issue type.
Measured at `e4fca89`, headless:

| Input to the registry | Result |
| --- | --- |
| `RHAISTRAT-5` (an Initiative) and `RHAIRFE-7` | `rfe-strategy`, no error: latent, because no production path passes such a list |
| `RHAISTRAT-5` alone | `ResolveError`, exit 3 ("ambiguous type") |
| `ISTRAT-1` and `RHAIRFE-7` (local ids) | `ResolveError`, exit 1 ("conflicting type signals") |

So "mixed" is tested at three levels:

1. **Registry (D7-reg):** the cases above, through the registry CLI. The
   silent first case is pinned as a latent defect.
2. **Managed preparation (D7-run):** inputs a real run can actually receive.
   Each must be refused with exit 1 and zero Jira writes:
   - an Initiative key with `STRAT_TYPE` empty;
   - an RFE key with `STRAT_TYPE=initiative-strategy`;
   - `STRAT_TYPE=initiative-strategy` with `CONFIG_FILE` set, or in resume
     mode;
   - an unknown `STRAT_TYPE`.
3. **Shared project (D8, M4):** Initiative runs and RFE-strategy runs on the
   same RHAISTRAT seed, one after another and overlapping. Each run touches
   only its own tickets. Finding M1, RFE clone lookups that don't filter by
   issue type, belongs here.

## Facts established while planning (2026-11-04)

- **Repositories:** strat-creator, rfe-creator and epic-creator are under
  `fullsend-ai` on github.com; `opendatahub-io/*` redirects there.
  - **strat-creator PR #100:** `fullsend-ai/strat-creator#100`, open, head
    `e4fca89`, base `15b93ac`, 37 commits, 86 files.
  - **rfe-creator:** main is `a1b246e` (Release 0.4.0). The local
    `checkouts.tmp/opendatahub-io/rfe-creator` is stale (`15b924c`,
    2026-10-06) and predates its Initiative type (#274).
  - **epic-creator:** main is `79b711d`.
    - Its PR #40 (AISDLC-61, open, head `424bffd`) "reads an Initiative's
      approved `{key}-strategy.md` attachment and plans RHAI Epics with the
      original Initiative as their parent". That is the downstream half of
      PR #100's handoff gap.
    - CI on that PR reports 464 passed, 1 skipped and 4 failed (Fullsend
      packaging tests).
  - **Not checked out at the pinned versions:** rfe-creator and
    epic-creator. Their intake, review, parent-field and submission contracts
    are unverified until Phase 0 reads them.
- **github.local:** it has `opendatahub-io/strat-creator`, which the strat
  benchmark uses. It has no rfe-creator and no epic-creator. The
  `fullsend-ai` org exists there.
- **Model Relay:**
  - The upstream account `vertex-strat-evals` ("Vertex strategy
    evaluations") is a Google service account for GCP project
    `central-sdlc-ai-eng`. Its token `expires_at` shows 2026-10-27, so a live
    call has to confirm it still refreshes.
  - Dashboard jobs get the relay project from the dashboard Deployment
    (`PIPELINE_MODEL_RELAY_PROJECT`, Secret `gcp-credentials-relay`).
- **Dashboard jobs:**
  - `src/dashboard/k8s_orchestrator.py` hard-codes `pipeline-agent:latest`
    in two places (around lines 439 and 991).
  - It appends `extra_env` after its own variables (around line 585), and
    mounts the credentials Secret Deployment-wide (around line 699).
- **Claude Code version (P-8):** strat-creator's plugin
  (`check_claude_runtime.py`, from PR #85's S1 hardening) accepts exactly
  Claude Code 2.1.296. The latest is 2.1.318, and the agent image installs
  Claude unpinned.
- **Jira emulator** (`checkouts/jira-emulator`, `621136d`):
  - It seeds RHAISTRAT with Feature, Initiative and Sub-task, and supports
    attachments, issue links and link types.
  - Attachment selection in strat-creator uses creation time, with the
    attachment id as tie-breaker.
  - Snapshots copy only the SQLite database, not the attachment files
    (P-10).
- **Same-ticket preparation (P-11, corrected):** `resume_point()` returns
  `create` whenever `strat-creator-auto-refined` is missing, before checking
  the gate labels.
  - Acquisition then excludes the blocking labels: `processing`,
    `needs-attention` and `human-sign-off`.
  - So only a `strat-creator-rubric-pass` Initiative without `auto-refined`
    is actually re-created.
- **Phase 0.2 inventories** (`var/demos/rhaistrat-initiative-tests/phase0/`)
  found three cross-repo contract gaps and a validator defect. They are
  findings P-12 to P-16, and the scenario rows below use them.
- **Shared-ticket lock guard:** both descriptors set
  `derived_required_label: strat-creator-auto-created`. The Initiative
  descriptor itself flags this as unresolved for a shared ticket.

## Principles

- **Emulators only:**
  - Jira is the emulator, and every workflow refuses any other `jira_base`.
  - Pushes go only to github.local, and to Breadboard's own repository for
    harness commits; the Breadboard pushes happen when the user asks.
  - No pushes, PRs or MRs to upstream strat-creator, rfe-creator,
    epic-creator, or any gitlab.com project.
- **Code lanes:**
  - **Pristine lane:** upstream code at its recorded SHA, unmodified.
  - **Compatibility lane:** patched copies.
    - Each patch is one commit, applied separately to each ref it is compared
      on, on a branch named `test/initiative/<ref>/<topic>`. For example:
      `test/initiative/pr-100/no-claude-version-pin` and
      `test/initiative/pr-100-base/no-claude-version-pin`.
    - For every comparison, the findings log records the original SHA, the
      patch commit, the resulting SHA and the image digest.
  - **Qualification comes from the pristine lane:** a result counts toward
    PR #100 only if it was made in the pristine lane. Compatibility results
    show how the code behaves on the latest Claude, and are labelled that
    way.
  - **Upstream:** patches never go upstream unless the user says so.
- **Deterministic first:** prove the harness and the Jira-facing behaviour
  without a model before paying for inference.
- **Record as we go:** every finding goes into the findings log when it is
  found, with evidence: markovd run id, commits, observed result.
  - Defects also get a bug file: emulator bugs in the emulator's ledger,
    Breadboard bugs in `.ledger/bugs/open/`.
  - Upstream defects get problem-only issue drafts in
    `.ledger/notes/initiative-upstream-drafts/`, linked from the findings
    log. Nothing is filed without the user's approval.
- **Breakpoints:** each phase ends with a stop for review. The stop shows a
  report and something to look at in markovd. The next phase starts only
  after a go.
- **Spend:** every model call needs approval first, with its model, ticket
  count and expected cost stated. The Phase 0 relay probe counts too.
- **Runs happen in markovd:** every scenario, set-up and check is a markovd
  run, and is reported by its run id.
  - The directory is imported with `markovd-cli projects sync` and
    `projects import … --kind directory`. Runs are started with
    `markovd-cli runs create`, from the repository root, so that
    `.markovd-cli-config.toml` applies.
  - No result comes from `markov run` on the host, or from a script run by
    hand.
- **Operate through `markovd-cli`, not ad-hoc shell:**
  - **Operator commands:** `projects sync` and `import`,
    `workflows validate` and `diagram`, then `runs create` with `--var` or
    `--vars-file`, `runs wait`, `markovd-cli --output json runs get`,
    `runs logs` and `runs cancel`. Global flags such as `--output` go before
    the resource, per `.ledger/notes/markovd-cli.md`.
  - **Set-up and checks are workflows too:** the emulator probes, relay
    set-up, repo imports, snapshots and archives are all workflows. Their
    steps make the Jira, GitHub, relay and Kubernetes calls.
  - **Exceptions:** a direct call only for something the CLI cannot do. It is
    recorded as a CLI gap, and gets a markovd task if it recurs.
- **One test run at a time on the emulator:** every coordinating workflow
  first checks that no other run of this directory is active. Resets,
  restores and seeding never overlap.
- **Readable workflows:** every file under
  `var/demos/rhaistrat-initiative-tests/` is written for a person reading it
  cold. That covers `meta.yaml`, `vars.yaml`, `rules.yaml`, `workflows/`,
  `step_types/` and `scripts/`.
  - **File headers:** every file opens with a comment saying:
    - what the file is for, and where it sits in the flow;
    - its inputs and outputs;
    - what it asserts or changes, including any Jira writes.
  - **Steps:** each step has a plain `name` and a `description`. Comments
    explain why a step exists or is ordered as it is.
  - **Layout:**
    - steps are grouped into commented sections (set-up, seed, run, check,
      archive) in run order;
    - a workflow does one job, and shared sequences are sub-workflows;
    - shell longer than a few lines moves to `scripts/`, with a header and a
      usage line.
  - **Variables:**
    - every variable in `vars.yaml` has a comment giving its meaning, its
      allowed values and its default;
    - expected-failure pins name the finding they pin, and what a fix would
      change.
  - **Names:** scenario ids appear in workflow, step and gate names.
  - **README:** a diagram of the workflow tree, and one line on every file.
  - **House style:** match the strat-workflow benchmark's `vars.yaml` and
    end-to-end's workflows.
  - **Review:** readability is reviewed at each breakpoint.

## Existing harnesses this builds on

- **`var/benchmarks/strat-workflow/`:** the strat-creator test harness.
  - Its per-run flow, `workflows/run-test.yaml`, seeds, runs a dashboard job
    and checks the result.
  - Scenario data lives in `data/`, and tiers, arms and models in `vars/`.
  - **Scripts:**
    - `seed_scenario.py` checks seeding against the commit's own discovery
      JQL;
    - `mixed_state.py` has the mixed-state fixture, a check that runs before
      any model call, and a model-free repeat after cleanup;
    - `check_run.py` runs scripted checks; `selfcheck.sh` checks relay
      routing; `archive_run.py` and `require_archive.py` archive evidence;
    - `run-workflow.sh` is the launcher outside Fullsend.
  - **RFE-only:**
    - the scripts load `pipeline-settings.yaml`, require the benchmark's
      release label, seed RHAIRFE and Feature records, and validate RFE
      discovery;
    - `run-workflow.sh` rejects a single `RHAISTRAT-*` argument.

  Initiative support therefore means new descriptor-aware scripts in this
  directory, reusing the benchmark's helpers. Benchmark behaviour, defaults,
  tiers and pins stay unchanged.
- **`var/demos/end-to-end/`:**
  - `workflows/import-repo.yaml` imports a repo into github.local.
  - `reset-jira.yaml`, `seed-jira-project.yaml` and
    `seed-jira-components.yaml` handle reset and seeding, including the
    components epic-creator needs.
  - Its `step_types/` (`jira_api`, `github_api`, `github_admin_api`,
    `dashboard_api`, `agent_job`) are reused here.
  - `run-epic-decompose.yaml` is a pattern only, not reused as it stands:
    - it passes a ticket straight to the skill, so epic-creator's own intake
      never runs;
    - it hard-codes `@main` and clones `submit.py` unpinned into a reused
      directory;
    - it fakes a passing review, and bypasses component validation with an
      empty file.
- **`var/demos/strat-dashboard-sme-loop-test/`:** an SME edit made in Jira as
  `sme-reviewer`. It is the pattern for D10 and D10b.
- **`var/demos/strat-pipeline-replication/scripts/bootstrap_topology.py`:**
  mirrors local branches into github.local.

Jobs clone Breadboard at a pushed commit (`breadboard_ref`), so harness
changes are pushed before the runs that use them.

## Run environment

- **Resets belong to the scenario.**
  - Each scenario's coordinating workflow resets and seeds Jira once at its
    start. Its child operations can never reset.
  - D8 is one reset followed by three runs, and M4 is one reset followed by
    two overlapping runs.
  - An idempotence repeat (below) is a child operation on the state its
    scenario left.
- **Repeatability and idempotence are different checks.**
  - *Repeatability:* the whole scenario passes twice, each time from its own
    reset.
  - *Idempotence:* inside one scenario, a second pass on the state the first
    pass left changes nothing.
  - "Nothing" means the same attachment inventory and content hashes, links,
    comments and labels. Documented volatile fields, such as timestamps and
    ids, are excluded.
- **Checkpoints for shared input.**
  - A checkpoint is a quiescent copy of the emulator database together with
    its attachment files.
  - Before a checkpoint is used, the emulator change from P-10 must exist.
  - After every restore, wait for the API to be ready, then verify the
    attachment ids, timestamps, file names and content hashes against the
    checkpoint's manifest.
  - Consumer filesystem state (clones, artifact directories) is reset
    separately for each run.
- **Request audit.**
  - Byte comparison of a field's value can't catch a write that sets the same
    value again. The forbidden same-ticket description and summary PUTs are
    therefore also checked against the emulator's request log.
  - The audit is scoped to the operation under test: seeding and clean-up
    are excluded.
  - Phase 0 checks whether the emulator records request bodies. If it
    doesn't, that's an emulator change.
- **Model Relay:**
  - The project `rhaistrat-initiative-tests` and its client key are set up
    once, and reused.
  - The client key is stored in `vars.yaml`, which the user has approved.
  - Jobs write their Vertex credential file from those vars at start-up.
    Phase 0 verifies the pod actually uses that file, not the
    Deployment-mounted Secret.
- **Other shared services:** MLflow, Observatory and the artifact volumes are
  not wiped. Each run writes to its own MLflow experiment and archive
  directory.

## Phase 0: preflight (no model runs; one approved relay probe)

0.1 **Pin and read the code.**
- Record SHAs for PR #100 (head and base), rfe-creator main, epic-creator
  main, and epic-creator PR #40 (head and base).
- Clone rfe-creator and epic-creator at those SHAs into `checkouts.tmp/`,
  read-only, so the inventories below can be checked against code.

0.2 **Inventories.** Done 2026-11-04 by reading the code: the four files in
`var/demos/rhaistrat-initiative-tests/phase0/`, with findings P-12 to P-16.
Each covered:
- **strat-creator `pr-100`:**
  - every Jira call, JQL query, field and label used by intake, preparation,
    the same-ticket push, freshness and lock release;
  - the Initiative intake JQL as rendered from
    `config/initiative-settings.yaml`.
- **rfe-creator:** the Initiative review's outputs, its labels
  (`initiative-autofix-*`), the description shape, and any field
  strat-creator reads.
- **epic-creator, main and `pr-40`, kept separate:**
  - its discovery entrypoint and JQL;
  - how it reads a strategy (attachment or description);
  - its review gate and component validation;
  - the Epic writes: issue type, project, the parent field or link to the
    Initiative or Feature, labels, and the epic↔repo mapping fields.
- **The runner contract:** what `fullsend run` gives the harness scripts,
  which `run-strat.sh` must reproduce. The sources are PR #100's
  `.fullsend/` scripts, the harness YAML, `prompt.md`, the Fullsend runner
  source in `checkouts.tmp/jctanner-fullsend-ai/fullsend`, and the
  benchmark's `run-workflow.sh` wiring. At least:
  - the output directory and schema variables: `FULLSEND_OUTPUT_DIR`,
    `FULLSEND_OUTPUT_SCHEMA`, and the iteration directory holding
    `output/agent-result.json`;
  - `FULLSEND_VALIDATED_ITERATION_DIR`, `REPO_DIR`, `TARGET_REPO_DIR`,
    `STRAT_STATE_DIR` and `STRAT_PUBLISH_DIR`;
  - prompt loading, and the `fullsend-check-output` command the prompt calls
    on failure;
  - exit code 78 ("nothing to do") from preparation, post-processing gated
    on validation, and lock release that always runs.

0.3 **Emulator capability probes.** This is a workflow,
`workflows/preflight-emulator.yaml`, run from a reset. It probes everything
in the inventories:
- Initiative and Epic issue types, and their fields.
- The rendered intake JQL: issue type, `labels =`, `labels not in`,
  ordering.
- Label `update` verbs, without overwriting other labels.
- Attachments: same-name uploads, listing order and timestamps, content
  download, no pruning.
- Cloners links in both directions, and the Epic parent field or link.
- Comment authorship and `myself`, the changelog, and `updated`.
- Request-body logging, for the request audit.
- Snapshots with attachments (P-10), restores, and readiness after a
  restore.
- Reset and seed time.

Each gap is fixed in the emulator (preferred), or stubbed at the HTTP layer
with the boundary recorded. Emulator patches follow these rules:
- **Rebase first:** immediately before patching, fetch and rebase
  `checkouts/jira-emulator` onto `origin/main` (user rule, 2026-11-04). The
  rebased base SHA goes in the findings log.
  - On 2026-11-04 the checkout was clean and level with `origin/main` at
    `621136d`, which is the deployed version.
- **Emulator conventions:** read its `CLAUDE.md` before changing it. Each
  fix gets a bug record in its own ledger and regression tests.
- **Deploy:** a rebuilt image is imported with
  `deploy/scripts/05b-build-jira-emulator.sh`.

0.4 **Relay project, set up once.** This is the workflow
`workflows/setup-relay.yaml`, run once.
- It creates `rhaistrat-initiative-tests`, routed to `vertex-strat-evals`,
  and issues the client key. The key goes in `vars.yaml`.
- One probe call, approved in advance (a few tokens), checks that the
  upstream token refreshes, that routing is correct, and that telemetry
  records the call under the new project.

0.5 **Dashboard prerequisites.** These Breadboard changes are scoped,
tested, deployed and regression-checked here:
- **Per-job image:** an `image` argument limited to local `pipeline-agent:*`
  tags. It is applied at both image construction sites and passed through
  the job API and its annotations.
- **Per-job relay project:** credentials written inside the job from the
  vars, and the effective variables and credential path checked inside a
  real pod. This includes the precedence of `extra_env` over the dashboard's
  own variables, and that the Deployment-mounted Secret is not used.
- **Deployment:** `make host-rebuild-dashboard`. One existing benchmark
  dry-run job must still run unchanged as a regression check.

0.6 **Agent images.** Both are built from `deploy/pipeline-agent/Dockerfile`,
with a new `CLAUDE_CODE_VERSION` build argument (default: unpinned).
`pipeline-agent:latest` stays untouched. The exact version of each image is
recorded.
- **`pipeline-agent:rhaistrat-initiative-tests`:** the latest Claude Code,
  for the compatibility lane.
- **`pipeline-agent:rhaistrat-initiative-tests-2.1.296`:** the qualified
  version, for the pristine lane.

0.7 **Rendezvous for mid-run edits.** M3a and M3b have to edit a ticket while the
Workflow runs, before it pushes. The proposed mechanism:
- a test-supplied Claude Code `PreToolUse` hook, passed with `--settings` on
  the `claude -p` command line;
- it matches the push command, writes an "at push" marker, and waits, with
  a timeout, for an acknowledgement file from the workflow;
- this changes no strat-creator code.

Phase 0 checks that the hook fires inside Workflow step agents, and that it
coexists with the plugin's own hooks.
- **Moved to Phase 1.6 (2026-11-05):** the check needs strat-creator's plugin
  loaded, because its own `PreToolUse` hooks on `Workflow` are what the
  rendezvous hook must coexist with. The plugin first exists in a job once
  Phase 1 has put strat-creator in github.local, so the check runs in the
  1.6 clone-check job.

**Breakpoint A:** the inventories, the runner contract, the emulator
capability report with its gaps and fixes, the relay project with its probe,
and the dashboard and image changes, all in the findings log with run ids.

## Phase 1: source repositories in github.local

These run as the workflow `workflows/import-sources.yaml`, built from
end-to-end's `import-repo.yaml`. It is idempotent and never force-pushes.

- **1.1 strat-creator:** create `fullsend-ai/strat-creator` with branches
  `main`, `pr-100` (`e4fca89`) and `pr-100-base` (`15b93ac`).
- **1.2 rfe-creator:** create `fullsend-ai/rfe-creator` with `main` at the
  Phase 0 SHA.
- **1.3 epic-creator:** create `fullsend-ai/epic-creator` with `main`,
  `pr-40` and `pr-40-base`.
- **1.4 Compatibility patches:**
  - `test/initiative/pr-100/no-claude-version-pin` and
    `test/initiative/pr-100-base/no-claude-version-pin` remove the version
    check, each applied separately to its own ref.
  - `test/initiative/pr-40/initiatives-in-rhaistrat` (`ab1e8b0`) binds
    epic-creator's `rhai-initiative` workload to RHAISTRAT instead of the
    stale RHOAIENG (P-12, user decision 2026-11-05). Phase 3 runs epic-creator
    from this branch.
  - Other patches follow the same pattern, one topic each.
- **1.5 Remote URLs:** every hard-coded URL the code reaches at run time
  (the data repo, architecture context, GitLab) is pointed at an emulator or
  disabled, and recorded.
- **1.6 Clone checks:** these move here from Phase 0. One dashboard job
  clones each repo at each pinned ref, reaches `jira.local` in-cluster, and
  runs strat-creator's unit tests at `pr-100` and epic-creator's at
  `pr-40`.

**Breakpoint B:** the repos with their branches and SHAs, and the clone and
unit-test run.

## Phase 2: deterministic harness, no model

Location: `var/demos/rhaistrat-initiative-tests/`.

**Code under test:** the pristine lane only, `pr-100` and `pr-100-base`
unmodified. No Claude runs in this phase, so the version check never
applies.

**What the phase delivers:**
- the descriptor-aware seeder, fixtures and checks;
- `run-strat.sh` with its runner contract;
- the scenario workflows.

The harness helpers also get a development unit suite. It is not a test run.

**How each scenario runs:**
1. The coordinator resets Jira and seeds it.
2. strat-creator's own scripts run as they would in a real run, through
   `prepare_run.py`, import, push and release. Fixture files stand in for
   the strategy text a model would write.
3. `jira_api` steps and gate rules check the result. Expected failures
   report `expected-fail` under their own name, and flip when a fix lands.

**Initiative batches** use type-default discovery. The benchmark's RFE-only
`CONFIG_FILE` is never passed to them.

**Batch model.** Production runs one batch job per type, each with its own
discovery query: the RFE job reads RHAIRFE (`config/pipeline-settings.yaml`),
and the Initiative job reads RHAISTRAT Initiatives
(`config/initiative-settings.yaml`). The jobs share only the RHAISTRAT
project their writes land in. epic-creator works the same way, one run per
workload with a caller-supplied query. So no scenario puts both types in one
run, except D7, which checks that such input is refused.
- **Provisional config:** `initiative-settings.yaml` says no Initiative
  pipeline runs yet and its values are authored. Its Initiative statuses are
  still to be agreed with the Initiative owners (AISDLC-301). Results are
  against the values at the pinned SHA.
- **Open question upstream:** both type files ask whether batch discovery
  stays beside event-driven dispatch. If it is dropped, D2, D5's batch
  cells, D6 and M3 become single-run scenarios.

| # | Scenario | Asserts |
| --- | --- | --- |
| R1 | Runner contract, success | `run-strat.sh` with a stub `claude` (no model). The stub runs a deterministic fixture producer, which uses strat-creator's own trusted helpers (`scripts/strat_pipeline_state.py` and the import, push and review-publication scripts) to create everything the production validator checks: the trusted run record, freshness baseline, progress, artifact coverage, the business-completion receipt, and the review published in Jira. The production `validate-output.sh` and `validate_result.py` stay unchanged and must pass. It also feeds synthetic `PostToolUse` events through `review_composition.py hook`, so a review is composed without a model (`phase0/runner-contract.md`). Preparation, validation, post-processing and lock release run in the harness order, with the contract's paths and variables. R1 runs for both types. The RFE case must pass. The Initiative case is pinned expected-fail if validation reports "missing Jira label(s) strat-creator-auto-created" (P-15) |
| R2 | Runner contract, failure paths | Wrapper mechanics only, not the prompt's behaviour. The cases: exit 78 from preparation; missing `agent-result.json`; a schema-invalid result; a nonzero stub `claude` exit; a failing post-script. In each, post-processing runs only after validation passes, the exit code is the documented one, and lock release always runs and leaves no lock label. Whether the real prompt calls `fullsend-check-output` correctly is a Phase 3 check, not an R2 one |
| D1 | Default-off | No `STRAT_TYPE`: no Initiative selected, nothing under initiative paths, RFE intake identical to `pr-100-base` |
| D2 | Intake gate | `STRAT_TYPE=initiative-strategy`: discovery returns exactly the Initiatives with `initiative-autofix-rubric-pass` and without `strat-creator-processing`, using the intake JQL from `phase0/inventory-strat-creator.md`. Unlabelled Initiatives are excluded, and so are RHAISTRAT Features carrying the same labels (the query's issue-type clause is the only thing keeping them out). Pinned as a finding (P-14): an Initiative with both `initiative-autofix-rubric-pass` and rfe-creator's `initiative-needs-attention` *is* selected, as is one without `initiative-autofix-opt-in` |
| D3 | Single Initiative, create and push | The newest attachment is `{key}-strategy.md` with the Strategy and SME sections; no `[DRAFT]`; labels per the descriptor; description and summary byte-identical, and no description or summary PUT in the audit. Includes an idempotence repeat |
| D4 | Single RFE, create and push | At `pr-100` and `pr-100-base`, on the same seed: the same Jira effects, labels and clone links |
| D5 | Skip semantics | A matrix of each label (`rubric-pass`, `needs-attention`, `processing`, `human-sign-off`) × `auto-refined` present or absent × batch discovery or single run. Each cell has its own expected resume point, acquisition, exit code and Jira writes. Batch discovery excludes the three `skip_labels`. In single runs, the blocking labels are not acquired and nothing is written, whatever the resume point. The one pinned cell (expected-fail, P-11): `rubric-pass` without `auto-refined` in a single run is acquired and re-created. An attachment alone never skips |
| D5s | SME input preserved | Two separate checks. (a) Direct import and refine of an Initiative with non-empty SME input in its attachment: the input survives. (b) The same through managed preparation and freshness: pinned expected-fail if the freshness check compares the description rather than the attachment (review F2; `scripts/strat_freshness.py`). The exact failure is recorded |
| D6 | Initiative batch | Initiatives in different states (new, has an attachment, labelled, locked by another owner): each gets its correct effect, and one ticket's failure doesn't change another's result. Records what the derived-lock guard (`derived_required_label`) does on a shared ticket. Includes an idempotence repeat |
| D7-reg | Mixed ids at the registry | `python3 scripts/type_registry.py resolve --headless --json …`. An Initiative key with an RFE key resolves to `rfe-strategy` with no error: pinned as the latent P-9 defect. A raw `RHAISTRAT-*` alone: exit 3. Conflicting local ids: exit 1. `--type initiative-strategy` with an RFE id: refused as a conflict |
| D7-run | Mixed input to a real run | `prepare_run.py single` and `batch` with these inputs: an Initiative key with `STRAT_TYPE` empty; an RFE key with `STRAT_TYPE=initiative-strategy`; `STRAT_TYPE=initiative-strategy` with `CONFIG_FILE` set, or in `resume` mode; an unknown `STRAT_TYPE`. Each exits 1 with its documented message, and the request audit shows zero Jira writes. One more case: a RHAISTRAT *Feature* key with `STRAT_TYPE=initiative-strategy`. It matches the input pattern, and the inventory suggests it is locked (a Jira write) before it is skipped. The test records exactly what happens, and pins any write as a finding |
| D8 | Shared project, sequential | One reset, then an RFE batch, an Initiative batch and a second RFE batch: each run's writes are only on its own tickets, and Features and Initiatives keep their labels, links and attachments |
| D9 | M1 pin (expected-fail) | An RHAIRFE with a Cloners link to an Initiative: the RFE clone lookup takes the Initiative as its STRAT |
| D10 | F2/M2 pin (expected-fail) | Prepare and import first. Then upload a newer same-name attachment with changed SME text and verify its content. Then push the unchanged local artifact: `verify_staff` raises `ValueError`, not `StaleTicket` |
| D10b | Description edit, #93 recovery | The same sequence, but the SME edit goes to the description: only that ticket is deferred (`StaleTicket`), and the rest of the batch completes |
| D11 | Recorded handoff pin | The PR's `tests/test_epic_handoff.py`: the pinned gap set is exactly `{issue_type, target_version}`. This is the recorded contract only; Phase 3 tests the real consumer |

**Breakpoint C:**
- R1–R2, D1–D4, D6, D7-run, D8, D10b, D11, D5s(a), and every D5 cell
  not pinned, pass twice, each pass from its own scenario reset. Their
  idempotence repeats pass.
- The expected failures show their recorded failure, with the exception type
  or exit code and the ticket state: D5's P-11 cell, D5s(b), D7-reg's
  silent case, D9 and D10.
- The whole phase takes minutes.

## Phase 3: model-backed runs

**How strat-creator and Claude are started.**
- `scripts/run-strat.sh`, qualified by R1 and R2, runs PR #100's harness
  steps in order:
  1. `shared/pre-strategy.sh`;
  2. `claude -p` with the harness's `prompt.md` and the
     `plugins/strat-pipeline` plugin;
  3. `shared/validate-output.sh`;
  4. `shared/post-strategy.sh`, run only after validation passes;
  5. `release-locks.sh`, always.
- It runs as a dashboard script job, launched from a Breadboard clone with
  `repo` and `ref`. The job API runs image scripts only under
  `var/benchmarks/`.
- It reproduces the Fullsend `v0.47.1` contract in `phase0/runner-contract.md`:
  - **Trees:** the trusted clone, the agent copy and the downloaded copy.
  - **Agent environment:** a clean one, with the agent definition, plugin
    and settings outside the repo.
  - **Claude command line:** `--print --output-format stream-json`,
    `--agent strat-single` with `prompt.md` installed as an agent
    definition, the prompt "Run the agent task", and
    `--dangerously-skip-permissions`, as Fullsend does. Without OpenShell,
    the job pod is the only boundary.
  - **`fullsend-check-output`:** a verbatim copy from `v0.47.1`.
  - **Exit semantics:** Fullsend's (P-16). Skips and agent exits are
    reported as facts of their own.
- **Environment:** the harness's own values, with these changes:
  - `STRAT_DRY_RUN=0`, emulator only;
  - github.local repo and ref;
  - relay project `rhaistrat-initiative-tests`;
  - no results push, or a push to a scratch github.local repo.
- **Not tested here:** the sandbox and network policy, the mint-issued role,
  the plugin upload and scan, and `host_files`.

**Lanes:**
- **Pristine (qualifying):** unmodified `pr-100` and `pr-100-base` on the
  Claude Code 2.1.296 image. Every strat-creator run in this phase runs
  here: M1–M5 and M8. Only pristine results qualify PR #100.
- **Compatibility:** the `no-claude-version-pin` branches on the
  latest-Claude image.
  - M1, M2 and M4 also run here, to show behaviour on the latest Claude.
  - A difference between the lanes is a finding about Claude versions, not
    about Initiative support.
- **Labels:** every run names its lane.

**Each run has:**
- `selfcheck.sh` before any model call;
- the check that runs before any model call;
- spend approval;
- `archive_run.py` evidence after the run.

**rfe-creator and epic-creator** run in their own pinned workflows:
- the skill and `submit.py` come from the same pinned ref;
- each run uses fresh clones and its own artifact directory;
- a run uses no synthetic review or component bypass unless the run's name
  says so.

| # | Run | Checks |
| --- | --- | --- |
| M1 | One Initiative, end to end | Real strategy content in the attachment, with the SME section; labels; no description or summary change (bytes and audit) |
| M2 | One RFE, end to end | The RFE path at `pr-100` behaves as at `pr-100-base`, each in its own lane branch |
| M3a | Initiative batch, description edit | 3–5 Initiatives in mixed states, from their own seed. At the rendezvous, one ticket's description is edited: only that ticket is deferred (`StaleTicket`, #93), and every unaffected ticket completes |
| M3b | Initiative batch, attachment edit | The same batch, from its own seed. At the rendezvous, one ticket's attachment gets a newer SME version: fails as D10 pins (expected-fail). The partial state of each ticket is recorded |
| M4 | Shared project, overlapping | One reset, then an RFE batch and an Initiative batch started together: checked as in D8, plus lock and processing-label behaviour under overlap (Codex F4). Its end state becomes the producer fixture for M6–M7 only if it passes the fixture gate below |
| M5 | rfe-creator upstream | From its own reset, with opted-in Initiatives and an Outcome parent seeded. rfe-creator runs `/rfe-auto-fix --type initiative --headless --jql …`, then `scripts/submit.py --type initiative`. Its harness is read-only, and the end-to-end `run-rfe.yaml` gates on the RFE label (`phase0/inventory-rfe-creator.md`). Then strat-creator's intake runs. The checks: rfe-creator writes only the summary, description, labels and `[Initiative Creator]` comments. strat-creator picks up exactly the rubric-passed Initiatives, including any also flagged `initiative-needs-attention` (P-14, recorded) |
| M6a | epic-creator main, intake | On the M4 checkpoint. epic-creator has no JQL of its own, so intake is `fetch_strategy.py fetch "<production Feature JQL>"`, using the query documented in its `docs/human-review-guide.md`. It selects the approved Feature STRATs and no Initiative. Also recorded: what the untyped path does if the JQL includes an Initiative (its attachment regex also matches `RHAISTRAT-*-strategy.md`) |
| M6b | epic-creator main, decompose | On the same checkpoint, restored: Features decompose, with real review and component validation, and no Initiative is written to |
| M7a | epic-creator `pr-40`, intake | On the same checkpoint, restored. Two intake runs, one per workload, as two production jobs would be. Each has its own JQL and a fresh working directory (P-21). The Feature run is `fetch_strategy.py fetch "<production Feature JQL>" --workload rhaistrat-strategy`, and selects the Features as main does. The Initiative run, from `test/initiative/pr-40/initiatives-in-rhaistrat`, is `fetch_strategy.py fetch "<Initiative JQL from docs/workload-intake.md>" --workload rhai-initiative`, and selects the approved Initiatives and no Feature. The same Initiative run on unpatched `pr-40` refuses them; that is recorded as P-12, not as a pass |
| M7b | epic-creator `pr-40`, decompose | On the same checkpoint, restored, with each workload in its own working directory from M7a. Features decompose as on main: `/epic-decompose … --workload rhaistrat-strategy --headless`, then `submit.py --workload …`. Initiatives decompose the same way with `--workload rhai-initiative` on the patched branch. In both cases Epics land in RHAI with `parent` set to the strategy ticket (the Feature, or the Initiative itself) and `Blocks` links between them, and neither run writes to the other workload's tickets. The untyped path's behaviour on an Initiative is noted |
| M8 | Full chain from a fresh seed | One Initiative and one RFE: rfe-creator, then strat-creator, then the named human sign-off, then epic-creator `pr-40`, all with real review and validation. The RFE chain ends in Epics parented on its Feature. The Initiative chain runs epic-creator from the patched branch (P-12), so it is expected to stop only at P-15 (strat-creator validation). The blocking finding is recorded where it stops, and the row passes in full only once P-15 is fixed and P-12 is fixed upstream |

**M4 fixture gate.** Before M4's end state is checkpointed for M6–M7, a
workflow step checks the following:
- a non-empty cohort of approved Feature STRATs and a non-empty cohort of
  approved Initiative strategies. epic-creator treats "approved" as both
  `strat-creator-rubric-pass` and `strat-creator-human-sign-off` (P-13).
  `human-sign-off` is a person's step, so the gate is preceded by a named
  "human sign-off" step. It is done as a seeded human account, and recorded
  as a stand-in for a person;
- the fields the consumers need, per the Phase 0 epic-creator inventory
  (for example release, Target Version and components);
- the strategy attachment hashes.

If a cohort is empty, because review returned `revise` or `reject`, that is
an M4 result, and the checkpoint is not made. Getting an approved cohort
another way is a separate, named operation:
- another real review;
- or an explicitly synthetic approval, recorded as synthetic.

**Breakpoints D:**
- after M1–M2, both lanes;
- after M3a, M3b and M4;
- after M5–M7;
- after M8.

## Phase 4: wrap-up

- **Findings log:** complete, including every patch branch, its lane and
  its reason.
- **Bug files:** opened and closed with evidence.
- **Upstream drafts:** problem-only, in
  `.ledger/notes/initiative-upstream-drafts/`, for the user to review and
  order. Candidates so far:
  - the review's M1 and F2/M2;
  - P-9, the latent silent resolution of mixed keys in the registry;
  - P-11, a rubric-passed Initiative re-created on a single run;
  - the shared-ticket lock guard;
  - P-12, epic-creator #40 binding Initiatives to RHOAIENG while
    strat-creator #100 uses RHAISTRAT;
  - P-14, strat-creator's intake taking in Initiatives that rfe-creator
    flagged needs-attention, or that aren't opted in;
  - P-15, live Initiative validation requiring `strat-creator-auto-created`,
    which the same-ticket path never writes.
- **Task:** move it to `done/`, or back to `pending/` with what remains: the
  eval dataset, the scheduled Initiative job, and the Fullsend and OpenShell
  integration.

## Decisions (2026-11-04)

- **Resets:** Jira is reset once per scenario, by its coordinating workflow,
  and never by child operations. The relay project is set up once and
  reused.
- **Relay project:** `rhaistrat-initiative-tests`, on `vertex-strat-evals`.
  The test directory has the same name.
- **Client key:** stored in `vars.yaml`, approved by the user.
- **github.local names:** `fullsend-ai/*`. The old
  `opendatahub-io/strat-creator` copy is left for the benchmark.
- **rfe-creator** runs for real in M5 and M8. Phase 2 seeds the
  `initiative-autofix-*` labels directly.
- **epic-creator:** main is the control and PR #40 the Initiative consumer.
  Intake and decomposition are tested separately (M6–M7).
- **Claude version:**
  - The pristine lane keeps the check and runs on Claude Code 2.1.296. It is
    the qualifying lane for every strat-creator run (round 2 review, N6).
  - The compatibility lane removes the check with per-ref github.local
    patches, and runs M1, M2 and M4 on the latest Claude.
  - The user will have the pin undone upstream.
- **Claude permissions:** `run-strat.sh` runs Claude with
  `--dangerously-skip-permissions`, as Fullsend `v0.47.1` and the strat
  benchmark do. The user approved this for the test environment on
  2026-11-05. Without OpenShell, the job pod is the only boundary.
- **Workflow source:** markovd project `rhaistrat-initiative-tests` syncs
  from the github.local mirror `admin/breadboard`, branch
  `initiative-tests`, published by `scripts/publish-to-github-local.sh`.
  github.com pushes remain the user's call (2026-11-05).
- **Out of scope everywhere:** Fullsend, `fullsend run` and OpenShell.
- **Upstream defects (2026-11-05):** don't file upstream for now. Defects
  in rfe-creator, strat-creator and epic-creator are patched in the
  github.local copies as the tests need them, one topic per test branch,
  and recorded in `findings.md`. Drafts already written stay in
  `.ledger/notes/initiative-upstream-drafts/` for reference.
- **Breadboard commits (2026-11-05):** held until later. markovd reads this
  directory from the github.local mirror, so nothing needs a Breadboard
  commit to run.
