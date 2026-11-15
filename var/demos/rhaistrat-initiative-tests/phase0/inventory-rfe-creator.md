# Phase 0.2 inventory: rfe-creator's Initiative type

- **Source:** rfe-creator main `a1b246e` ("Release 0.4.0: the classification
  stages and the needs-attention label removal", #294). Plugin version
  `0.4.0` (`.claude-plugin/plugin.json`).
- **Checkout:** `checkouts.tmp/fullsend-ai/worktrees/rfe-creator-main`. All
  `path:line` references below are relative to it unless marked `strat:`
  (`checkouts.tmp/fullsend-ai/worktrees/strat-creator-pr-100`, head
  `e4fca89`) or `bb:` (the Breadboard root).
- **Method:** code reading only. No tests, no network calls, no Jira. A
  statement marked **unverified** could not be settled from the code.
- **Release 0.4.0 commit:** it only bumps the two manifests. The behaviour
  it names came in with earlier merges that are already on main: the
  `classification` block, review-time misfile flagging, and
  `_cleared_attention_label`.

## 1. The Initiative type

### Descriptor

- **Descriptor file:** `types/initiative/type.yaml`, validated by
  `types/_schema/type.schema.json`. The type's other files are data only
  (`types/README.md:5-9`):
  - `template.md`;
  - `prompts/{create-guidance,review-rules,review-sections,revise-rules,split-rules}.md`;
  - `dimensions/{feasibility,alignment}.md`;
  - `eval/`.
- **Name:** `type: initiative`, entity `Initiative` (`type.yaml:13-14`).
- **Jira binding** (`type.yaml:37-49`):
  - tracker `jira`, project `RHAISTRAT` (since 2026-10-28, AISDLC-461;
    RHOAIENG before), issue type `Initiative` (sent by name);
  - key prefix `RHAISTRAT-`;
  - local draft prefix `INIT-` (`^INIT-\d+$`); id field `initiative_id`.
- **State map** (`type.yaml:44-46`):
  - `approved: Approved`. The comment says RHAISTRAT's real Initiative
    workflow has no Approved status, so the live transition is skipped. The
    rfe-creator tests patch the emulator workflow to add one
    (`tests/conftest.py:207-215`).
  - `close_superseded: {transition: Closed, resolution: Obsolete}`, used by
    split.
- **Binding override:** the binding can be overridden through
  `RFE_CREATOR_BINDING_INITIATIVE_{PROJECT,ISSUE_TYPE,LOCAL_PREFIX}`
  (`scripts/submit.py:33-36`). The bare `JIRA_PROJECT` / `JIRA_ISSUE_TYPE`
  shorthand is refused (`submit.py:1116-1120`).
- **`query_default`:** `project = RHAISTRAT AND issuetype = Initiative`
  (`type.yaml:84`). Nothing reads it. Queries arrive only through `--jql`.
- **`parent_key_patterns`:** `RHAISTRAT-\d+`, `INIT-\d+` (`type.yaml:85`). An
  Initiative's Jira `parent` is a RHAISTRAT Outcome.
- **Companions** (`type.yaml:56-58`):
  - `comments: false`: the Initiative fetch does **not** fetch comments;
  - `removed_context: true`.
- **Classification block** (`type.yaml:17-35`), new in 0.4.0: summary,
  driver, signals, counter-signals and examples. It is used at create time
  (interactive only) and at review time (misfile flagging).

### How a run selects Initiatives

- **Type resolution** (`docs/working-with-work-item-types.md:46-61`;
  `scripts/type_registry.py resolve`). The ladder is:
  1. `--type initiative`;
  2. `type:` in a batch file;
  3. id grammar: `RHAISTRAT-`/`INIT-` ids resolve to `initiative`;
  4. otherwise the legacy default `rfe`.

  A headless run with no `--type` and no ids resolves to `rfe`
  (`.claude/skills/rfe-auto-fix/SKILL.md:30-34`).
- **Explicit mode:** the ids are given on the command line
  (`rfe-auto-fix/SKILL.md:73-78`).
- **JQL mode:** `--jql "<q>"` goes to `scripts/snapshot_fetch.py fetch`
  (`rfe-auto-fix/SKILL.md:56-62`):
  - The script wraps the query as
    `(<q>) AND statusCategory != Done AND (labels not in (initiative-ignore, initiative-split-quarantine) OR labels is EMPTY)`
    (`scripts/snapshot_fetch.py:591-595`).
  - It cross-checks the positive `project`/`issuetype` clauses against the
    type's binding (`snapshot_fetch.py:83-113,166-210`).
  - The snapshot is a hash of each description. Unchanged Initiatives that
    were already processed are skipped unless `--reprocess` is given
    (`snapshot_fetch.py:1-31`). Snapshots go to `artifacts/auto-fix-runs/`
    (`snapshot_fetch.py:58,672`), or are read from `--data-dir`.
- **`scripts/jql_query.py`:** a key-listing helper. It wraps a query with
  `statusCategory != Done AND (labels not in (initiative-ignore, initiative-autofix-rubric-pass) OR labels is EMPTY)`
  (`scripts/jql_query.py:27-43`). The auto-fix skill does not call it.
- **Opt-in label:** `initiative-autofix-opt-in` (`type.yaml:71`) is **read
  by no rfe-creator script**:
  - `type.yaml:71` and `docs/type-provider-guide.md:133-139` both say so.
  - Production selects Initiatives by putting this label in the
    **caller's** JQL. The caller is rfe-autofixer, a GitLab job outside this
    repository (MR !22), which reads the label from
    `type_registry.py get initiative conventions.labels.opt_in`. That job
    and its JQL are **unverified** here.
  - An explicit-id run, or a JQL that leaves out the label, reviews any
    Initiative.

### Stages

- **Declared stages:** `pipeline.stages: [create, review, submit, split, auto-fix, speedrun]`
  (`type.yaml:101`). They run through the generic skills
  `.claude/skills/rfe-{create,review,submit,split,auto-fix,speedrun}/` with
  `--type initiative`. The dotted names such as `/rfe.speedrun` are
  compatibility aliases for these skills
  (`.claude/skills/rfe.speedrun/SKILL.md:1-10`).
- **Setup context sources** (`type.yaml:102-104`):
  - `bash scripts/bootstrap.sh --type initiative`. This clones
    `github.com/fullsend-ai/assess-rfe` at ref `d8391ae…`
    (`type.yaml:125-127`; `scripts/bootstrap.sh:231-284`). It vendors the
    `assess-initiative` rubric and the `initiative-scorer` agent into
    `.context/` and `.claude/agents/` (`bootstrap.sh:260,396`).
  - `scripts/fetch-architecture-context.sh` (optional). This clones
    `github.com/opendatahub-io/architecture-context`
    (`fetch-architecture-context.sh:12,23`).
- **Auto-fix phases.** `pipeline_state.py` drives them. The poll phases are
  `initiative-{split,fetch,assess,feasibility,review,revise,alignment}`
  (`type.yaml:105`).
  - **fetch:** `scripts/fetch_issue.py <KEY> --fetch-all artifacts --type initiative`.
    The MCP `getJiraIssue` fallback is used only on exit 2, against
    `cloudId=https://redhat.atlassian.net`
    (`.claude/skills/rfe-review/prompts/fetch-agent.md:7-13`).
  - **assess:** the rubric, scored by the `initiative-scorer` subagent. The
    score fields are `what, why, scope, open_to_how, right_sized`
    (`type.yaml:94`).
  - **feasibility:** a blocking dimension (`type.yaml:116-118`).
  - **alignment:** non-blocking. It runs only when `parent_key` starts with
    `RHAISTRAT-`. Otherwise a stub records `not_assessed`
    (`type.yaml:119-123`).
  - **review:** the review decides the recommendation
    (`types/initiative/prompts/review-rules.md:5-9`):
    - `submit`: total ≥ 7 with no zeros;
    - `revise`;
    - `split`: `right_sized` = 0 and no other criterion is 0;
    - `reject`.
  - **revise / reassess:** auto-revision of the task body, up to the
    pipeline's cycles.
  - **split:** re-split when `right_sized` < 2 (`type.yaml:129`).
- **Classification.** This is the "classification stages" part of 0.4.0.
  When the text reads as another type (an RFE), the review agent sets
  `needs_attention=true` with `needs_attention_source=classification` and a
  reason `likely an RFE: …; consider /rfe-create --type rfe`. It keeps the
  scores and the recommendation as they are
  (`.claude/skills/rfe-review/prompts/review-agent.md:19,37`;
  `review-rules.md:15-17`). `scripts/preserve_review_state.py:131-230` keeps
  the flag across reassessment.
- **Jira writes.** The auto-fix pipeline itself does **not** write to Jira.
  None of `pipeline_state.py`'s modules import the write helpers. Only
  `scripts/fetch_issue.py`, `snapshot_fetch.py`, `jql_query.py`,
  `check_conflicts.py` and `bootstrap_snapshot.py` touch Jira, and they only
  read. Every write is in `scripts/submit.py`, which hands split parents to
  `scripts/split_submit.py` (`AGENTS.md:107-109`; `submit.py:1-8`).

## 2. Labels it sets and removes on an Initiative

All label names come from `conventions.labels` (`type.yaml:63-81`). The
prefix is `initiative`, with no `-creator` suffix.

| Label | Set when | Removed when |
| --- | --- | --- |
| `initiative-autofix-rubric-pass` | The review's `recommendation == "submit"` (`submit.py:1674-1675`). It is set both on a body update and on a "label only" pass when nothing changed (`submit.py:1970-1971`). It is also set on split children whose review is `submit` (`split_submit.py:839-840`). | Only (a) on the reject path, `rec in (reject, autorevise_reject)`, when the label is present (`submit.py:1850-1861`), and (b) when an interrupted revision is held or lifted (`_stale_verdict_labels`, `submit.py:411-417,2120-2121,2170`). **No removal when a later review returns `revise` or `split`**: the `else` branch adds verdict labels and strips only feasibility and needs-attention labels (`submit.py:2179-2189`). So an old rubric-pass label can outlive a failing re-review. Observed in the code; untested. |
| `initiative-needs-attention` (**not** `initiative-autofix-needs-attention`) | The review has `needs_attention: true` (`submit.py:1672-1673`), from feasibility, alignment `weak`, rubric, classification or an agent error. Also set on a held split (`submit.py:803-848`), a split failure (`submit.py:654-657`), an interrupted-revision hold (`submit.py:2120`) and split children (`split_submit.py:833-834`). A `[Initiative Creator]` comment comes with it, unless the label was already there at fetch (`submit.py:1020-1049`). | **New in 0.4.0:** `_cleared_attention_label` removes it when the review being published no longer flags the item and has no `error` (`submit.py:420-437`, applied at `:1981` and `:2189`). It is also removed when an interrupted-revision hold is lifted (`submit.py:2171-2174`). A `feasibility`-sourced flag that a passing revision fixed is cleared in the review file first (`scripts/check_revised.py:124-195`). |
| `initiative-auto-revised` | The item's review records `auto_revised` (`submit.py:1670-1671`). | Never. |
| `initiative-auto-created` | A new Initiative is created (`submit.py:1668-1669`), including split children (`split_submit.py` labels block, around `:815-844`). | Never. |
| `initiative-feasibility-{pass,fail,unknown}` | The review's feasibility verdict, when the review has no `error` (`submit.py:282-296,449-460,1677-1684`). | Stale ones are swapped out (`feasibility_label_changes`); all of them come off on reject. |
| `initiative-alignment-{strong,partial,weak}` | The review's `alignment` is one of the three. `not_assessed` adds nothing (`submit.py:1685-1688`). | **Never.** No removal code for alignment labels was found. |
| `initiative-split-result`, `initiative-split-child-<parent>-<child>-<fp>` | Split children (`type.yaml:67,72`; `split_submit.py` labels block). | Never. |
| `initiative-split-original` | The split parent, after it is closed Closed/Obsolete (`split_submit.py:972-1003`). | Never. |
| `initiative-split-quarantine` | A split failed partway (`submit.py:623-657`). | By a human only. |
| `initiative-ignore` | Never set. A human sets it to exclude an item from the fetch. | — |
| `initiative-autofix-opt-in` | **Never set or read by rfe-creator.** A human or the caller sets it, and the caller's JQL filters on it. | — |

### Answer to the 0.4.0 question

- 0.4.0's "needs-attention label removal" is `_cleared_attention_label`. It
  takes off a needs-attention label that a newer review no longer stands
  behind.
- rfe-creator still **sets** a needs-attention label. That label is spelled
  `initiative-needs-attention` (`type.yaml:68`;
  `submit.py:1673` composes `f"{label_prefix}-needs-attention"`).
- The string `initiative-autofix-needs-attention` does not occur in
  rfe-creator: `grep` finds no match.
- A needs-attention flag **does not stop the rubric-pass label**. The
  review keeps the recommendation when it raises the flag
  (`review-rules.md:13-17`; `review-agent.md:37`), and `_build_labels` adds
  both (`submit.py:1672-1675`). So an Initiative can carry
  `initiative-autofix-rubric-pass` and `initiative-needs-attention` at once,
  for example after a classification misfile or a weak alignment verdict.

## 3. What it writes to the Initiative

| Write | When | Code |
| --- | --- | --- |
| **Summary** = the task frontmatter `title` | Every create, and every update of an existing Initiative whose body changed (auto-revised). Not written on a "label only" or "SKIP" pass. | `update_issue` PUTs `summary` and `description` together (`jira_utils.py:237-246`; call at `submit.py:2335`); create at `submit.py:2385-2395`. |
| **Description** (ADF) | Same as the summary. The task file body goes through `strip_metadata`, which removes the frontmatter, HTML comments, `# KEY:` title lines and legacy metadata and revision notes (`jira_utils.py:753-812`), then through `markdown_to_adf`. A conflict check skips the write if Jira's description changed since the fetch (`submit.py:1903-1948`). | `submit.py:2321-2335` |
| **Description shape** | Template sections `## Objective`, `## Problem Statement`, `## Scope` (`types/initiative/template.md:12-20`). The template says formal sections are optional and prose is fine (`template.md:7`), so **no heading is guaranteed**. The review sections (`## Assessor Feedback`, `## Technical Feasibility`, `## Strategic Alignment`, `## Execution Considerations`, `## Revision History`, in `types/initiative/prompts/review-sections.md:5-17`) go into the local review file, **not** into Jira. | — |
| **Priority** | On create only (`jira_utils.py:203-212`). | — |
| **Parent** | On create only, when `parent_key` is a Jira key (a RHAISTRAT Outcome) (`submit.py:2373-2384`). | — |
| **Comment: removed context** | When the revision removed implementation detail. The comment starts with the preamble `*[Initiative Creator]* The following technical implementation details were removed from the Initiative description during review. This content may be useful as strategy context and is preserved here for reference:` (`type.yaml:83`). | `submit.py:2405-2419`; `artifact_utils.py:984` |
| **Comment: needs attention** | `*[Initiative Creator]* This Initiative has been flagged for human review:\n\n<reason>`, unless the label was already present. | `submit.py:1020-1049,2421` |
| **Comment: auto-approve** | With `--auto-approve`, after a successful transition to `Approved`. | `submit.py:2236-2248`; `jira_utils.py:317` |
| **Comments: split archival** | One comment per split child on the parent, starting `[Initiative Creator] Split child …`. | `split_submit.py:639-670` |
| **Transition** | With `--auto-approve` and `auto_approve_qualifies` (explicitly feasible): to `Approved`. If no such transition exists, it logs a WARNING and continues (`jira_utils.py:297-315`). Split parents go to Closed/Obsolete. | `submit.py:2236-2248`; `split_submit.py:972-1003` |
| **Issue links** | `Work item split`, parent→child, on splits only. | `split_submit.py:789` |
| **Attachments** | **None.** rfe-creator has no attachment code (no `attachment` call in `scripts/jira_utils.py`). | — |
| **Custom fields** | **None.** | — |

### What strat-creator PR #100 reads (cross-check)

- **Summary and description.** They are rfe-creator's. strat-creator never
  writes them (`strat:types/initiative-strategy/type.yaml:12-14,94,154-158`):
  - it copies the description into its local `## Business Need (from Initiative)`;
  - its strategy lives in the attachment `{issue_key}-strategy.md`
    (`strat:type.yaml:150-153`).

  This is consistent with rfe-creator, which writes no attachments, so the
  two never touch the same data.
- **The removed-context comment.** strat-creator matches `[Initiative Creator]`
  followed by the phrase
  `The following technical implementation details were removed from the Initiative description during review.`
  (`strat:type.yaml:41-43`, consumed in
  `strat:.claude/skills/strategy-refine/SKILL.md:68-72`). This matches
  rfe-creator's preamble (`type.yaml:83`). rfe-creator writes the prefix as
  `*[Initiative Creator]*`, italic in markdown, so in ADF it is a text node
  with an `em` mark. Whether strat-creator's matcher strips the marks is
  **unverified** (that is part of the strat-creator inventory).
- **Comments generally.** strat-creator has `companions.comments: true`
  (`strat:type.yaml` companions), so it fetches every comment, including
  rfe-creator's `[Initiative Creator]` notes.
- **Labels.** Only `initiative-autofix-rubric-pass` is read as a gate
  (`strat:config/initiative-settings.yaml:7-9`).
- **Status.** Closed and Resolved are excluded
  (`strat:initiative-settings.yaml:14-16`).
- **Ticket changes from strat-creator.** It adds `strat-creator-*` labels,
  comments and an attachment. rfe-creator's change detection hashes only the
  description (`snapshot_fetch.py:240-249`), and it fetches no comments for
  Initiatives. So strat-creator's writes do not cause rfe-creator to review
  the Initiative again.

## 4. Jira REST calls and JQL

Every call goes through `jira_utils.api_call` and uses REST API **v3**:
`{JIRA_SERVER}/rest/api/3{path}` (`scripts/jira_utils.py:54-57`).

- **Authentication:** HTTP Basic with `JIRA_USER:JIRA_TOKEN`
  (`jira_utils.py:33-52`).
- **TLS:** the system default context, plus the `certifi` bundle when
  `certifi` is installed (`jira_utils.py:22-28`). An emulator served with
  the internal CA needs that CA in the system trust store or in
  `SSL_CERT_FILE`.
- **Retries:** 429, 502, 503, 504 and URL errors are retried 3 times
  (`jira_utils.py:60-88`).

| Method | Endpoint | Used by | Code |
| --- | --- | --- | --- |
| GET | `/rest/api/3/myself` | auth preflight before searches | `jira_utils.py:110-150` |
| GET | `/rest/api/3/search/jql?jql=…&maxResults=100&fields=key,description,labels,issuetype[&nextPageToken=…]` | `snapshot_fetch.py` (the auto-fix JQL mode) | `snapshot_fetch.py:251-290` |
| GET | `/rest/api/3/search/jql?jql=…&maxResults=100&fields=key[&nextPageToken]` | `jql_query.py` | `jql_query.py:45-81` |
| GET | `/rest/api/3/search/jql?…&maxResults=50` | split recovery | `jira_utils.py:152-166` |
| GET | `/rest/api/3/issue/{key}?fields=summary,description,priority,labels,status,issuetype,project,parent` | `fetch_issue.py --fetch-all --type initiative` (`parent` is added because of the alignment condition) | `fetch_issue.py:79-112,272` |
| GET | `/rest/api/3/issue/{key}?fields=description,status,project,issuetype` | the conflict and binding check before an update | `submit.py:1903-1923`; `jira_utils.py:857` |
| GET | `/rest/api/3/issue/{key}/comment?startAt=…` | not for Initiatives (`companions.comments: false`) | `jira_utils.py:169-181` |
| GET | `/rest/api/3/issue/{key}?fields=issuelinks,status,components,labels,parent,reporter` | split parent check | `split_submit.py:504-510` |
| POST | `/rest/api/3/issue` (`project.key`, `issuetype.name=Initiative`, `summary`, ADF `description`, `priority.name`, `labels`, optional `components`, `parent.key`, `reporter.accountId`) | create (new or split child) | `jira_utils.py:190-234` |
| PUT | `/rest/api/3/issue/{key}` `{"fields":{"summary","description"}}` | update | `jira_utils.py:237-246` |
| PUT | `/rest/api/3/issue/{key}` `{"update":{"labels":[{"add"…},{"remove"…}]}}` | add, remove or swap labels | `jira_utils.py:249-268` |
| POST | `/rest/api/3/issue/{key}/comment` `{"body": ADF}` | comments | `jira_utils.py:184-187` |
| GET, POST | `/rest/api/3/issue/{key}/transitions` | Approved; split close with `resolution: Obsolete` | `jira_utils.py:281-315` |
| POST | `/rest/api/3/issueLink` (`Work item split`) | splits | `jira_utils.py:271-278` |
| GET | `/rest/api/3/issue/{key}/changelog`; `/rest/api/2/issue/{key}?fields=description` (**v2**) | `bootstrap_snapshot.py` only, which builds the snapshot baseline. The auto-fix run does not call it. | `bootstrap_snapshot.py:240-260,395-400` |

### JQL

- **rfe-creator's own JQL.** rfe-creator builds no Initiative selection
  JQL. It only wraps the caller's query
  (`snapshot_fetch.py:591-595`; `jql_query.py:27-43`).
- **Production JQL.** The JQL in production is rfe-autofixer's, and it is
  **unverified**. Its expected shape is
  `project = RHAISTRAT AND issuetype = Initiative AND labels = initiative-autofix-opt-in`
  (`type.yaml:71,84`).

### What the emulator must provide

There are no custom fields and no required components.

- Project `RHAISTRAT` with issue type `Initiative`.
- The priorities `Blocker, Critical, Major, Normal, Minor, Undefined`. They
  are sent by name (`type.yaml:90-92`).
- The `statusCategory` field (for `!= Done`), `/search/jql` with
  `nextPageToken` and `isLast`, ADF descriptions on v3, and
  `/rest/api/3/myself`.
- For the alignment dimension: a RHAISTRAT Outcome-type parent issue, set
  as the Initiative's `parent` (the emulator import spells it `epic_link`,
  `tests/conftest.py:226-247`). The parent's issue type name is not checked
  (only the key prefix is), so the Outcome issue type is **unverified**.
- For splits: the `Work item split` link type (added by the rfe-creator
  test fixture, `tests/conftest.py:185-197`), plus a `Closed` transition
  that accepts `resolution: Obsolete`.
- For `--auto-approve`: an `Approved` transition, which the rfe-creator
  fixture adds to the RHAISTRAT workflow (`tests/conftest.py:202-215`).
  Without it, submit only logs a warning.
- The opt-in label `initiative-autofix-opt-in` on the Initiatives meant for
  M5, if the run is JQL-driven and mirrors production.

## 5. Running the Initiative flow headless

### Single Initiative

```bash
# Review and fix only (reads Jira; writes only artifacts/ and tmp/)
claude -p "/rfe-auto-fix --type initiative --headless RHAISTRAT-123"
# Then publish labels, comments and revisions (the production-style write; see below)
python3 scripts/submit.py --type initiative --auto-approve      # or --hold-interrupted
```

Or end to end in a single command:

```bash
claude -p "/rfe-speedrun --type initiative --headless RHAISTRAT-123"
```

`--type` is optional here because a `RHAISTRAT-` key resolves by id
grammar.

- **Speedrun Mode B.** Given a Jira key, the speedrun skips create and runs
  auto-fix, then submit
  (`.claude/skills/rfe-speedrun/SKILL.md:56-60,174,230`).
- **Submit flags in the speedrun.** Its submit step is `/rfe-submit
  --headless`, which runs `scripts/submit.py --type initiative
  --hold-interrupted` (`.claude/skills/rfe-submit/SKILL.md:55-64`).
  `--auto-approve` is reserved for "the production job that calls the script
  directly" (`rfe-submit/SKILL.md:64`).

### Batch

```bash
claude -p "/rfe-auto-fix --type initiative --headless --jql 'project = RHAISTRAT AND issuetype = Initiative AND labels = initiative-autofix-opt-in' [--limit N] [--batch-size N] [--data-dir <prev-results>] [--reprocess]"
python3 scripts/submit.py --type initiative --auto-approve [--generate-report --report-timestamp TS]
```

- `rfe-auto-fix` takes several explicit ids or `--jql`
  (`rfe-auto-fix/SKILL.md:24-28`).
- `rfe-speedrun --input batch.yaml` creates **new** Initiatives from YAML.
  That is not the M5 shape.

### Production entrypoint

- Production is rfe-autofixer, a GitLab job: auto-fix with JQL, then
  `submit.py --auto-approve`. It lives outside this repository and is
  **unverified**.
- The Fullsend harness under `.fullsend/rfe-creator/` is **read-only**:
  - its Jira endpoint `redhat.atlassian.net` is `access: read-only`
    (`.fullsend/rfe-creator/jira-profile.yaml`);
  - the prompt forbids `submit.py` without `--dry-run`
    (`.fullsend/rfe-creator/prompt.md:125-127`);
  - its post script only copies `artifacts/` and `tmp/` back
    (`post-rfe-creator.sh`).

  **It cannot label Initiatives**, so M5 cannot use it as shipped.

### Breadboard today

- `bb:var/demos/end-to-end/workflows/run-rfe.yaml:15-27` runs
  `github.local/{{org}}/rfe-creator@main:rfe.speedrun` and then `rfe.submit`
  through `run-skill.yaml`. `run-skill.yaml` posts a dashboard `agent_job`
  with `fqn` and `issue` (`run-skill.yaml:31-53`).
- The workflow gates on `rfe-creator-autofix-rubric-pass` through
  `/rest/api/2` (`run-rfe.yaml:31-48`). That is the **RFE** label. It also
  adds `strat-creator-3.6`. An Initiative needs its own gate on
  `initiative-autofix-rubric-pass`.
- How the pipeline-agent entrypoint turns `--fqn` and `--issue` into the
  slash-command text, including whether `--headless` is appended, is
  **unverified**. The orchestrator also accepts a raw `prompt` argument,
  which replaces the fqn (`bb:src/dashboard/k8s_orchestrator.py:290-300`).
  A Markov step can therefore send
  `/rfe-auto-fix --type initiative --headless …` explicitly.
- `run-rfe.yaml` runs speedrun and then a second submit. For Initiatives the
  second submit repeats the speedrun's submit.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `JIRA_SERVER`, `JIRA_USER`, `JIRA_TOKEN` | Required for every Jira call (`jira_utils.py:91-97`; `AGENTS.md:111-117`). |
| `RFE_CREATOR_ENABLE_CONTEXT_HOOK=1` | Turns on the SessionStart and Stop hooks that keep a headless orchestrator in its loop (`README.md:62`). |
| `RFE_SKIP_BOOTSTRAP=1` | Skips cloning assess-rfe when it is already vendored (`bootstrap.sh:212-215`). |
| `ASSESS_RFE_REPO`, `ASSESS_RFE_REF` | Point the bootstrap at a local or mirrored assess-rfe, for example on github.local (`bootstrap.sh:231-270`). |
| `RFE_CREATOR_HEADLESS` | Exported by `pipeline_state.py init --headless` (`pipeline_state.py:788-810`). |
| `RFE_CREATOR_BINDING_INITIATIVE_*` | The binding override. |
| `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` | Set to at least the wave size. The Fullsend harness uses 20 (`.fullsend/rfe-creator/rfe-creator.yaml` env). |
| `CLAUDE_CODE_SUBAGENT_MODEL` | Subagent model. The harness pins `claude-opus-4-6` (`.fullsend/rfe-creator/rfe-creator.yaml` env). |
| Vertex credentials | Model access, as for any Claude Code run. |

### Dry run

- `scripts/submit.py --dry-run` prints the plan and every "Would …" line
  and makes no POST or PUT. Reads still happen, except the conflict check,
  which is skipped under dry run (`submit.py:1065,1903`).
- `/rfe-speedrun --dry-run` passes it through to submit
  (`rfe-speedrun/SKILL.md:27,230-233`).
- `/rfe-auto-fix` has no `--dry-run` flag and needs none, because it never
  writes to Jira.
- Headless permissions: a checkout's `.claude/settings.json` allowlists
  `python3 scripts/submit.py *`. A non-checkout working directory needs that
  permissions block copied in (`README.md:62`).

## 6. Dependence on Claude Code version, plugins or Fullsend

- **Claude Code version.** No version check or pin was found in
  rfe-creator (no `check_claude_runtime` equivalent). Two places say the
  code assumes a native build ≥ **2.1.117**:
  - `scripts/list_overlays.py:7`;
  - `scripts/check_review_progress.py:274`.

  The pipelines are written against Claude Code's Agent tool, background
  subagents, `${CLAUDE_SKILL_DIR}` substitution, and the SessionStart/Stop
  hooks (`README.md:62-64`). Whether they work on 2.1.296 or 2.1.318 is
  **unverified**.
- **Plugins.** None are required when running from a checkout. The
  marketplace plugin `rfe-creator@opendatahub-skills` is an alternative: its
  `bootstrap.sh --layout` links `scripts/` and `types/` into the working
  directory (`README.md:62`). The assess-rfe plugin is **vendored by
  bootstrap** from GitHub (needs network or a mirror), together with the
  `initiative-scorer` agent. Architecture context also comes from GitHub,
  but it is optional.
- **MCP.** The Atlassian MCP is only a fallback for the fetch, and it is
  hard-wired to `redhat.atlassian.net` (`fetch-agent.md:12-13`). The emulator
  run must not reach it. REST `fetch_issue.py` is the primary path.
- **Fullsend.** Not required. `.fullsend/rfe-creator/` is an optional,
  read-only sandbox harness.

## 7. Conflicts with strat-creator PR #100's assumptions

1. **Needs-attention label name. This is a mismatch.**
   - rfe-creator's label is `initiative-needs-attention`
     (`type.yaml:68`). The test plan's D2 row and this brief call it
     `initiative-autofix-needs-attention`, which does not exist
     (`bb:.ledger/plans/initiative-strategy-test-plan.md:467`).
   - strat-creator PR #100's intake **excludes neither name**:
     `excluded_labels` holds only `strat-creator-processing`
     (`strat:config/initiative-settings.yaml:12-13`). The JQL builder only
     adds what the settings list (`strat:scripts/jira_utils.py:221-266`).
2. **Rubric-pass and needs-attention can coexist.** The intake therefore
   picks up rfe-creator-flagged Initiatives:
   - rfe-creator adds `initiative-autofix-rubric-pass` whenever the review
     says `submit`, even with `needs_attention: true` (classification
     misfile, weak alignment, feasibility concern) (`submit.py:1672-1675`;
     `review-rules.md:13-23`).
   - strat-creator gates only on rubric-pass, so it will select
     Initiatives that rfe-creator flagged for a human. Either D2's
     expectation or strat-creator's `excluded_labels` has to change. This is
     a decision for the user or upstream.
3. **A stale rubric-pass label survives a failing re-review.** The label is
   removed only on reject or an interrupted-revision hold
   (`submit.py:1850-1861,411-417`). If an Initiative's description changes
   and its re-review says `revise` or `split`, the label stays and
   strat-creator still selects it. This is an edge case for M5 and D5, if
   they edit the description between runs.
4. **"Rubric-pass implies opt-in" is not enforced by rfe-creator.**
   - The comment at `strat:config/initiative-settings.yaml:10-11` assumes
     that rfe-creator reviews only opted-in Initiatives. In rfe-creator that
     holds only when the caller's JQL includes `initiative-autofix-opt-in`
     (`type.yaml:71`).
   - An explicit-id run, or the speedrun Mode B, reviews and labels any
     Initiative.
   - Split children get `initiative-autofix-rubric-pass` without the
     opt-in label (`split_submit.py:839-840`).
5. **Description ownership is consistent.** rfe-creator owns and rewrites
   the summary and description on auto-revision (`submit.py:2335`), and
   strat-creator never writes either.
   - **Timing risk:** if rfe-creator revises an Initiative after
     strat-creator has written a strategy, the Business Need that
     strat-creator captured is stale. strat-creator's freshness handling
     belongs to its own inventory.
   - **No clash on the conflict check:** rfe-creator's check compares only
     the description, which strat-creator never writes.
6. **Project and issue type agree.** Both use `RHAISTRAT` and `Initiative`.
   - RHAISTRAT also holds Features. rfe-creator's id grammar maps **every**
     `RHAISTRAT-` key to `initiative`. An explicit-id run on a Feature key
     resolves to `initiative`, and `submit.py`'s binding check skips the
     write (`submit.py:217-280`).
7. **The removed-context marker agrees.** The texts are the same. The one
   open point is the italic `*[Initiative Creator]*` in ADF (§3,
   **unverified** on strat-creator's side).
8. **The Approved transition is uncertain.**
   - rfe-creator's `--auto-approve` moves an Initiative to `Approved` when
     the emulator's RHAISTRAT workflow offers it. strat-creator excludes
     only `Closed` and `Resolved`, so an Approved Initiative is still
     selected.
   - Whether the Breadboard emulator's RHAISTRAT workflow has an Approved
     status is **unverified**. Without one, submit logs a warning and
     carries on.
9. **Breadboard's existing gate is the RFE gate.** `run-rfe.yaml` checks
   `rfe-creator-autofix-rubric-pass`. M5 needs an Initiative variant that
   checks `initiative-autofix-rubric-pass`, through REST v2 or v3.
