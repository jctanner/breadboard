# Initiative-strategy testing: findings log

Running record for [the test plan](../../../.ledger/plans/initiative-strategy-test-plan.md).
Append findings when they are found, newest last. Each entry gives the date,
phase and step, the code under test (repo and commit), the evidence (command,
run id, request, observed result) and what follows from it (bug file, patch
branch, upstream draft or nothing).

## 2026-11-04: planning facts

- **P-1 Repositories moved.** strat-creator and rfe-creator are now under
  `fullsend-ai` on github.com, and `opendatahub-io/*` redirects there.
  - PR #100: `fullsend-ai/strat-creator#100`, open, head `e4fca89`, 37
    commits, 86 files.
  - rfe-creator main: `a1b246e`.
- **P-2 Mixed runs are rejected by design.** In PR #100,
  `type_registry.resolve()` makes every run single-typed. Mixed ids raise
  `ResolveError` (exit 3 headless). The mixed testing is therefore a rejected
  mixed run, plus both types working on the same RHAISTRAT project.
- **P-3 The relay project is Deployment-wide.** Dashboard jobs take it from
  the Deployment (`PIPELINE_MODEL_RELAY_PROJECT`, Secret
  `gcp-credentials-relay`, workload key in `vertex-shim-local`). Per-job
  selection for the new project is unverified (plan step 0.5).
- **P-4 Relay token expiry looks stale.** `vertex-strat-evals` reports
  state `ready`, but its token `expires_at` is 2026-10-27. A live call is
  needed (plan step 0.4).
- **P-5 Local rfe-creator checkout is stale.**
  `checkouts.tmp/opendatahub-io/rfe-creator` is at `15b924c` (2026-10-06),
  older than rfe-creator's Initiative type.
- **P-6 epic-creator PR #40 is the Initiative consumer.**
  `fullsend-ai/epic-creator#40` (AISDLC-61, open, head `424bffd`) reads an
  Initiative's `{key}-strategy.md` attachment and plans Epics parented on
  the Initiative. epic-creator main (`79b711d`) is the control, where
  Initiatives are expected never to be selected. PR #100's handoff test pins
  the gap against a *recorded* contract; Phase 3 tests the real consumer.
- **P-7 Existing harnesses.** The first draft of the plan used only the
  strat-workflow benchmark's job wiring. Its scenario, seeding and checking
  harness was missed, and so were the end-to-end demo's repo import and
  epic-decompose workflows and the SME-loop demo. The revised plan
  reuses them; see the plan's "Existing harnesses" section.
- **P-8 Claude Code version.** strat-creator's plugin accepts only Claude
  Code 2.1.296 (`check_claude_runtime.py`, an exact match, called from a hook
  and from the freshness guard). The latest is 2.1.318.
  - The check is not from PR #100. It came from PR #85's S1 hardening
    (`b295fe9`, on main since 2026-10-27), which qualified its review-scope
    and delivery hooks on 2.1.296's transcript layout and hook payloads.
  - The pipeline-agent Dockerfile installs Claude Code unpinned, and the
    dashboard hard-codes `pipeline-agent:latest` for every job.
  - **Decision:**
    - a separate image tag with the latest Claude, and a per-job image
      argument in the dashboard;
    - in the github.local copy only, remove the check on
      `test/initiative/no-claude-version-pin`;
    - the user will get the pin undone upstream separately.
  - **Caveat:** hook failures may be version-related; confirm on a 2.1.296
    image.

## 2026-11-04: Codex plan review

The review is at `reviews/codex-plan-review-2026-11-04.md`, from the brief
`reviews/plan-review-brief-2026-11-04.md`. It ran `codex exec -s read-only`,
model `gpt-6.1-sol` at low reasoning effort. It found 8 major and 5 minor
issues, and no blockers. The two most surprising claims were checked against
the code:

- **P-9 Raw Jira keys don't make a mixed run fail.** Both descriptors use
  the key prefix `RHAISTRAT-`. With PR #100's registry (`/tmp/pr100-review`,
  `e4fca89`), headless:
  - `resolve(ids=["RHAISTRAT-5", "RHAIRFE-7"])` returns `rfe-strategy`
    (rung "id grammar"), with no error. An Initiative key next to an RFE key
    is quietly taken as an RFE STRAT. The registry never looks up the
    issue's actual Jira type.
  - `["RHAISTRAT-5"]` alone raises `ResolveError`, exit 3 ("ambiguous type").
  - The local ids `["ISTRAT-1", "RHAIRFE-7"]` raise `ResolveError`, exit 1
    ("conflicting type signals"), not exit 3.

  D7 has to be split into these cases. The first may be a defect in its own
  right: it is close to M1, where an Initiative is read as an RFE's STRAT.
- **P-10 Emulator snapshots leave out attachments.**
  `snapshot_service.py` copies only the SQLite database (backup API on
  create, `shutil.copy2` on restore), then restarts `jira-api`. Uploaded
  attachment files live in `settings.ATTACHMENT_DIR`, and the snapshot code
  never refers to them. A restore can therefore leave attachment metadata
  without the matching file content. The M6/M7 shared-input restore needs
  attachment-inclusive snapshots: an emulator change.
- **P-11 Same-ticket preparation ignores the gate labels when
  `auto-refined` is missing.** In `.fullsend/shared/prepare_run.py`
  `resume_point()` (PR #100, `e4fca89`), the same-ticket branch returns
  `create` whenever `strat-creator-auto-refined` is absent. That happens
  before the `GATE_LABELS` loop that would skip the ticket.
  - **Batch mode:** the intake JQL already leaves out the three
    `skip_labels` (`config/initiative-settings.yaml`), so batches avoid it.
  - **Single run:** an Initiative labelled `strat-creator-rubric-pass` or
    `-needs-attention` but not `auto-refined` is prepared for a fresh
    create.
  - Found by the Codex plan review, and confirmed by reading the code.
    Revised D5 tests it.

## 2026-11-04: Codex plan review, round 2

The review is at `reviews/codex-plan-review-2026-11-04-r2.md`. Of the round 1
findings, 7 are resolved and 6 partly resolved; it adds 8 new ones (N1–N8),
6 major and 2 minor. Its corrections to P-9 and P-11 were checked against
`pr-100` (`e4fca89`) in `checkouts.tmp/fullsend-ai/strat-creator`.

- **P-9, corrected: the silent mixed-key result is latent.** Managed
  preparation never calls `resolve()`.
  - `prepare_run.py` `main()` takes the type from `STRAT_TYPE` (empty means
    `rfe-strategy`). Single mode takes one `RFE_KEY` and checks it against
    that type's `input_key_re`; anything else exits 1 ("RFE_KEY must be a
    <type> input key").
  - Ids reach `resolve()` only through `scripts/type_registry.py resolve`.
    The strategy-signoff skill calls it with one artifact and one id.
  - `lock_issues.py`, `clone_issue.py`, `find_strat_for_rfe.py` and
    `pull_strategy.py` carry "for now: one type; resolve per call … once a
    type differs" comments, so they are not wired to `resolve()` either.
  - So no production path today hands a mixed id list to `resolve()`. The
    silent `rfe-strategy` result is a latent registry defect, worth an
    upstream note, but not a live mixed-run failure.
- **P-11, corrected: only `rubric-pass` is processed.** For a same-ticket
  type, `resume_point()` returns `create` when `auto-refined` is missing, for
  every label. Acquisition then decides what actually happens.
  - `lock_issues.py` uses the default type's lock labels; the Initiative
    descriptor has identical values. Its `BLOCKING_LABELS` are `processing`,
    `needs-attention` and `human-sign-off`, so those tickets are not acquired
    and nothing is written.
  - `strat-creator-rubric-pass` is a gate label but not a blocking one. A
    single run on a rubric-passed Initiative without `auto-refined` is
    acquired and re-created. That is the observable defect.
- **Side note: the lock guard on a shared ticket.** Both descriptors set
  `derived_required_label: strat-creator-auto-created`. The Initiative
  descriptor's own comment says this "assumes a clone we created; on a
  shared ticket the guard needs rethinking". D6 and D8 should check what the
  derived-lock guard does on an Initiative.

## 2026-11-04: Phase 0.1, pinned code

Read from the GitHub API, then cloned into the ignored
`checkouts.tmp/fullsend-ai/`. Each pinned ref is a detached worktree under
`checkouts.tmp/fullsend-ai/worktrees/`.

| Repo | Ref | SHA | Worktree |
| --- | --- | --- | --- |
| fullsend-ai/strat-creator | PR #100 head (open, updated 2026-11-04T08:57Z) | `e4fca89e9f0a6b8f92fea83319c52cd9a163b7c6` | `strat-creator-pr-100` |
| fullsend-ai/strat-creator | PR #100 base | `15b93ac0e5ddb842dbd5ab3bbb89d1b4229d1188` | `strat-creator-pr-100-base` |
| fullsend-ai/strat-creator | main (not under test) | `d55c6473ddec3426baeb6fa05bcb2ff565158c91` | — |
| fullsend-ai/rfe-creator | main | `a1b246e5bef9269efc31aa12081cd9669be31183` | `rfe-creator-main` |
| fullsend-ai/epic-creator | main | `79b711d99285c0a1825110b39f9f40c1a4f47e46` | `epic-creator-main` |
| fullsend-ai/epic-creator | PR #40 head (open, updated 2026-11-01T16:41Z) | `424bffd790afa96a91244654a59f4c3d11800307` | `epic-creator-pr-40` |
| fullsend-ai/epic-creator | PR #40 base | `965d368cfe20073ef82557e4c3c3697529619514` | — |

strat-creator main has moved past PR #100's base (`d55c647` against
`15b93ac`). The tests compare against the PR's own base, as planned.

The Phase 0.2 inventories are being written in `phase0/`:
- `inventory-strat-creator.md`
- `inventory-epic-creator.md`
- `inventory-rfe-creator.md`
- `runner-contract.md`

## 2026-11-04: Phase 0.2, epic-creator inventory

The inventory is in `phase0/inventory-epic-creator.md`, comparing main
(`79b711d`) with PR #40 (`424bffd`). The two most important claims were
checked against the code.

- **P-12 epic-creator PR #40 and strat-creator PR #100 disagree on where
  Initiatives live.**
  - In PR #40, `workloads/rhai-initiative.yaml:4-7` binds the Initiative
    workload to `project: RHOAIENG`, with
    `id_pattern: '^RHOAIENG-\d+$'`.
  - Its test `test_rejects_unknown_or_conflicting_tracker_identity`
    (`tests/test_workload_intake.py`) rejects `RHAISTRAT-9001` as an
    Initiative key, and its docs (`docs/workload-intake.md:25`,
    `docs/workload-pipeline.md:56`) use RHOAIENG.
  - strat-creator PR #100 writes Initiative strategies on RHAISTRAT
    Initiatives (`types/initiative-strategy/type.yaml`, citing AISDLC-461,
    2026-10-28).
  - So PR #40's typed path (`--workload rhai-initiative`) refuses every
    Initiative strategy PR #100 produces. Only epic-creator's legacy, untyped
    path would decompose one, and only if the caller's JQL or ids include it.
  - This is a cross-repository contract gap. It means M7 can't pass as
    planned; M7 records it instead.
- **P-13 "Approved" for epic-creator means two labels.**
  - Both `strat-creator-rubric-pass` and `strat-creator-human-sign-off` are
    required (`ready_labels` in PR #40's workloads). On main, only the
    caller's JQL enforces this.
  - strat-creator sets only `rubric-pass`; `human-sign-off` is a human's
    step. So the M4 fixture gate needs a named, recorded human-sign-off step
    before any consumer run.
- **Other inventory results that change the plan:**
  - Neither epic-creator version has its own discovery JQL. Both take the
    caller's `--jql`, through `GET /rest/api/3/search/jql`, and the
    production Feature query lives outside the repo
    (`docs/human-review-guide.md`). "Real intake" therefore means running
    `fetch_strategy.py fetch "<JQL>"` with the documented production JQL;
    PR #40 adds `--workload`.
  - epic-creator writes Epics in project RHAI (type Epic, `parent.key` set
    to the strategy ticket, `Blocks` links between them), and needs real
    RHAI components.
  - The emulator must return the Jira Cloud enhanced-search shapes
    (`isLast`, `nextPageToken`) for GET and POST `/search/jql`, and a
    `GET /myself` with an active `accountId`.
  - The end-to-end demo's synthetic review scores 100, above the real
    maximum of 14. Its empty components file gives every Epic
    `epic-creator-needs-component` instead of skipping validation. Neither
    would pass PR #40's typed submission.

## 2026-11-04: Phase 0.2, rfe-creator inventory

The inventory is in `phase0/inventory-rfe-creator.md` (rfe-creator main,
`a1b246e`). The label contract was checked on both sides.

- **P-14 strat-creator takes in Initiatives that rfe-creator flagged for
  attention.**
  - rfe-creator's labels (`types/initiative/type.yaml:64-71`):
    - `initiative-autofix-rubric-pass`, its published contract;
    - `initiative-needs-attention`;
    - `initiative-autofix-opt-in`, which no rfe-creator script reads or
      sets; the caller's JQL selects on it.
  - `submit.py` `_build_labels` (around line 1672) adds rubric-pass whenever
    the review recommends `submit`, independently of `needs_attention`. One
    Initiative can therefore carry both.
  - strat-creator PR #100's `config/initiative-settings.yaml` gates on
    `initiative-autofix-rubric-pass` and excludes only
    `strat-creator-processing`. It excludes neither needs-attention
    spelling, and doesn't check the opt-in label. Its comment says rubric-pass
    "already implies" opt-in.
  - So a rubric-passed Initiative flagged `initiative-needs-attention`
    enters strat-creator's intake.
  - The plan's D2 used `initiative-autofix-needs-attention`, a name taken
    from the task, which exists in neither repo. D2 is corrected to
    rfe-creator's real label, and pins this intake behaviour as a finding.
- **Other inventory results that change the plan:**
  - rfe-creator also leaves a stale rubric-pass on a later revise or split
    re-review, and split children get rubric-pass without the opt-in label.
    Both are further routes into strat-creator's intake.
  - Every rfe-creator Jira write is in `scripts/submit.py` (and
    `split_submit.py`). An auto-revise PUTs the summary and description,
    which are rfe-creator's to own. It writes `[Initiative Creator]`
    comments, and no attachments or custom fields.
  - M5 can't use rfe-creator's Fullsend harness, which is read-only and
    forbids a live submit. Breadboard's `run-rfe.yaml` gates on the RFE
    label. M5 needs its own step: `/rfe-auto-fix --type initiative
    --headless --jql …`, then `scripts/submit.py --type initiative`.
  - The seed needs an Outcome parent so alignment review runs, the
    `Work item split` link type, and an `Approved` transition; the inventory
    has the full list.
  - Still unverified: whether strat-creator's removed-context comment
    matcher copes with rfe-creator's italic `*[Initiative Creator]*`
    prefix.

## 2026-11-04: Phase 0.2, strat-creator inventory

The inventory is in `phase0/inventory-strat-creator.md` (PR #100, `e4fca89`,
compared with `15b93ac`). It lists 15 endpoint and method pairs. All are REST
v3 except `GET /rest/api/2/myself`, which only Initiative runs call. It also
gives the rendered intake JQL and the emulator requirements.

- **P-15 Live Initiative runs would fail validation on a label nothing
  writes.** Confirmed by reading the code; it has not been run.
  - `.fullsend/shared/validate_result.py:275-277` requires
    `compute_strat_labels("Reviewed", recommendation)` on every reviewed
    strategy, whatever its type.
  - `scripts/artifact_utils.py` `compute_strat_labels` always starts with
    `strat-creator-auto-created`.
  - The strategy-create skill's "Same-Ticket Types" section ends: "There is
    no clone (Step 3), … no provenance label (Step 6)". Step 6 is the only
    writer of `auto-created` (`SKILL.md:374`).
  - A search of `scripts/`, `.fullsend/shared/`, `workflows/` and the
    skills finds no other writer.
  - So a live `STRAT_TYPE=initiative-strategy` run should end with
    "missing Jira label(s) strat-creator-auto-created" at validation. The
    unit tests wouldn't catch it, because they don't run the live validator
    on an Initiative. R1 for an Initiative tests it in Phase 2, through the
    production validator.
  - Related: `lock_issues.py` and `strat_reprocess.py` also expect
    `auto-created`, through the derived-lock guard (see the side note under
    round 2).
- **Not yet confirmed; Phase 2 will test them:**
  - **D7-run writes before it refuses.** A RHAISTRAT *Feature* key with
    `STRAT_TYPE=initiative-strategy` matches the Initiative input pattern,
    and may be locked (a Jira write) before it's recorded as a skip
    ("issue type: Feature, not Initiative"). If so, it breaks D7-run's
    zero-writes expectation. D7-run gains this case.
  - **P-11 may surface as a rejected skip.** The skill's same-ticket gate
    skips an Initiative that already has `rubric-pass`, while host
    preparation predicted `create`. The validator may then reject the
    unpredicted skip, so D5's P-11 cell should record which happens.
- **Emulator requirements from the inventory** (the full list is in the
  file):
  - ADF descriptions and comments must round-trip exactly, apart from
    `localId` and defaults; otherwise writes raise `UncertainWrite`.
  - `GET /rest/api/2/myself` must match the author of comments posted with
    the same credentials; otherwise there is a false `StaleTicket`.
  - Attachment `content` URLs must be absolute, on `JIRA_SERVER`'s origin,
    with no http redirects. "Newest" compares `created` as a raw string,
    then `id`.
  - Search uses `POST /rest/api/3/search/jql` with `nextPageToken`. The
    clauses needed: `labels NOT IN (…) OR labels IS EMPTY`, `cf[10855]`,
    numeric `ORDER BY key`.
  - Batch deferral needs `expand=changelog` (`histories`, `total`). No
    `/issue/{key}/changelog` route was found in the emulator at `621136d`.
  - A description over the size limit must get HTTP 400 with
    `CONTENT_LIMIT_EXCEEDED` (RFE path only).
  - strat-creator's own tests already run against jira-emulator `5d99b13`,
    an ancestor of the deployed `621136d`. Their fixture (`tests/conftest.py`)
    seeds `Cloners`, `Issue split` and `customfield_10855`, which is a
    starting point for our seed.

## 2026-11-04: Phase 0.2, runner contract

The contract is in `phase0/runner-contract.md`, read from Fullsend tag
`v0.47.1` (the version in `.fullsend/ci/fullsend-versions.env`) and PR #100
at `e4fca89`. Nothing was run. Points that change the wrapper design:

- **P-16 Fullsend's exit semantics differ from the benchmark's wrapper.**
  - A pre-script exit 78 ("nothing to do") makes `fullsend run` exit 0;
    `run-workflow.sh` passes 78 through.
  - With a validation loop, a nonzero agent exit does not fail the run: if
    validation passes, the post-script runs and the run exits 0.
    `run-workflow.sh` treats Claude's exit as decisive.
  - `run-strat.sh` follows Fullsend's semantics, and reports skips and
    agent exits as facts of their own, so that nothing is hidden.
- **How Fullsend starts Claude (v0.47.1):**

  ```
  claude --print --verbose --output-format stream-json \
    --settings hooks.json --debug-file … --debug api,hooks \
    --model claude-opus-4-6 --effort high \
    --plugin-dir <config>/plugins/strat-pipeline \
    --agent strat-single --dangerously-skip-permissions \
    'Run the agent task'
  ```

  - `prompt.md` is installed as an agent definition, not passed as the
    prompt.
  - Permission checks are skipped inside Fullsend's sandbox, and the
    benchmark's `run-workflow.sh` also uses `--dangerously-skip-permissions`.
    Without OpenShell, the job pod is the only boundary.
- **Isolation the wrapper must reproduce:**
  - There are three trees: the trusted clone, the agent's working copy, and
    the downloaded copy that validation reads.
  - The agent gets a clean environment, with no `STRAT_STATE_DIR` or
    `TARGET_REPO_DIR`.
  - The agent definition, plugin and settings live outside the repo. The
    freshness check hashes `.claude/agents`, `.claude/skills`, `CLAUDE.md`
    and `AGENTS.md`, so anything placed there fails validation.
- **`fullsend-check-output`** is a bash schema check built into the
  Fullsend binary. The wrapper ships a verbatim copy of it from `v0.47.1`.
- **R1 needs more than artifacts.** To reach a composed review without a
  model, the fixture producer must feed synthetic `PostToolUse` events
  through `review_composition.py hook`. The validator also re-reads Jira
  live, so the ticket must stay unchanged from preparation to validation.
- **Independent confirmation of P-15:** the contract's author also
  concluded, separately, that a live Initiative run should fail validation
  on `strat-creator-auto-created`.
- **Launching:** dashboard script jobs run a path from the image only under
  `var/benchmarks/`. With `repo` and `ref`, they clone and run any path, so
  `run-strat.sh` is launched from a Breadboard clone at a pushed commit.
- **Out of scope, noted:**
  - Under real Fullsend, the sandbox network policy allows only
    `redhat.atlassian.net`, so it would also block the jira.local emulator.
    This matters for the later Fullsend integration work.
  - `run-fullsend.sh` passes `release-locks.sh` a second argument, which it
    ignores.

## 2026-11-05: github.local mirror for markovd (setup in progress)

The user chose a github.local Breadboard mirror, so iteration needs no push
to github.com.

- **Done:**
  - Created the public github.local repository `admin/breadboard`.
  - `scripts/publish-to-github-local.sh` commits Breadboard's `HEAD` plus
    the working copy of this directory on the local branch
    `initiative-tests`. It uses a temporary index, so neither the real index
    nor other sessions' uncommitted work is touched. It then pushes the
    branch. The first publish was `757cb35f7`, in about 3 s.
  - Created the markovd project `rhaistrat-initiative-tests` (project 4)
    on branch `initiative-tests`.
- **Blocked:** markovd's pod doesn't trust the internal CA.
  - Syncing from `https://github.local/admin/breadboard.git` fails with
    "x509: certificate signed by unknown authority".
  - The in-cluster `http://github-emulator…` address on port 80 redirects
    to HTTPS and fails the same way.
  - The proposed fix: mount the `internal-ca-cert` ConfigMap at
    `/etc/breadboard-ca` in `deploy/k8s/15-markovd.yaml`, and set
    `SSL_CERT_DIR=/etc/ssl/certs:/etc/breadboard-ca`, which keeps Go's public
    roots. That is the same CA mount the GitHub emulator, the runners and the
    mint already use. Applying it was held for the user's approval (it
    changes the cluster and restarts markovd); no runs were active.
- **CLI gaps** (`markovd-cli`, `8857283`):
  - `projects --help` is "unknown projects command"; only `runs` has local
    help.
  - There is no `projects update`, so changing a project's URL means delete
    and recreate (project 3 was deleted, and project 4 replaces it).
- **Side note:** the ignored file `deploy/pipeline-agent/internal-ca.crt` is
  stale. It is a different certificate with the same CN, which doesn't verify
  github.local. The build script rewrites it from the ConfigMap, so builds
  aren't affected; anything that reads it directly would be.
- **Resolved 2026-11-05: markovd now trusts the internal CA.**
  - The user approved the fix. `deploy/k8s/15-markovd.yaml` mounts the
    `internal-ca-cert` ConfigMap at `/etc/breadboard-ca`, and sets
    `SSL_CERT_DIR=/etc/ssl/certs:/etc/breadboard-ca`. It was checked with a
    server-side dry run, applied, and rolled out.
  - The project was recreated as project 5, from
    `https://github.local/admin/breadboard.git`, branch `initiative-tests`.
    It syncs.
  - The github.com project `markov-examples` still syncs, so the public
    roots are intact.
  - This manifest change is uncommitted in Breadboard, and goes in with the
    next Breadboard commit the user asks for.
  - `projects files` lists only workflow files and directories with a
    `meta.yaml`, so this directory appears once it has one.

## 2026-11-05: Phase 0.3, first emulator preflight

- **Run:** markovd run `markov-run-eb923d73`, workflow `preflight-emulator`,
  from mirror commit `46e3aafa0`. It took 10 s.
- **Emulator:** jira-emulator `621136d`, deployed with
  `BASE_URL=https://jira.local`.
- **Backup:** the run's first step saved the earlier Jira contents (19
  RHAIRFE and 16 RHAISTRAT issues) as snapshot
  `snapshot_before-preflight-markov-run-eb923d73_20261105_044154.db`. The
  snapshot holds the database only (P-10).
- **Result:** 10 of 19 probes passed. The full report is the run's
  `preflight` fact, and is saved at
  `/app/artifacts/rhaistrat-initiative-tests/preflight/markov-run-eb923d73.json`.

**Passed:**
- Reset takes 0.67 s.
- Ticket creation works, including `Feature Request` in RHAIRFE.
- ADF descriptions round-trip, including a table.
- `CONTENT_LIMIT_EXCEEDED` comes back as 400.
- Label `update` verbs keep the other labels.
- The rendered Initiative intake JQL selects exactly the Initiative.
- Every JQL clause tried parses, including `cf[10855]` and unknown statuses.
- The Cloners direction reads back correctly.
- Epics in RHAI take a cross-project `parent` of a Feature or an Initiative,
  and `Blocks` links work.
- Comment authors share `emailAddress` and `name` with `/myself`. Both v2
  and v3 `/myself` return `accountId: "1"`.
- The priorities are all present.

**Gaps, classified:**

| Probe | What was seen | Kind | Next step |
| --- | --- | --- | --- |
| `search_paging_and_order` | Paging is right: GET and POST, `nextPageToken`, `isLast` [false, false, true], all 11 issues. But `ORDER BY key` is lexical: `RHAISTRAT-10` sorts before `RHAISTRAT-2`, because `jql/transformer.py:1048` orders on `Issue.key` as a string | **Emulator bug**: real Jira orders keys numerically, and strat-creator batch slicing and `BATCH_EXPECTED_KEYS` rely on it | Fix in the emulator |
| `attachments_same_name` | Uploads, download and newest-wins all work, and the `created` values are distinct. Only `same_origin` failed: content URLs use `BASE_URL=https://jira.local`, while the probe used the in-cluster service name | **Our configuration.** strat-creator sends credentials only to `JIRA_SERVER`'s origin, so `JIRA_SERVER` must equal the emulator's `BASE_URL`. `jira.local` resolves from the runner (the downloads returned 200) | Set `jira_base` to `https://jira.local`; re-probe |
| `link_types` | `Work item split` is missing; `Blocks`, `Cloners`, `Duplicate`, `Issue split` and `Relates` are present | **Emulator seed gap** (rfe-creator splits) | Add it to the emulator's seed |
| `changelog` | `expand=changelog` works (`histories`, `total`). The `/issue/{key}/changelog` route returns 404 | **Emulator gap**: strat-creator pages it when the expanded changelog is truncated | Add the route |
| `statuses_and_transitions` | `Resolved`, `Draft` and `Release Pending` don't exist. The JQL still parses, so they only fail to match. An Initiative's transitions are only `Close` and `Start Refinement`; the `Approved` status exists, but not as a transition from an Initiative | **Emulator workflow gap** for rfe-creator `--auto-approve` (M5). The missing statuses are harmless for the JQL | Add an Initiative workflow with `Approved`, or have M5 run without auto-approve; decide in M5 |
| `custom_fields_and_reference` | There is no `customfield_10855` (Target Version), and RHAISTRAT has no versions | **Seed gap** for the RFE path (D4, M2): strat-creator copies Target Version to the clone. strat-creator's own tests create it as a multiselect field (`tests/conftest.py`) | Check how the strat benchmark seeds it; seed it the same way |
| `request_body_audit` | No admin route exposes request bodies; the app logs only method, path, status and timing | **Emulator gap**, already planned (D3, D7-run audit) | Add a request-body audit log |
| `snapshot_keeps_attachments` | After the restore, even the attachment *metadata* was missing, and the readiness wait returned at once (0.0 s) | **Inconclusive.** The restore restarts the API in the background, so the probe probably read the old process before the restart | Fix the probe: wait for the restart, then re-check |
| `projects` | The imported RHAI project lists no issue types, though Epic creation in RHAI works. RHOAIENG has no Initiative type | **Minor.** Nothing in the inventories reads a project's `issueTypes`. RHOAIENG Initiatives matter only for PR #40's own RHOAIENG design (P-12), which these tests don't exercise | Record; no fix unless a scenario needs it |

**Seeding note:** RHAI has no components (count 0). epic-creator needs real
ones; end-to-end's `seed-jira-components.yaml` provides them, so this is a
seeding step, not a gap.

## 2026-11-05: Phase 0.3, second emulator preflight

- **Run:** markovd run `markov-run-8fd6432f`, from mirror commit
  `c12333a3d`, with `jira_base: https://jira.local` and the snapshot probe
  waiting for the restart. It took 26 s.
- **Result:** 11 of 19 probes passed.
- **`attachments_same_name` now passes**, `same_origin` included. The
  earlier gap was our configuration: `jira_base` must equal the emulator's
  `BASE_URL`.
- **P-18 Snapshot restore never takes effect in the deployed emulator.**
  - `services/snapshot_service.py` `restore_snapshot` copies the snapshot
    over the live database (`shutil.copy2`), then runs
    `supervisorctl restart jira-api` in the background.
  - In the deployed `jira-emulator:k3s` pod, that fails with
    `unix:///var/run/supervisor.sock no such file`. The API is never
    restarted (no restart was seen within 20 s), and the running process
    keeps serving its pre-restore view: the deleted attachment's metadata
    stayed gone.
  - The restore endpoint still returned 200.
  - So M6 and M7's shared-input restore can't work at all yet. It needs
    this fixed as well as P-10 (attachment files left out of snapshots).
  - The same applies to the preflight's own `before-preflight-*` backups.
    To restore one today, call the restore endpoint (it does replace the
    file), then restart the pod with
    `kubectl rollout restart deployment/jira-emulator -n ai-pipeline`.
    That is untested.
- **The other gaps are unchanged**, as classified under the first
  preflight: lexical `ORDER BY key`, no `Work item split` link type, no
  `/changelog` route, no `Approved` transition for Initiatives, no
  `customfield_10855` or versions, no request-body audit, and the minor
  project issue-type listing.

## 2026-11-05: Phase 0.3, emulator fixes and third preflight

- **Base:** the jira-emulator checkout was fetched first. It was clean and
  level with `origin/main` at `621136d`, so nothing needed rebasing. The
  fixes are uncommitted in `checkouts/jira-emulator`; each has a bug record
  in its `docs/bugs/`. `make test` passes 298 tests (17 skipped), and
  `make lint` (ruff and mypy) passes. Deployed with
  `make host-rebuild-jira`.
- **Fixes:**
  - **P-18 and P-10:** restore now happens in-process and synchronously.
    The sqlite3 backup API writes into the live file under the existing
    database lock, with no `supervisorctl`. Snapshots carry
    `<name>.db.attachments/`, which restore puts back.
    (`snapshot-restore-never-applies-in-k3s.md`)
  - **Numeric `ORDER BY key`,** and the same default search order.
    (`order-by-key-sorts-lexically.md`)
  - **The `Work item split` link type** is seeded.
    (`missing-work-item-split-link-type.md`)
  - **`GET /issue/{key}/changelog`,** a PageBean with pages of up to 100.
    (`missing-issue-changelog-route.md`)
  - **Request audit:** `GET /api/admin/requests?since=` and `DELETE`. It
    records every non-GET `/rest/` request with the path as sent, the
    query, status, user and body (capped at 128 KiB), in a ring of 2000
    held in memory. (`missing-request-audit.md`)
- **Preflight:** the snapshot probe now checks that an issue created after
  the snapshot is gone, and that the deleted attachment is back with its
  content. The audit probe reads back a labelled PUT.
- **Run:** markovd run `markov-run-bd0d2c10`, from mirror commit
  `2ba73ff9c`. It took 8 s.
- **Result:** 16 of 19 probes passed. Restore took 0.64 s and returned 200.
  The issue created after the snapshot returned 404, and the attachment came
  back as `# version 1`. The audit recorded
  `PUT /rest/api/3/issue/RHAISTRAT-1` with status 204 and user admin.
- **Remaining gaps.** None needs emulator code before Phase 1:
  - **`projects`:**
    - RHOAIENG has no `Initiative` type. That is P-12, epic-creator PR #40
      binding RHOAIENG, and is a code finding.
    - RHAI lists no issue types, though creating an Epic in RHAI works
      (`epic_cross_project_parent` passes). That is a listing gap only.
  - **`statuses_and_transitions`:**
    - `Draft`, `Release Pending` and `Resolved` don't exist. strat-creator's
      JQL that names them still returns 200, and only negates them.
    - Initiatives have no `Approve` transition. rfe-creator's own test
      fixture patches the same thing: a global `Approve` on a RHAISTRAT
      workflow copied from the seed's Default Workflow. Plan: seed it as
      scenario config in M5 (through the admin project-config import), not
      as an emulator default.
  - **`custom_fields_and_reference`:** no `customfield_10855` (Target
    Version) and no RHAISTRAT versions. These are scenario seed data,
    needed by the Phase 2 RFE-path scenarios.
- **P-19:** reset doesn't clear `ATTACHMENT_DIR`. The restore copied 411
  leftover files back. They're harmless: rows reference files by
  `{id}_{filename}`, and an upload rewrites its file. But a scenario must not
  read attachment files by path, only through the API.
- **P-20:** the emulator groups history rows from one author within the
  same second into a single changelog history. Quick successive edits by
  one tool therefore show as one history, where Jira shows one per edit.
  That matters for D-scenarios that count label-change histories.

## 2026-11-05: P-12 resolved for the tests, epic-creator test patch

- **P-12 decision (user, 2026-11-05):** Initiatives belong in RHAISTRAT.
  The RHOAIENG binding in epic-creator PR #40 is stale: rfe-creator moved
  Initiatives on 2026-10-28 (AISDLC-461), and PR #40's last update, the Nov 1
  merge `424bffd`, didn't follow.
  - The preflight `projects` probe no longer asks for an Initiative type in
    RHOAIENG. That was never an emulator gap.
- **Test patch:** branch `test/initiative/pr-40/initiatives-in-rhaistrat`
  (`ab1e8b0`, on `424bffd`), in `checkouts.tmp/fullsend-ai/epic-creator`.
  Its worktree is `worktrees/epic-creator-pr-40-rhaistrat`. Phase 1 pushes
  it to github.local.
  - The descriptor binds `project: RHAISTRAT`, `id_pattern: '^RHAISTRAT-\d+$'`.
  - The workload tests' Initiative fixtures move to RHAISTRAT. The
    wrong-key cases keep an RHOAIENG key, which must now be rejected. The
    docs are updated.
  - Tests: 592 passed and 4 failed, the same as unpatched `424bffd`.
- **P-21:** with both workloads on `^RHAISTRAT-\d+$`,
  `workload_submit.py --all` selects decomposition files by key pattern
  only. A mix of Initiative and Feature decompositions makes the whole
  `--all` run fail in preflight, before any write.
  - Corrected the same day: none of the three repos runs two types in one
    batch. A strat-creator run's type is `STRAT_TYPE`, an epic-creator run
    has one `--workload`, and rfe-creator takes `--type` with per-type state
    prefixes. So this needs both workloads' decompositions in one artifacts
    directory: a reused working directory, or a local run of both. A
    production run doesn't hit it. Phase 3 "mixed" stays separate runs on
    the shared project (D8 and M4). Each scenario uses a fresh working
    directory per run, so P-21 doesn't block it.
- **P-22:** an untyped `RHAISTRAT-NNNN` Initiative strat-task validates as a
  legacy Feature strat-task. Only `source_project` and `source_issue_type`
  tell them apart.
  `test_initiative_without_workload_identity_remains_invalid` was
  rewritten to the case that still holds: a key from outside RHAISTRAT.
- **P-23:** at PR #40's head, `tests/test_fullsend_package.py` has 4
  failures. All 50 pass on `main` `79b711d`. The fixtures copy a fixed
  script list that lacks the new `workload.py` and `pipeline_workload.py`.
- **Upstream draft**, awaiting approval:
  `.ledger/notes/initiative-upstream-drafts/epic-creator-pr40-initiative-project.md`.

## 2026-11-05: emulator pushed; upstream filing held

- **Emulator:** the jira-emulator fixes were committed and pushed to
  `jctanner/jira-emulator` main as `d859011`, on `621136d`. The deployed
  image was built from the same tree.
- **Upstream (user decision):** nothing goes upstream for now. Defects are
  patched in the github.local copies as needed. The epic-creator PR #40
  draft is kept for reference only.
- **Breadboard:** commits are held. markovd sources the tests from the
  github.local mirror.

## 2026-11-05: Phase 0.4, relay project

- **Workflow:** `workflows/setup-relay.yaml` runs `scripts/setup_relay.py`,
  with the `model-relay-admin` Secret mounted through `--secret-volume`. The
  admin key is read from the mount and never passed as a value.
- **Runs:**
  - `markov-run-6e3454cc` created project `rhaistrat-initiative-tests` with
    default upstream `vertex-strat-evals` (Google service account, GCP
    project `central-sdlc-ai-eng`, region global). It issued a key and
    probed once.
  - **P-24:** that key was written mode 0600, but the runner writes as root
    with gid 1000, and no pod that mounts the artifacts volume runs as root.
    So nobody could read the key file. The script now writes 0640, and
    before issuing a key it revokes earlier test keys (same `client_id`)
    that aren't in `vars.yaml`.
  - `markov-run-f42e347e` revoked `key-d67d9d71…` and issued
    `key-d2895c13…`. That key is now in `vars.yaml`.
  - `markov-run-b0dd6f7d` (idempotence check): the project was unchanged,
    the key reused, nothing issued or revoked.
- **Probe:** each run sends one `claude-haiku-4-5-20251001` call with
  `max_tokens` 8. It replied "ok" in 0.7 s, using 11 input and 4 output
  tokens. That shows the service-account token refreshes; the account's
  stored token had expired on 2026-10-27. Project telemetry recorded each
  call under `rhaistrat-initiative-tests` (1, 2, then 3 rows).
- **Models the key lists:** `claude-haiku-4-5-20251001`, `claude-opus-4-6`,
  `claude-opus-5-5`, `claude-sonnet-4-6`.
- **Key handling:** the key is in `vars.yaml`, as the user approved. A copy
  also stays in `/app/artifacts/rhaistrat-initiative-tests/relay/client-key.json`
  (mode 0640). markovd logs facts and params, so the report never carries
  the key. The key reaches the github.local mirror with `vars.yaml`; hold
  that in mind before any github.com push of Breadboard.
- **markovd:** `shell_exec` fails its step on a nonzero exit
  (`pkg/executor/shell_exec.go:35`). markovd logs a JSON string argument as
  `map[...]`, but the command receives the JSON.

## 2026-11-05: Phase 0.5, dashboard per-job image and relay project

- **P-25 (key exposure, fixed):** markovd logs every templated step param,
  step `env` included. So once the client key was in `vars.yaml`, the
  `relay_script` env put it in the logs of `markov-run-b0dd6f7d` and
  `markov-run-dcb766d5`.
  - Fixed: `meta.yaml` now lists `relay_client_key`, `relay_workload_key`
    and `jira_token` under `secrets:`, and markov masks those values
    (`<secret:relay_client_key>`).
  - The exposed client key `key-d2895c13…` was revoked and replaced by
    `key-096007ee…` (`markov-run-4acd152e`).
  - In `markov-run-ac6f6402`, both keys show masked, neither value occurs
    anywhere in the log, and nothing was issued.
  - The workload key was never in vars during a logged run, so it was kept.
- **Workload key:** Vertex-mode jobs need an exchange-only key
  (`mock_adc`, `exchange_only`, `vertex_catalog_models`). The relay checks
  the credential's audience
  (`…/workloadIdentityPools/<project>/providers/vertex-shim`) against the
  key's project. `setup-relay` now keeps this second key:
  `key-71a589b2…`, issued in `markov-run-dcb766d5`. Its exchange returned a
  Bearer token valid for 600 s.
- **markov:** a step's own `params.env` replaces its step type's env rather
  than merging with it. Only `headers` are deep-merged
  (`pkg/parser/parser.go` `ResolveStepType`).
- **Dashboard change** (uncommitted, deployed with
  `make host-rebuild-dashboard`):
  - **Code:** `src/dashboard/job_overrides.py`, plus the job API and
    orchestrator wiring.
  - **`image`:** only local `pipeline-agent:<tag>`. Applied to phase and
    eval jobs, and recorded in an annotation.
  - **`relay_project` and `relay_workload_key`:** script jobs only, and only
    when the dashboard routes through the relay. The project goes in an
    annotation; the key goes only into the pod env.
  - **Pod setup:** `scripts/lib/job_setup.sh` `job_setup_relay_credentials`
    writes the key and an `external_account` credential (mode 0600) under
    `$HOME/.config/relay-adc`. It points `GOOGLE_APPLICATION_CREDENTIALS`
    there, sets the project vars, and unsets the key var.
  - **Jobs page:** shows the image and relay project. Re-run keeps the image
    and is disabled for relay jobs, since their key is not stored on the job.
  - **Tests:** `scripts/test_job_overrides.py`; 32 passed with the existing
    job-script tests. `tests/` gives 76 passed and 5 failed; the 5 are in
    `test_fullsend_onboarding_live.py`, unrelated
    (`unknown flag: --skip-app-setup` from the installed fullsend CLI).
- **P-26 (fixed):** `scripts/run_script.sh` printed `env | sort` into the
  job log, so every script job logged `JIRA_TOKEN` and any other secret
  variable. It now masks values of variables whose names contain KEY,
  TOKEN, SECRET, PASSWORD or CREDENTIAL. This takes effect in images built
  from this tree (the two test images); `pipeline-agent:latest` is
  unchanged until it is rebuilt.
- **In-pod check:** `workflows/check-dashboard-jobs.yaml`, markovd run
  `markov-run-217e7e36` (28 s), launched at the user's request. ok=true.
  - **Regression:** job `script-selfcheck-all-claude-haiku-4-5-1105-140450-965806`
    ran `selfcheck.sh` (dry run) on `pipeline-agent:latest` (Claude Code
    2.1.296) with no new arguments. All 13 checks passed, unchanged.
  - **Relay project:** job `script-relay-job-check-all-claude-haiku-4-5-1105-140450-8af143`
    ran on `pipeline-agent:rhaistrat-initiative-tests` (2.1.318) as a repo
    script from the github.local mirror. All checks passed:
    - `GOOGLE_APPLICATION_CREDENTIALS` is the job's own credential, with
      the project's audience, and its files are mode 0600. The Deployment's
      Secret is still mounted but unused.
    - The workload key is not in the environment.
    - Both project variables and the Claude settings name
      `rhaistrat-initiative-tests`.
  - **`extra_env` precedence:** `extra_env` wins over the dashboard's own
    value. `MLFLOW_EXPERIMENT_NAME` came out as the `extra_env` value, not
    the `mlflow_experiment` argument.
  - **Model call:** `claude -p` replied `relay-ok`. Relay telemetry has both
    of the job's calls under `rhaistrat-initiative-tests`, through
    `vertex-strat-evals`, on the workload key, `client_api: vertex`.
  - **Key in logs:** the workload key appears in neither job's log.
- **P-27:** a single `claude -p` on Claude Code 2.1.318 made two model
  calls: `claude-haiku-4-5@20251001` as pinned, and one to
  `claude-opus-5-5`. That happened although `ANTHROPIC_MODEL`,
  `CLAUDE_CODE_SUBAGENT_MODEL` and every `ANTHROPIC_DEFAULT_*_MODEL` were
  pinned to Haiku. The cause isn't established.
  - **Consequence:** the job wrappers' model pinning doesn't cover every
    call 2.1.318 makes. Relay cost and model accounting for the
    compatibility lane must count those calls.
  - **Open:** whether 2.1.296 does the same. The regression job made no
    model call, so it can't tell.

## 2026-11-05: Phase 0.6, agent images

- **Build:** `deploy/pipeline-agent/Dockerfile` has `ARG CLAUDE_CODE_VERSION`,
  where empty means the latest release. `deploy/scripts/05b-build-agent.sh`
  takes `AGENT_IMAGE_TAG`, defaulting to `latest`. `pipeline-agent:latest`
  was not rebuilt.
- **Images:**
  - `pipeline-agent:rhaistrat-initiative-tests-2.1.296` (pristine lane):
    built and imported. `claude --version` reports 2.1.296.
  - `pipeline-agent:rhaistrat-initiative-tests` (compatibility lane): pinned
    to 2.1.318, npm's latest on 2026-11-05. Built and imported, and
    `claude --version` reports 2.1.318.
  - `pipeline-agent:latest`, unchanged, is also on 2.1.296, from an earlier
    build.
  - Both test images contain this tree's `job_setup.sh` and
    `run_script.sh` changes (P-26).

## 2026-11-05: Phase 1.1 to 1.5, code under test in github.local

- **Import:** `workflows/import-sources.yaml` (`scripts/import_sources.py`).
  It pushes vars.yaml's `sources` table to github.local `fullsend-ai/*`.
  Patched branches are built from `patches/*.patch` with `git am`, using a
  fixed committer and date, so the same base and patch always give the same
  SHA. It never force-pushes.
  - `markov-run-bdedd44d` pushed strat-creator, then hit `503 sqlite_locked`
    creating rfe-creator. The API calls now retry, as end-to-end's import
    does.
  - `markov-run-14a70679` pushed the rest.
  - `markov-run-5781d29a` (idempotence check) found all 10 branches
    unchanged.
- **Branches on github.local:**

  | Repo | Branch | Commit |
  | --- | --- | --- |
  | strat-creator | main / pr-100 / pr-100-base | `d55c647` / `e4fca89` / `15b93ac` |
  | strat-creator | test/initiative/pr-100/no-claude-version-pin | `6fb79ef7c5c8` (patch on `e4fca89`) |
  | strat-creator | test/initiative/pr-100-base/no-claude-version-pin | `dc715f17d3a4` (patch on `15b93ac`) |
  | rfe-creator | main | `a1b246e` (upstream main has since moved to `6e57277`) |
  | epic-creator | main / pr-40 / pr-40-base | `79b711d` / `424bffd` / `965d368` |
  | epic-creator | test/initiative/pr-40/initiatives-in-rhaistrat | `b66984a3d862` (patch on `424bffd`) |

- **The no-claude-version-pin patch:** `check_claude_runtime.check()`, in
  both its `scripts/` copy and its plugin copy, reports the version but no
  longer requires 2.1.296; an unreadable version is still rejected. Its test
  is changed to match. It applies to both `pr-100` and `pr-100-base`.
  strat-creator's unit set (`make test-unit`: `tests/` without
  `test_strat_pipeline_workflow.py`) on the `pr-100` patch branch, run
  locally: 1746 passed and 5 skipped, in 44 min 31 s.
- **P-28 (markov behaviors these workflows must allow for; all fixed here):**
  - **`shell_exec` ignores `args`:** it runs only `bash -c <command>`. So
    every earlier `require_ok` gate here ran a bare `python3` with empty
    stdin and passed regardless, and every `summarize` step printed
    nothing. Earlier results stand, because each report was read directly.
    Gates are now `report_gate` (`scripts/require_ok.py` through
    `script_exec`), checked both ways, and summaries are in `command`.
  - **`set_fact` evaluates each value as an expression:** a bare path is
    parsed as division. Literals are written `"{{ 'literal' }}"`.
  - **Facts and one-expression templates are typed:** `"[]"` becomes a
    list and `"5400"` a number. `script_exec` env must be strings, so such
    values go through `to_json`.
- **1.5, network endpoints:** recorded in `phase1/remote-urls.md`. The rules
  for every run:
  - `JIRA_SERVER=https://jira.local`;
  - `RESULTS_REPO_URL` and `ORG_PULSE_*` unset (`STRAT_DRY_RUN` doesn't stop
    the results push);
  - no Atlassian MCP server but the emulator's, which is the dashboard's
    default.

  Public reads stay allowed: architecture-context, assess-rfe and the
  strat-creator fetch.

## 2026-11-05: Phase 1.6, clone check in a job

- **Workflow:** `workflows/check-sources.yaml` submits one dashboard script
  job (`scripts/clone-check.sh`) on `pipeline-agent:rhaistrat-initiative-tests-2.1.296`.
  The script runs from the github.local mirror at the run's own commit.
  `scripts/run_dashboard_job.py` (step type `dashboard_job`) is the
  reusable submit-and-wait for later phases.
- **First full run:** `markov-run-d1962aec`, job
  `script-clone-check-all-claude-haiku-4-5-1105-143826-0ae1bd`, 58.6 min.
  - All 10 branches cloned from github.local inside the job. Each is its pin;
    each patched branch is one "Test patch:" commit on its pin.
  - The Jira emulator answers from the job.
  - strat-creator `pr-100` unit set: **PASS**.
  - epic-creator `pr-40` and its RHAISTRAT patch branch: FAIL, on 2 of the 4
    P-23 tests the check had deselected.
- **P-29 (harness, fixed):** epic-creator has no pytest config, so pytest
  takes the nearest parent `pyproject.toml` as rootdir and config. In the
  job that's `/app`, the image's Breadboard copy; locally it's the
  Breadboard checkout.
  - So the node ids were rootdir-relative, the `--deselect` names matched
    nothing, and Breadboard's pytest settings applied to epic-creator's tests.
  - Every local epic-creator run in this log ran that way too. That
    includes the P-23 baselines and the test-patch run.
  - Rechecked with `--rootdir=. -c /dev/null`: `pr-40` fails exactly the
    four P-23 tests (46 passed). `main` passes all 50. With the four
    deselected: 46 passed, 4 deselected. So P-23 stands.
  - `clone-check.sh` now runs epic-creator that way.
- **Rerun:** `markov-run-8d4a9a6d`, job
  `script-clone-check-all-claude-haiku-4-5-1105-153910-358aec`, 58.3 min:
  **ALL PASS.**
  - All 10 branches are at their pins, or one test patch on them.
  - The Jira emulator answers.
  - strat-creator `pr-100` unit set passed.
  - epic-creator `pr-40` and `test/initiative/pr-40/initiatives-in-rhaistrat`
    passed, with the 4 P-23 tests deselected.
  - The report keeps only PASS/FAIL lines, so the per-suite counts are not
    in it; the local counts are above.

## 2026-11-05: plan 0.7 (in Phase 1.6), rendezvous hook

- **Mechanism:**
  - `scripts/rendezvous_hook.py`: a `PreToolUse` hook on `Bash`, passed
    with `--settings`.
  - `plugins/rendezvous-probe`: a one-step Workflow whose step agent runs a
    harmless command that mentions `push_refined_strategies.py`, like
    strat-creator's Push step.
  - `scripts/hook-check.sh`: runs `claude -p` from a strat-creator `pr-100`
    clone, with strat-creator's plugin and the probe plugin, and plays the
    test's part. `workflows/check-hook.yaml` runs it on the 2.1.296 image,
    billed to `rhaistrat-initiative-tests` through `job_relay`.
- **Runs:** `markov-run-b509786d` and `markov-run-0205653c` (42 s each).
  Both ALL PASS:
  - the hook matched the push-shaped command inside the Workflow step agent
    (`agent_id` set; the main session made no Bash call);
  - it held the call until the test's acknowledgement (5 s hold), was
    released by it, and the step agent's command ran only after the
    acknowledgement;
  - `claude -p` with strat-creator's plugin loaded exited 0.
- **Limit of the evidence:**
  - The stream-json output reports only `SessionStart` hooks, one
    `SessionStart:startup`. That is most likely strat-creator's
    `check_claude_runtime.py`, the only `SessionStart` hook from the loaded
    plugins.
  - It doesn't report `PreToolUse` hooks. So whether strat-creator's own
    `PreToolUse` hooks (`review_scope.py`) ran on the same call isn't shown.
  - M3a/M3b show it directly: their push step is a real managed run, with
    those hooks active.

## 2026-11-05: why strat-creator's unit set takes about 45 minutes

- **Profile:** `pytest --durations=40` on `pr-100` (local, 44 min 53 s):
  1746 passed and 5 skipped.
  - The 40 slowest tests take 13 to 29 s each, about 11 minutes in all.
    Nearly all are host-proof tests: `test_pr93_host_proof.py`,
    `test_pr93_recorder_boundaries.py`, `test_pr93_push_publication.py`,
    `test_batch_freshness_isolation.py` and `test_host_review_readback.py`.
    Each drives prepare, push, review and validate against the in-process
    Jira emulator, and most are parametrized 6 to 10 ways.
  - The other ~1,700 tests average about 1.2 s, run serially.
  - The emulator starts once per session (`tests/conftest.py` `jira_emu`,
    session-scoped), so startup is not the cost.
- **Consequence:**
  - Routine checks don't rerun this set; `check-sources`' clone, commit and
    Jira checks take seconds.
  - Rerun it only for a change to strat-creator code: the patch's own tests,
    plus `test_pr93_*` when the push or review flow is touched.
  - If the whole set is needed again, it can be parallelized with
    pytest-xdist, one emulator per worker on its own port, on a job with
    more CPUs. The job here is limited to 2 CPUs.

## 2026-11-05: Phase 2, scenario framework, D7-reg, D11 and D7-run

- **Framework:** each scenario runs through `workflows/run-scenario.yaml`
  (`--var scenario=<id> --var strat_branch=pr-100|pr-100-base`).
  - That workflow resets Jira, then runs `scripts/scenario-job.sh` in one
    dashboard job on the 2.1.296 image.
  - `scenario-job.sh` clones strat-creator from github.local, runs
    `uv sync`, points Jira at `https://jira.local`, unsets the
    real-service writers, and runs `scripts/scenarios/run.py <id>`.
  - Scenario modules print PASS, FAIL, EXPECTED-FAIL and XPASS lines
    (`scripts/scenarios/harness.py`). An XPASS fails the run, so a fix that
    lands is noticed and the pin flipped.
- **D7-reg** (`markov-run-102a7f93`, 34 s): ALL PASS.
  - P-9 shows as EXPECTED-FAIL: `RHAISTRAT-5 RHAIRFE-7` gives exit 0,
    `rfe-strategy`, with no error.
  - The other cases behave as documented:
    - `RHAISTRAT-5` alone: exit 3, ambiguous;
    - `ISTRAT-1 RHAIRFE-7`: exit 1, conflicting;
    - `--type initiative-strategy RHAIRFE-7`: exit 1, conflicting;
    - `--type initiative-strategy RHAISTRAT-5`: initiative-strategy;
    - `RHAIRFE-7`: rfe-strategy.
- **D11** (local against `pr-100`): `tests/test_epic_handoff.py` passes, and
  the initiative-strategy gaps are exactly `{issue_type, target_version}`.
- **D7-run** (`markov-run-a05cbde9`, 32 s, live `STRAT_DRY_RUN=0`): ALL PASS.
  - Each of these exits 1 with its documented message, and the request
    audit shows zero writes:
    - an Initiative key with `STRAT_TYPE` empty;
    - an RFE key as `initiative-strategy`;
    - `CONFIG_FILE` with `initiative-strategy`, single and batch;
    - resume mode;
    - an unknown type.
- **P-30 (new):** a RHAISTRAT **Feature** key passed as `RFE_KEY` to a
  single `initiative-strategy` run is accepted. `prepare_run.py` checks only
  the key pattern (`^RHAISTRAT\d+$`), never the issue type.
  - The Feature got exit 0, acquired, resume point `create`, and a lock
    write (`PUT /rest/api/3/issue/RHAISTRAT-2`, adding
    `strat-creator-processing` and an owner label).
  - A full run would go on to write an Initiative strategy onto a Feature.
  - Batch mode is not affected, because its discovery query filters on
    `issuetype = Initiative`.
  - `release-locks.sh` cleaned the labels afterwards.
  - Now pinned as EXPECTED-FAIL in D7-run.

## 2026-11-05: Phase 2, run-strat.sh, R1 and R2

- **Built (by a delegated agent, checked here):**
  - `scripts/run-strat.sh`, the runner contract's wrapper;
  - `scripts/strat_harness.py`;
  - `scripts/fullsend-check-output`, verbatim from v0.47.1;
  - `scripts/stub-claude`;
  - `scripts/fixture_producer.py`, which reaches a passing result with
    strat-creator's own helpers and no model;
  - `scripts/scenarios/strat_runs.py`, `r1.py` and `r2.py`.

  `run-strat.sh` refuses to start (exit 2) when Jira isn't the emulator,
  when `RESULTS_REPO_URL` isn't on github.local or gitlab.local, or when
  `ORG_PULSE_URL` is set. Its deviations from Fullsend are listed in its
  header.
- **R1** (`markov-run-27698321`, `markov-run-c779d610`): ALL PASS, 63 checks.
  - **P-15 confirmed:** an unseeded Initiative fails validation only with
    `FAIL: RHAISTRAT-1 is missing Jira label(s) strat-creator-auto-created`.
    Then the sweep runs, the post-script doesn't, the run exits 1 and locks
    are released. Pinned EXPECTED-FAIL.
  - **Initiative with `strat-creator-auto-created` seeded:** validation
    gives `PASS: result matches the run record, progress, artifacts and
    scores`. The post-script ran, `handoff/` and `bundle/` exist, the run
    exits 0, and the Initiative keeps its labels, attachments and comment.
  - **RFE type:** the same, through a cloned Feature.
- **R2:** ALL PASS once (`markov-run-6ad9d302`, 55 checks):
  - **R2a:** exit 78 gives run status 0.
  - **R2b:** a missing result, plus a partial-result variant.
  - **R2c:** a schema-invalid result, plus a non-JSON variant.
  - **R2d1:** a nonzero agent exit with no result fails the run.
  - **R2d2:** a nonzero agent exit with a passing result still gives run
    status 0, with `claude_rc` 3 recorded.
  - **R2e:** a failing post-script fails the run.
  - **R2f:** a pre-script failure fails the run.

  It then failed 3 of 4 runs in R2d2 only (`markov-run-f154914c`,
  `markov-run-77b77e9d`, `markov-run-dc79671b`), on P-31.
- **P-31 (Jira emulator, fixed):** the emulator committed a write only after
  sending its response.
  - FastAPI 0.135 runs a request-scoped yield dependency's teardown after
    `await response(...)`, and `DatabaseOperationMiddleware` releases its
    lock when `call_next` returns.
  - So a client that reads back at once could see the pre-commit state.
    strat-creator's side-effect journal then raises `UncertainWrite`
    (push), or leaves a lock live (release).
  - Fixed in `checkouts/jira-emulator`: every `Depends(get_db)` is now
    `scope="function"`, which commits before the response is sent. Its
    regression test fails on the old scoping. Suite: 300 passed, 17
    skipped; lint is clean. Bug record:
    `docs/bugs/commit-after-response-stale-read.md`. Deployed, and pushed
    to `jctanner/jira-emulator` main as `ccd64c7`.
  - **After the deploy, R2 passed 3 of 3:** `markov-run-1744502a`,
    `markov-run-793719e5` and `markov-run-2fdd2fbd`, about 2 min 45 s each.
    The R2d2 flake is gone.
- **Runner-contract points the R1/R2 build settled:**
  - **R2a setup:** rubric-pass alone doesn't skip an Initiative; that's
    P-11. The skip case needs auto-refined plus rubric-pass.
  - **No host clone at cleanup:** `release_rc` is 0, not 1.
    `run-fullsend.sh` releases only when `release-locks.sh` exists.
  - **Staff section:** the empty template is equivalent when there's no
    strategy attachment.
  - **Originals:** plain originals files are accepted.
  - **Initiative frontmatter:** `strat_id`, `title`, `source_initiative`,
    `priority` and `status` are required.
  - **rfe-strategy push:** it writes the strategy into the Feature's
    description; it doesn't attach it.
  - **Still unverified:** SafeDownload's sanitisation (the wrapper copies),
    and how the OpenShell provider delivers credentials.

## 2026-11-05: Phase 2, D2, D3, D5 and D9

- **D2** (`markov-run-68195a6f`, then `markov-run-19a0718e`): ALL PASS.
  - Discovery by `list-rfe-ids.py --jql-default --type initiative-strategy`
    and by `prepare_run.py batch` (dry run, no writes) agree.
  - Selected: the open, labelled Initiative.
  - Left out: an unlabelled Initiative, a locked one, a Closed one, and a
    RHAISTRAT **Feature** carrying the intake label.
  - **P-14 confirmed:** an Initiative also labelled
    `initiative-needs-attention`, and one without
    `initiative-autofix-opt-in`, are both selected.
- **D5** (`markov-run-2f03477a`): ALL PASS, 17 checks.
  - **Batch:** discovery leaves out the three skip labels with and without
    auto-refined. A human-sign-off Initiative is discovered but not
    acquired.
  - **Single:** each blocking label is not acquired and nothing is written
    (exit 78), except the pin.
  - **P-11 confirmed:** in a single run, `strat-creator-rubric-pass` without
    `strat-creator-auto-refined` is acquired with resume point `create`, and
    locked with a write.
  - **Attachment only:** an Initiative with only a strategy attachment is
    acquired with `create`, in both modes.
- **Harness fix (P-32, ours):** the first D5 run (`markov-run-5e1d98ce`) ran
  every `prepare_run.py` on one clone.
  - A batch run's `tmp/strat-input.json` stayed there. Later single runs'
    lock writes were checked against its acquired list, and refused with
    `write target is outside acquired RFEs`, exit 1.
  - That made P-11 look fixed (an XPASS) and failed the attachment cell.
  - `harness.Ctx.prepare()` now removes what `pre-strategy.sh` removes
    (`artifacts/strat-*`, `artifacts/reports`, `tmp` and the run files)
    before each run. D2, D5, D7-run and D9 all use it.
- **D9** (`markov-run-54640acf`, then `markov-run-de8fe5b2`): **M1
  confirmed.**
  - `find_strat_for_rfe.py` returns the Cloners-linked Initiative as the
    RFE's STRAT.
  - With that Initiative carrying `strat-creator-rubric-pass`, a single
    rfe-strategy run skips the RFE (exit 78), although the RFE has no
    Feature.
- **D3** (`markov-run-4d05b7ec`): ALL PASS, 20 checks. This is a single
  Initiative, seeded with `strat-creator-auto-created` because of P-15.
  - The one strategy attachment has its Strategy and SME sections and no
    `[DRAFT]`.
  - auto-refined and rubric-pass were added, the intake label was kept, and
    no lock labels remain.
  - The summary and description are byte-identical, and the audit shows no
    PUT that sets either field.
  - **Repeat:** skipped (78, run status 0), with nothing changed and no
    Jira writes.
  - The first D3 run (`markov-run-2b272070`) failed only on my assertion
    "the newest attachment is the strategy". The review publication
    attaches `{key}-review.md` after the push; the check now looks at the
    newest strategy attachment.
- **D4:** the first run (`markov-run-d47e9c6a`) failed at `pr-100-base`.
  The fixture set `type=rfe-strategy`, but the base's `strat-task` schema
  has no `type` field (`Error: unknown field 'type'`). The fixture now sets
  `type` only where the checkout's schema defines it.
  - **Rerun** (`markov-run-f5b2690b`): ALL PASS, 28 checks. An RFE created
    and pushed at `pr-100` and at `pr-100-base`, on identical seeds, gives
    the same Jira effects, with keys, ids and the per-clone digest label
    left out:
    - the RFE's labels;
    - the cloned Feature's type, summary, labels and Cloners link;
    - the strategy in the Feature's description;
    - the review attachment and the comment.

    PR #100 doesn't change the single-RFE flow.
  - R1 rerun after the fixture change (`markov-run-1ef34eef`): ALL PASS, P-15
    as expected.

## 2026-11-05: Phase 2, D5s, D6, D8, D10 and D10b

These were built by a delegated agent and checked here. Its changes:
- **`fixture_producer.py`:** single and batch over every acquired key, in the
  Workflow's order, with deferrals handled as the Workflow does. It adds
  `--pause-before-push DIR` (the stub-level mid-run edit point).
- **`strat_runs.py`:** batch, pause and audit helpers.
- **`harness.py`:** `ctx.clean()` is split out of `ctx.prepare()`.

All runs are on `pr-100`.

- **D5s** (`markov-run-3350ad06`): ALL PASS, 18 PASS and 3 EXPECTED-FAIL.
  - **(a) Direct path:** an Initiative's SME input survives import, refine
    and push.
  - **(b) Managed single run, F2 confirmed:** `record-create` fails with
    `freshness: create SME input differs from live Jira: RHAISTRAT-3`.
    - `strat_freshness.record("create")` compares the local SME section with
      `jira_human()`, which reads the SME section from the *description*.
      For an Initiative the SME input lives in the strategy attachment, so
      the description has none, and the comparison fails.
    - The run then fails: result `failed`, exit 1.
  - **(b-batch), added: an SME Initiative plus a clean one in one batch.**
    `record-create` fails for the whole batch (`create deferral lacks
    independent change evidence`), and the clean Initiative fails too.
- **F2's real impact:** a managed Initiative run whose strategy attachment
  already holds SME input can't get past create. In a batch, one such
  Initiative stops every ticket. That contradicts the batch-isolation rule.
- **D6** (`markov-run-e95c9103`): ALL PASS, 68 checks. The Initiative batch,
  by state:
  - a new Initiative is done in full;
  - one with an earlier attachment (empty SME) is done in full, and its
    earlier attachment is byte-identical;
  - sign-off is discovered but not acquired;
  - approved, and locked by a foreign owner: neither is discovered, and the
    foreign lock survives.

  Writes landed only on the two processed tickets. The repeat is skipped
  (78, status 0) with nothing changed and no writes.
- **P-33 (new): the derived-lock guard can never succeed on an Initiative.**
  `lock_issues.py lock-strat` always looks for an RFE Cloners link. It gives
  exit 2 "no Cloners link to RHAIRFE found", exit 1 on a sign-off, or exit 2
  "missing required label: strat-creator-auto-created". It never writes.
- **D8** (`markov-run-30231002`): ALL PASS, 44 checks. One reset, then an
  RFE batch (2 RFEs into 2 Features), an Initiative batch (2), then a second
  RFE batch (1 new RFE).
  - Each run wrote only to its own tickets.
  - Every earlier ticket kept its labels, links, attachments and comments.
  - The second RFE batch discovered only the new RFE.
- **D10** (`markov-run-291eee64`): ALL PASS, with **F2/M2 confirmed** as
  EXPECTED-FAIL.
  - The Initiative was seeded with an empty-SME attachment; with SME text,
    F2 stops create first.
  - At the pause, a newer same-name attachment with changed SME text was
    uploaded.
  - The push of the unchanged local artifact raised
    `ValueError: freshness: managed pipeline cannot edit SME input`, not
    `StaleTicket`.
  - The run failed (exit 1, no deferral). The SME edit is still the newest
    attachment, and the lock was released.
- **D10b** (`markov-run-51b00894`): ALL PASS, 17 checks, as the plan says.
  - In a 2-Initiative batch, a description edit at the pause defers only
    that ticket ("live RFE inputs changed").
  - The other is pushed and approved, the result is `completed` with one
    deferred, validation and post-script pass, and the run status is 0.
- **Regressions after the fixture rework:** R1 `markov-run-0a0b5578`, R2
  `markov-run-4ffec0f4`, D3 `markov-run-9fdef5d5`, D4 `markov-run-6c1a8bca`.
  All ALL PASS.

## 2026-11-05: Phase 2 suite, double pass

- **Suite:** `workflows/phase2.yaml` runs vars.yaml's `phase2_scenarios`
  (15 scenarios) through `run-scenario`, one at a time, in two full passes.
  Each scenario starts from its own Jira reset.
- **First suite run** (`markov-run-fd1f4692`, 37 min): **all 30 scenario
  runs passed.** Every sub-run's `require_ok` gate completed, pass 1 and
  pass 2, sub-runs 0 to 14.
  - The suite's own final gate failed with `fork/exec /usr/bin/python3:
    argument list too long`. Each loop result carries its job's full
    report, so both passes' results exceed the environment limit.
  - The gate now reads them from files written by `write_file` steps.
- **markov:** `for_each` takes the list var by name (`for_each:
  "phase2_scenarios"`), not a template; a template fails to parse.
- **Rerun:** `markov-run-b2dc467c`, 36.9 min. **Breakpoint C passed.**
  - All 30 scenario gates passed: 15 scenarios times 2 passes, each from
    its own reset. The suite's `require_all` gate passed too.
  - Every pinned failure showed as EXPECTED-FAIL with its recorded failure,
    and none flipped:
    - P-9 (D7-reg);
    - P-11 (D5);
    - P-14 (D2);
    - P-15 (R1);
    - P-30 (D7-run);
    - M1 (D9);
    - F2 (D5s b and b-batch);
    - F2/M2 (D10).
  - **The plan's "the whole phase takes minutes" doesn't hold:** a pass
    takes about 18 minutes, mostly R1, R2, D6 and D8 (2 to 3.5 min each).

## 2026-11-05: Phase 3, M1 and M2 (spend approved: about $35, cap $50)

- **Wiring:**
  - `workflows/run-model-scenario.yaml` (`--var lane=pristine|compat
    --var model_agent=claude|stub`) runs `scripts/scenarios/m1.py` and
    `m2.py` (with `model_runs.py`) on the lane's image and branch, billed to
    `rhaistrat-initiative-tests` through `job_relay`.
  - `scripts/relay-usage.py` sums that project's telemetry per model, priced
    at the same API-equivalent Opus rates as the S1 note.
  - **Stub rehearsals, all passing:** M1 pristine `markov-run-e1f24d38`, M1
    compat `markov-run-e9719c60`, M2 pristine `markov-run-5cc9c7d2`, M2
    compat `markov-run-70027f77`.
  - The first M2 rehearsals failed on my own ADF-to-text helper, which
    rendered every heading at level 2. That's fixed.
- **M1, pristine lane** (`markov-run-cf047e80`, 19.9 min, **$7.45**): ALL
  PASS, 18 checks. Real agent, Claude Code 2.1.296, unmodified `pr-100`,
  one Initiative.
  - Validation passed, the post-script passed, and the locks were released.
  - The strategy attachment holds a 14,506-character strategy with its SME
    section and no `[DRAFT]`.
  - A review was published, with the verdict `strat-creator-rubric-pass`.
  - The description and summary are byte-identical. There were 7 writes:
    labels, two attachments and the comment, with no description or
    summary PUT.
  - **Usage:** 130 `claude-opus-4-6` calls (162k input, 590k cache write,
    3.46M cache read, 49k output), plus 1 Haiku call.
- **M2, pristine lane** (`markov-run-508c563a`, 35.6 min, **$12.99**): ALL
  PASS, 21 checks. Two identical RFEs, one at `pr-100` and one at
  `pr-100-base` (`15b93ac`), each with the real agent.
  - Both validated, ran their post-scripts and released their locks.
  - Each was cloned into one Feature with a real strategy in its
    description (11,332 and 8,628 characters, with the SME section), a
    published review and the verdict `strat-creator-rubric-pass`.
  - The RFE's labels and the Feature's non-verdict labels are identical at
    both commits.
  - **Usage:** 223 Opus calls.
- **Spend so far:** $20.61 all time on the project, $0.17 of it from Phase 0
  and 1 probes. The compatibility lane is estimated at about $20.50, for a
  total near $41, within the $50 cap.
- **M1, compatibility lane** (`markov-run-7e28a841`, 22.6 min, **$7.67**):
  ALL PASS, 18 checks. Claude Code 2.1.318, branch
  `test/initiative/pr-100/no-claude-version-pin`.
  - It matches the pristine lane: a 13,970-character strategy attachment,
    the verdict `strat-creator-rubric-pass`, a passing validation, and the
    same 7 writes with no description or summary PUT.
  - **Usage:** 133 `claude-opus-4-6` calls and 1 Haiku call. Unlike the
    `relay-job-check` probe (P-27), there were no unpinned
    `claude-opus-5-5` calls.
- **M2, compatibility lane** (`markov-run-0ff0b76c`, 33.6 min, **$11.85**):
  ALL PASS, 21 checks. Both RFEs, at the no-pin head and the no-pin base,
  validated and were cloned into Features with real strategies (8,339 and
  8,648 characters), published reviews and `strat-creator-rubric-pass`.
  The labels are the same at both commits. **Usage:** 229 Opus and 2 Haiku
  calls.
- **Breakpoint D1 (after M1 and M2, both lanes): passed.** All 6 model runs
  passed in both lanes. The lanes behaved the same: no difference
  attributable to the Claude Code version, so there's no
  Claude-version finding. Only the pristine results qualify PR #100.
- **Spend:** $39.97 for the 6 runs (M1 $7.45 and $7.67, M2 $12.99 and
  $11.85), against the approved about-$35 estimate and the $50 cap. The
  project total is $40.14, including $0.17 from earlier probes. These are
  API-equivalent figures, not an invoice.
- **Per-run cost:** an Initiative strategy took about $7.50 and 130 Opus
  calls; an RFE strategy about $6. That's above the S1 batch baseline of
  about $6 per strategy, which shared the batch's fixed overhead.

## 2026-11-05: Phase 3, M3a (spend approved: about $85, cap $110)

- **Wiring added:**
  - `run-strat.sh` takes `STRAT_CLAUDE_SETTINGS`, which adds `--settings`
    to the real claude.
  - `rendezvous_hook.py` takes `RENDEZVOUS_MARKER`, so it writes
    `paused.json`, the fixture's name.
  - `model_runs.start_batch` arms the hook (claude) or the fixture's pause
    (stub). A rehearsal checks that the settings reach the agent.
  - **Stub rehearsals:** M3a `markov-run-799cabd5`, M3b `markov-run-7e99d2b6`
    (F2/M2 as expected), M4 `markov-run-1a0e4f8c`, all ALL PASS.
- **M3a, pristine, first model run** (`markov-run-178a332a`, 8.9 min,
  **$6.11**): FAIL, 6 of 21 checks.
  - **What worked:**
    - The rendezvous hook paused the Workflow's push step agent at
      `python3 scripts/push_refined_strategies.py`. That's 0.7's mechanism,
      working in a real batch.
    - The description edit landed, and **only RHAISTRAT-1 was deferred**
      ("live RFE inputs changed"), as #93 intends.
    - The plugin's hooks (freshness, review-scope, completion and
      refine-checkpoint guards) ran beside the rendezvous hook and never
      blocked; the debug log shows status 0 throughout.
  - **What failed:** RHAISTRAT-3, the Initiative seeded with an earlier
    empty-SME strategy attachment.
    - The model refined its task file (`status: Refined`, `refine_count:
      1`), but the refine step "returned no result". Progress records
      refine only for RHAISTRAT-1 and RHAISTRAT-2. A Bash call failed at
      23:05:38.
    - At the push, `push_refined_strategies.py` pushed RHAISTRAT-2 (its
      strategy and auto-refined label are in Jira) and skipped RHAISTRAT-1
      as deferred. It then failed on RHAISTRAT-3 and exited 1.
    - The Workflow's push step treats any non-zero exit as "recorded: none"
      and fails the run. So **one ticket's failure stopped the whole batch,
      and Jira was left ahead of progress**: RHAISTRAT-2 is pushed in Jira,
      but progress records no push.
    - The agent then recorded a failed result, kept the deferral, and
      preserved the work for a resume.
  - **The cause of RHAISTRAT-3's refine failure isn't established.**
    `run-strat.sh` didn't archive the step agents' transcripts, and the pod
    is gone.
    - Leading hypothesis: recording the refine compares the local SME
      section with the earlier attachment's, and the model touched the SME
      template. D6's stub never touches it.
    - `run-strat.sh` now copies `claude-config/projects` (every step
      agent's transcript) into the record at extract time.
- **M3a, pristine, rerun** (`markov-run-7dedbf96`, 23.9 min, **$14.62**):
  **ALL PASS**, 21 checks.
  - Only RHAISTRAT-1 (edited) was deferred.
  - The push covered RHAISTRAT-2 and RHAISTRAT-3, and the result was
    `completed`, with RHAISTRAT-1 listed as deferred.
  - Validation and the post-script passed, the run exited 0, the sign-off
    Initiative was untouched, and the locks were released.
  - **Verdicts:** RHAISTRAT-2 `strat-creator-needs-attention`, a legitimate
    model outcome; RHAISTRAT-3 (with the earlier attachment)
    `strat-creator-rubric-pass`, a 18,209-character strategy.
  - **#93's batch deferral works with the real Workflow and the real
    rendezvous.**
- **P-34 (new):** one refine failure in two runs.
  - In the first run, RHAISTRAT-3's refine step returned no result although
    its task file was refined. The rerun didn't reproduce it, so the cause
    isn't established. The next occurrence will have transcripts.
  - **What isn't intermittent:** `workflows/strat-pipeline.js:261-269`
    counts the push only when `push_refined_strategies.py` exits 0, and the
    script exits 1 when any one target fails (`:146`).
  - So one ticket's push failure fails the whole batch's push step. Tickets
    already pushed in that call stay pushed in Jira, while progress records
    no push. That's a batch-isolation gap beside #93's deferral path, which
    does skip cleanly.
- **M3b, pristine** (`markov-run-45503b7e`, 8.4 min, **$5.66**): ALL PASS,
  with **F2/M2 confirmed with the real Workflow** as EXPECTED-FAIL.
  - At the pause, a newer same-name `RHAISTRAT-1-strategy.md` with SME text
    was uploaded and checked to be the newest.
  - The push step agent's transcript shows
    `ValueError: freshness: managed pipeline cannot edit SME input`, as D10
    pinned. Nothing was deferred, the push step returned no result, and the
    run failed (result `failed`, exit 1).
  - **Partial state:**
    - RHAISTRAT-2 and RHAISTRAT-3 got auto-refined and their strategy
      pushed, but progress records no push. That's P-34's pattern again:
      one ticket's error fails the batch and leaves Jira ahead of progress.
    - RHAISTRAT-1 has only its SME edit, still the newest attachment, and
      no new labels.
    - The sign-off Initiative is untouched, and the locks were released.
  - The scenario first looked for the ValueError only in the top-level
    stream; with claude the push runs inside a step agent. M3b now also
    searches the archived step-agent transcripts.
- **M4, pristine** (`markov-run-75c18cc4`, 23 min, **$27.54**): ALL PASS,
  28 checks. An RFE batch (2 RFEs) and an Initiative batch (2 Initiatives)
  started together, with the real agent.
  - Both validated, exited 0 and released their locks.
  - Each acquired exactly its own tickets. The Initiative batch's discovery
    never picked up the Features the RFE batch was creating in RHAISTRAT at
    the same time.
  - All 34 audited writes named a seeded ticket or one of the two cloned
    Features.
  - The Initiatives have no Cloners links, and no processing or owner label
    is left anywhere.
  - **Verdicts:** Features RHAISTRAT-3 and RHAISTRAT-4 got
    `strat-creator-rubric-pass`; Initiatives RHAISTRAT-1
    `strat-creator-rubric-pass` and RHAISTRAT-2
    `strat-creator-needs-attention`.
- **Checkpoint for M6–M7:** emulator snapshot
  `snapshot_m4-end-markov-run-75c18cc4_20261106_000737.db`, attachments
  included (449 files). It was made with a direct emulator admin call, before
  any other scenario reset Jira.
  - The plan's M4 fixture gate isn't built yet. The cohorts exist: approved
    Features RHAISTRAT-3 and -4, and an approved Initiative RHAISTRAT-1.
  - epic-creator also needs `strat-creator-human-sign-off`, which no run
    adds. That's the gate's recorded stand-in step.
- **Breakpoint D2 (after M3a, M3b and M4): passed.** M3a passed on its
  rerun; M3b pinned F2/M2 as expected; M4 passed. New finding: P-34.
- **Chunk spend:** $53.93 (M3a $6.11 and $14.62, M3b $5.66, M4 $27.54),
  against the approved about-$85 and the $110 cap. The project total is
  $94.07.

## 2026-11-06: Phase 3, M5 to M7 build, FX gate and rehearsals (spend approved: about $40, cap $60)

- **Built** (no model):
  - `scripts/scenarios/tools.py`: fresh github.local clones per workload, a
    venv per tool from its `requirements.txt`, and a headless
    `claude -p` runner (`claude-opus-4-6`, the tools' harness pin,
    skip-permissions) with stream-json transcripts. With the stub the agent
    is skipped and everything around it still runs.
  - `fx.py`: the M4 fixture gate. `m5.py` (rfe-creator), `epics.py` with
    `m6.py` (epic-creator main) and `m7.py` (PR #40 typed workloads).
  - `workflows/run-model-scenario.yaml`: `start_from` (reset, or restore a
    snapshot) and `snapshot_after` (snapshot once the gate passed).
  - `vars.yaml` `sources`: assess-rfe at rfe-creator's rubric pin
    `d8391ae` as `fullsend-ai/assess-rfe` branch `rubric-pin`
    (`markov-run-1c80f9f1`), so rfe-creator's bootstrap uses
    `ASSESS_RFE_REPO`/`ASSESS_RFE_REF` on github.local, not github.com.
- **FX, the M4 fixture gate** (`markov-run-cb24053b`, no model): ALL PASS,
  on the restored M4 end state. Snapshot
  `snapshot_m4-fixture_20261106_014322.db` is the M6/M7 start.
  - **Cohorts:** Features RHAISTRAT-3 and RHAISTRAT-4, Initiative
    RHAISTRAT-1 (RHAISTRAT-2, needs-attention, is not approved).
  - **Human sign-off, synthetic:** a seeded account `signoff-reviewer`
    ("stand-in for a person") added `strat-creator-human-sign-off` to the
    three. Nobody read the strategies.
  - **Seeding the gate needed, recorded as fixture steps:**
    - project RHAI is not in the emulator's reset seed (the preflight made
      it on the fly); FX creates it the same way;
    - the 96 end-to-end RHAI components;
    - Target Version as `customfield_10855`, a string field holding
      `rhoai-3.6` on the two Features (real Jira: a version picker),
      queried as `cf[10855] = "rhoai-3.6"`.
  - **Where strategies live (corrects the gate's first draft):** an
    Initiative's strategy is its `{key}-strategy.md` attachment (13,549
    characters); a Feature's is its description (18,775 and 25,823
    characters; the RFE path attaches only the review). That is the
    contract epic-creator expects: main reads the description by default,
    and PR #40's Feature workload has `description_fallback: true`. The
    first FX run failed on this (`markov-run-25fc7810`), as did the one
    before it on the missing RHAI project (`markov-run-1001adc8`).
  - RHAISTRAT-1's attachment has no frontmatter `type`; PR #40 checks it
    only when present.
- **Rehearsals, stub (no model), all pass.** Intake makes no model call, so
  **M6a and M7a are complete here**:
  - **M6a** (`markov-run-96954f57`): main with the production Feature JQL
    selects exactly RHAISTRAT-3 and RHAISTRAT-4, no Initiative, and each
    strat-task holds the Feature's description (18 and 23 headings). No
    Jira writes. **Recorded:** the untyped path, given a JQL without an
    issue-type clause, takes RHAISTRAT-1 too, as the inventory predicted.
  - **M7a** (`markov-run-ba9fa72d`): the `rhaistrat-strategy` workload
    (pr-40) selects the two Features; the `rhai-initiative` workload on the
    patched branch selects RHAISTRAT-1, from its attachment. Each workload
    selects nothing of the other. **P-12 confirmed** as EXPECTED-FAIL:
    unpatched pr-40 skips RHAISTRAT-1 with `Unknown or ambiguous tracker
    binding ('RHAISTRAT', 'Initiative')`.
  - **M5** (`markov-run-8a2fe05a`): bootstrap vendors the Initiative rubric
    and scorer from github.local; the production JQL fetch lists exactly
    the two opted-in Initiatives and writes nothing; strat-creator's
    intake (list-rfe-ids and a dry-run prepare) agrees on a hand-labelled
    rubric-pass. The first rehearsal (`markov-run-2cd4d7e1`) failed only
    because M5 didn't load the architecture context before `prepare`.
  - The emulator's seed has no `Outcome` issue type; M5 adds it through the
    config import and parents the Initiatives on an Outcome.
- **M5, pristine** (`markov-run-ef929929`, 8.9 min): ALL PASS, 15 checks.
  - `/rfe-auto-fix --type initiative --headless --jql <opt-in JQL>`: both
    opted-in Initiatives scored 10/10, feasible, alignment strong (against
    the Outcome), recommendation submit; no split, no revision. The
    auto-fix itself wrote nothing to Jira.
  - `submit.py --type initiative --auto-approve`: two writes, one PUT per
    Initiative, carrying only rfe-creator's fields (labels; no body change).
    No comments. Labels: `initiative-autofix-rubric-pass`,
    `initiative-feasibility-pass`, `initiative-alignment-strong`.
  - The control Initiative (not opted in) and the Outcome were untouched.
  - strat-creator's intake (pr-100: list-rfe-ids and a dry-run prepare)
    selects exactly the two, not the control.
  - Not exercised: P-14 (neither was flagged needs-attention), splits and
    the Approved transition.
- **M6b, epic-creator main** (`markov-run-087dfa50`, 27.6 min): ALL PASS,
  20 checks (M6a re-checked in the same job).
  - Both Features' decompositions passed review at 14/14 (the real gate;
    the end-to-end demo's synthetic 100 is not used).
  - RHAISTRAT-3: 4 Epics, no Blocks links (none declared). RHAISTRAT-4: 6
    Epics, all Blocks-linked. All parented on their Feature in RHAI, all
    with real components (none `epic-creator-needs-component`), both
    Features marked `epic-creator-auto-decomposed`.
  - 27 writes, all on the two Features or their new Epics; nothing on
    either Initiative.
- **M7, PR #40** (`markov-run-2961732a`, 40.4 min): ALL PASS, 34 checks,
  with P-12 as EXPECTED-FAIL (M7a re-checked in the same job).
  - **Features** (`pr-40`, `--workload rhaistrat-strategy`): both 14/14
    (RHAISTRAT-4 after one revision); 4 and 6 Epics parented on their
    Feature, Blocks links among them, real components, processed label;
    25 writes, none on RHAISTRAT-1.
  - **Initiative** (patched branch, `--workload rhai-initiative`):
    RHAISTRAT-1 decomposed into 3 Epics in RHAI **parented on the
    Initiative itself**, Blocks-linked, real components (AI Core
    Dashboard, AI Hub), 14/14 with no revision; RHAISTRAT-1 marked
    processed. 8 writes, none on the Features.
  - Typed submission accepted strat-creator PR #100's Initiative
    attachment as the strategy (no frontmatter `type`, so PR #40's type
    check did not apply).
- **What M5 to M7 show for PR #100:** the Initiative produced by PR #100
  feeds PR #40's Initiative workload end to end once that workload is bound
  to RHAISTRAT (P-12), and the Feature path into epic-creator (main and PR
  #40) is unaffected. The Initiative and Feature workloads, run as separate
  jobs with their own JQL, never touch each other's tickets.
- **Breakpoint D3 (after M5 to M7): passed.** No new finding beyond the
  seeding notes above; P-12 confirmed.
- **Chunk spend:** $28.79 API-equivalent on the relay (M5, M6, M7), against
  the approved about-$40 and the $60 cap. Agent self-reports: M5 $4.44
  (orchestrator), M6 $11.03, M7 $8.63 and $3.20. The project total is
  $122.86.
- **M8, pristine, first run** (`markov-run-6251b466`, 42.8 min, **$12.89**):
  1 FAIL, P-15 as EXPECTED-FAIL.
  - **Initiative chain, complete as the plan expects:** rfe-creator
    (explicit-id auto-fix, then submit) scored RHAISTRAT-2 10/10, feasible,
    alignment partial: `initiative-autofix-rubric-pass`. strat-creator
    pr-100 then refined and reviewed it (`strat-creator-auto-refined`,
    verdict `strat-creator-needs-attention`), and **validation failed with
    P-15**: `RHAISTRAT-2 is missing Jira label(s)
    strat-creator-auto-created`. The run exited 1. This is P-15 on a ticket
    that came from rfe-creator, not a seeded one.
  - **RFE chain stopped at rfe-creator:** RHAIRFE-1 got
    `rfe-creator-needs-attention`, "WHY scored 0/2": the seed had a problem
    statement and acceptance criteria but no business justification. A
    correct review of a thin seed, not a defect. strat-creator and
    epic-creator were not reached.
  - Rehearsal before it: `markov-run-ede70af3` (stub, all pass).
- **M8-rfe** (`scripts/scenarios/m8_rfe.py`): the RFE chain only, with the
  RFE seed given a business case (named account types, renewal impact,
  strategy reference). Rehearsal `markov-run-f1d083f0` (stub).
- **M8-rfe, pristine** (`markov-run-bbf8c15d`, 31.2 min, **$11.13**):
  1 FAIL, on a model verdict.
  - **rfe-creator** passed the RFE with the business case: score 10/10,
    `rfe-creator-autofix-rubric-pass` and `rfe-creator-feasibility-pass`,
    and also `rfe-creator-needs-attention` (a `right_sized` note), with a
    needs-attention comment. The emulator has no Approved transition for an
    RFE, so `--auto-approve` only warned.
  - **The RFE side of P-14:** strat-creator's RFE intake took RHAIRFE-1
    with both labels; its RFE gate doesn't exclude
    `rfe-creator-needs-attention` either. The RFE gate predates PR #100,
    so this is not an Initiative regression; it is recorded beside P-14.
  - **strat-creator pr-100** cloned it into Feature RHAISTRAT-3, refined
    it, reviewed it and validated (exit 0, validation PASS). The review
    verdict was **revise, 5/8** (feasibility 1, testability 1, scope 1,
    architecture 2; all four reviewers revise): batch inference not
    addressed, anonymous access undermines namespace-scoped limits, the
    gateway's existing rate limiting not reused, effort arithmetic
    inconsistent. So the Feature got `strat-creator-needs-attention` and
    the chain stopped before the sign-off and epic-creator. A legitimate
    review outcome, not a defect.
- **M8 overall:** both chains ran on tickets that started at rfe-creator.
  - The Initiative chain stops at P-15, as the plan expects.
  - The RFE chain reached strat-creator's review and stopped on its
    verdict. The epic-creator half of the RFE chain is covered by M6 and
    M7, on Features strat-creator approved in M4. M8 as a single unbroken
    run would need either another review cycle or an explicitly synthetic
    approval, recorded as synthetic (plan, M4 fixture gate).
- **Breakpoint D4 (after M8): reached.** New: the RFE-side P-14 note. P-15
  confirmed on a ticket from rfe-creator.
- **M8 spend:** $24.02 ($12.89 and $11.13) against the $50 cap. The
  project total is $146.88.
