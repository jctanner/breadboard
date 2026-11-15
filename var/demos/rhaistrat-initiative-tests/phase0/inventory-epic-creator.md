# Phase 0 inventory: epic-creator, main vs PR #40

Read-only inventory for plan step 0.2 and rows M6a–M7b of
`.ledger/plans/initiative-strategy-test-plan.md`. I found everything below by
reading code. Nothing was executed, no tests were run, and no network was used.

| Label | Checkout | SHA |
| --- | --- | --- |
| `main:` | `checkouts.tmp/fullsend-ai/worktrees/epic-creator-main` | `79b711d` |
| `pr40:` | `checkouts.tmp/fullsend-ai/worktrees/epic-creator-pr-40` | `424bffd` (merge of main into PR #40) |
| `e2e:` | `var/demos/end-to-end/workflows/` (Breadboard) | working tree |

`.claude/skills` and `.agents/skills` are symlinks to `skills/` in both
checkouts, so there is one skill tree per version.

---

## Headline findings

1. **PR #40's Initiative workload binds to `RHOAIENG`, not `RHAISTRAT`.**
   `pr40:workloads/rhai-initiative.yaml:5-7` has `project: RHOAIENG`,
   `issue_type: Initiative` and `id_pattern: '^RHOAIENG-\d+$'`. PR #40's own
   tests treat an `RHAISTRAT-…` Initiative key as invalid
   (`pr40:tests/test_workload_intake.py:63`). The docs say the same
   (`pr40:docs/workload-pipeline.md:5-6`, `docs/workload-submission.md:4-5`).
   A strat-creator PR #100 Initiative strategy is an RHAISTRAT Initiative, and
   the typed path rejects it:
   - with `--workload rhai-initiative`, the error is
     `Unknown or ambiguous tracker binding ('RHAISTRAT', 'Initiative')`
     (`pr40:scripts/workload.py:247-251`);
   - with `--workload rhaistrat-strategy`, the binding is `(RHAISTRAT, Feature)`,
     so an RHAISTRAT Initiative is also rejected.

   The M7a/M7b expectation that PR #40 selects and decomposes RHAISTRAT
   Initiatives does not hold for the typed path unless the descriptor changes.
2. **Neither version filters by issue type in the legacy (untyped) path.** On
   main, and on PR #40 without `--workload`:
   - discovery is whatever JQL the caller passes;
   - `fetch-one` checks no type or labels;
   - the attachment regex `^RHAISTRAT-\d+-strategy\.md$` matches an RHAISTRAT
     Initiative's `{key}-strategy.md`;
   - `submit.py` parents Epics on whatever key it is given.

   So main does not select an Initiative on its own. It will process one if the
   caller's JQL or explicit IDs include it. This is the only path in either
   version that turns an RHAISTRAT Initiative into Epics.
3. **Discovery JQL is not in either repo.** Both versions take caller-supplied
   `--jql` (`main:skills/epic-decompose/SKILL.md:31-35`;
   `pr40:docs/workload-intake.md:12-15,32-34`). The production Feature query,
   including Target Version, lives in a CI job outside the repo (unverified).
   No code reads `customfield_10855` or any other custom field.
4. **The Breadboard e2e demo bypasses intake, review and component
   validation.**
   - It runs the skill on one explicit ID, with no `--jql` (`e2e:run-epic-decompose.yaml:17-22`).
   - It writes a synthetic passing decomp-review (`:56-74`).
   - It runs the untyped `submit.py`.
   - It `touch`es an empty `.context/rhai-components.txt` (`:76-79`).

   The comment says the empty file "skips validation". It does not.
   `_load_valid_components` returns an empty set, not `None`, so every Epic
   gets no component and the label `epic-creator-needs-component`
   (`main:scripts/submit.py:82-108,214-237`). On the PR #40 typed path, an
   empty cache is a hard error (`pr40:scripts/workload.py:52-62`).
5. **The emulator must match Jira Cloud's enhanced search exactly.**
   `search_issues_page` uses `GET /rest/api/3/search/jql` and requires:
   - a boolean `isLast`;
   - a `nextPageToken` exactly when `isLast` is false.

   Otherwise it fails with "inconclusive pagination"
   (`main:scripts/jira_utils.py:158-180`). PR #40 typed submission also uses
   `POST /rest/api/3/search/jql` with `isLast is True`
   (`pr40:scripts/workload_submit.py:189-197`). Whether the Jira emulator
   behaves this way is unverified.

---

## 1. Entry points and discovery

### 1.1 How a run is started

| Entry point | main | PR #40 |
| --- | --- | --- |
| Skill | `/epic-decompose` (`main:skills/epic-decompose/SKILL.md:1-129`). Args: `--jql`, `--limit`, `--batch-size`, `--data-dir`, `--headless`, `--announce-complete`, `--reprocess` (parsed by the skill text only; no script implements it), `--skip-if-has-epics`, and explicit IDs (`:18-21`) | Same skill, plus `--workload <id>` and the alias `--skip-if-processed` (`pr40:skills/epic-decompose/SKILL.md:18-22`). With no `--workload`, it stays on the legacy RHAISTRAT path (`:21`) |
| Init | `pipeline_state.py init` (`main:scripts/pipeline_state.py:377-402`) | `init [--workload ID]`. It binds `workload_id`, `version`, `digest`, `planning_digest`, `workload_explicit` and `source_bindings` into state. The default binding is `rhaistrat-strategy`, with `workload_explicit=false` (`pr40:scripts/pipeline_state.py:443-470`) |
| Phase machine | `BATCH_START → FETCH → DECOMPOSE → REVIEW_DECOMP → REVISE_DECOMP → RE_REVIEW_CHECK/RE_REVIEW/REVISE_CHECK/RE_REVISE → BATCH_DONE → ERROR_COLLECT → REPORT → DONE` (`main:scripts/pipeline_state.py:54-124`). Submission is not a phase | Same phases. Each agent phase now validates IDs, inputs and outputs per source. Invalid sources go to `tmp/pipeline-status/` and the rest of the batch continues (`pr40:scripts/pipeline_state.py:176-205,257-263,605`; `scripts/pipeline_workload.py:110-132`). Submission is still not a phase (`pr40:docs/workload-submission.md:7-8`) |
| Submission | `python3 scripts/submit.py [--dry-run] [--artifacts-dir D] RHAISTRAT-ID… \| --all`. Host-side and manual (`main:scripts/submit.py:13-15,656-745`) | Same, plus `--workload ID`. With `--workload`, it runs `workload_submit.run_submission` (`pr40:scripts/submit.py:679-681`; `scripts/workload_submit.py:311-344`). Without it, an artifact that carries `workload_id` is refused (`pr40:scripts/submit.py:719-725`) |
| Cleanup | `scripts/cleanup_epics.py` (legacy only; see §5) | Unchanged. The docs say not to use it for typed submissions (`pr40:docs/workload-submission.md:223-224`) |
| Fullsend harness | `.fullsend/epic-creator/epic-creator.yaml`:<br>• model `claude-opus-4-6`;<br>• pinned sandbox image digest and policy sha;<br>• pre-script runs `fetch-architecture-context.sh` and `fetch_components.py`;<br>• the sandbox gets `EPIC_SKIP_BOOTSTRAP=1` and `EPIC_SKIP_COMPONENT_FETCH=1`.<br>`FULLSEND_TASK` carries the slash command (`main:.fullsend/epic-creator/epic-creator.yaml:1-56`; `pre-epic-creator.sh:1-12`; `prompt.md:12-45`). Eval variant: `epic-creator-eval.yaml` | Harness YAML is identical. The eval variant was removed from `config.yaml`. The prompt dropped the "DONE + validation feedback" branch (`pr40:.fullsend/epic-creator/prompt.md:23-35`). The pre-script still runs `fetch_components.py` with no `--workload`. That is harmless here: both descriptors use the same `RHAI` project and `.context/rhai-components.txt` |
| OpenShell egress | The Jira profile allows only `redhat.atlassian.net:443`, read-only (`main:.fullsend/epic-creator/jira-profile.yaml:11-16`). The sandbox prompt forbids POST/PUT/DELETE and `submit.py` (`prompt.md:44-45,97-99`) | Same. A Fullsend run against the local emulator needs a changed profile (unverified) |
| CI | `.github/workflows/fullsend.yaml` is the generic Fullsend dispatch shim (`uses: …reusable-dispatch.yml@main`, `:47`). `tests.yml` runs pytest. No epic-decompose schedule or JQL is in the repo | Same shim (`:48`), with a bot-comment guard added. No discovery job |
| Breadboard e2e | `run-skill` with `skill_fqn: github.local/{{org}}/epic-creator@main:epic-decompose` and `skill_issue: {{strat_issue}}`. This is explicit-ID mode (`e2e:run-epic-decompose.yaml:17-22`; `e2e:run-skill.yaml:31-47`). The dashboard turns `issue` into `--issue <key>` for the agent job (`src/dashboard/k8s_orchestrator.py:300`). The exact skill argv is unverified | n/a (the demo pins `@main`) |

### 1.2 Discovery entrypoint and JQL

The discovery entrypoint in both versions is
`python3 scripts/fetch_strategy.py fetch "<JQL>" --ids-file tmp/pipeline-all-ids.txt [--limit N] [--skip-if-has-epics]`.
PR #40 adds `[--workload ID]` and accepts `--skip-if-processed`.

- main: `main:scripts/fetch_strategy.py:145-222`.
- PR #40: `pr40:scripts/fetch_strategy.py:210-331`.

In both versions the JQL is passed through as-is to
`GET /rest/api/3/search/jql?jql=…&maxResults≤50&fields=…[&nextPageToken]`
(`main:scripts/fetch_strategy.py:123-142`; `pr40:scripts/fetch_strategy.py:188-207`).

**main, the production Feature query (reconstructed and unverified; not in the
repo).** The criteria come from `main:docs/human-review-guide.md:51-60`:

```text
project = RHAISTRAT AND issuetype = Feature
  AND labels = strat-creator-rubric-pass AND labels = strat-creator-human-sign-off
  AND "Target Version" in (<3.6 EA/GA values>)        -- field id unverified; the plan says customfield_10855
```

It is used with `--skip-if-has-epics`. After JQL, main applies no filter except
the optional existing-Epic skip:
- an `Incorporates` link to an Epic (`main:scripts/jira_utils.py:191-233`); or
- `key = K OR (parent = K AND issuetype = Epic)` (`:234-243`).

**PR #40, the Initiative query (documented example,
`pr40:docs/workload-intake.md:24-26`):**

```text
project = RHOAIENG AND issuetype = Initiative
  AND labels = strat-creator-rubric-pass AND labels = strat-creator-human-sign-off
  AND labels != epic-creator-auto-decomposed
```

It is run with `--workload rhai-initiative --skip-if-processed`. It
deliberately has no Target Version condition (`:32-34`). PR #40's Feature path
is the same caller-supplied legacy query as main (`:12-15`).

### 1.3 What each version selects

| Question | main | PR #40 |
| --- | --- | --- |
| Selects an Initiative on its own? | No. Code has no type filter and no default JQL. An Initiative is selected only if the caller's JQL or explicit IDs include it. If they do, it is processed like a Feature | **Typed:** only `RHOAIENG` Initiatives (`pr40:workloads/rhai-initiative.yaml:4-16`). **Legacy (no `--workload`):** the same as main |
| Selects Features? | Yes, through caller JQL (the `RHAISTRAT-\d+` key schema, `main:scripts/artifact_utils.py` strat-task `strat_id` pattern) | `rhaistrat-strategy` binds `(RHAISTRAT, Feature)` (`pr40:workloads/rhaistrat-strategy.yaml:4-7`), or the legacy path |
| Both in one run? | Yes, if the JQL returns both. Nothing tells them apart | **Not with `--workload`.** `resolve_issue` resolves each issue's binding and rejects any that conflicts with the selected workload (`pr40:scripts/workload.py:240-256`). The issue is recorded `invalid` and skipped (`pr40:scripts/fetch_strategy.py:250-257`). One workload per run, so Features and Initiatives need two runs. Without `--workload`, both are handled, untyped |
| What makes a strategy "approved" | Only the caller's JQL (by convention, both strat-creator labels plus Target Version). Code checks no labels | Typed: **both** `strat-creator-rubric-pass` and `strat-creator-human-sign-off` must be on the issue (`pr40:scripts/workload.py:177-182`). This is checked at fetch time (`fetch_strategy.py:80-83`), at pipeline-stage time (`pipeline_workload.py:73-75`) and again at submit time (`workload_submit.py:157-160`). No review verdict or sign-off field is read beyond labels |
| "Processed" skip | `--skip-if-has-epics`: child Epics or an `Incorporates`→Epic link | Typed Initiative: `skip_policy: processed-label`, so the source is skipped only if it has `epic-creator-auto-decomposed`. Hand-made child Epics do **not** cause a skip (`pr40:workloads/rhai-initiative.yaml:13-14`; `fetch_strategy.py:259-276`; `docs/workload-intake.md:51-54`). Typed Feature: `child-epics`, the same check as main |

---

## 2. How a strategy is read

| Aspect | main | PR #40 (typed) | PR #40 (legacy) |
| --- | --- | --- | --- |
| Fields fetched | `summary, description, labels, issuelinks, status, priority, attachment` (`main:scripts/fetch_strategy.py:24-27,126`) | The same, plus `project, issuetype, updated` (`pr40:scripts/fetch_strategy.py:28-31,191`) | Same as PR #40 typed |
| Body source | Description (ADF→markdown) by default. A matching attachment replaces it (`main:scripts/fetch_strategy.py:60-85`) | Attachment only for Initiatives (`description_fallback: false`). A missing attachment means the source is skipped. A failed download, empty body or bad frontmatter means it is rejected. The description is never used (`pr40:scripts/fetch_strategy.py:97-136`). Features use `description_fallback: true` | As main |
| Attachment name | Regex `^RHAISTRAT-\d+-strategy\.md$`. It matches **any** RHAISTRAT key, not only the issue's own (the `key` argument is unused) (`main:scripts/fetch_strategy.py:30-47`) | Exact `{key}-strategy.md` for the issue's own key (`pr40:scripts/fetch_strategy.py:44-49`) | As main (`:46-47`) |
| Newest wins | `max` of the raw `created` string (lexical) (`main:…:45-47`) | `max` of the parsed ISO timestamp, timezone required, `+hhmm` normalised. A bad timestamp means the source is rejected (`pr40:…:52-64`). Also requires the attachment's `id`, `content` and `created` (`:107-108`) | Lexical, as main |
| Download | `GET <attachment.content URL>` directly, Basic auth, ≤1 MB. It must be **HTTPS** and its **host must equal `JIRA_SERVER`'s host** (`main:scripts/jira_utils.py:254-303`). Decoded with `errors="replace"` | Same function. Decoded with `errors="strict"` (`pr40:…:115`) | As main |
| Attachment frontmatter | Not parsed. The whole attachment, frontmatter included, becomes the body of `artifacts/strat-tasks/{key}.md` | Strict parse (`pr40:scripts/artifact_utils.py:488-509`). If any of `strat_id`, `jira_key` or `source_initiative` is present it must equal the key. If `type` is present it must equal `initiative-strategy` (Features: `rfe-strategy`). If any `workload_*` field is present it must match the descriptor (`pr40:scripts/workload.py:184-193`). The body must not be empty. The attachment's frontmatter block stays inside the written body | n/a |
| Provenance stamped | `strat_id, title, status, priority, labels, links[, attachment_source]` | Adds `workload_id/version/digest, planning_digest, source_key/project/issue_type, source_revision (=updated), attachment_id, attachment_created` (`pr40:scripts/fetch_strategy.py:163-175`) | As main |
| Section parsing | None in code. The LLM decompose prompt extracts: Affected Components, Impacted Teams, HLRs (P0–P2), Dependencies, Acceptance Criteria, NFRs. A non-empty **Staff Engineer Input** section takes precedence over the Technical Approach (`main:skills/epic-decompose/prompts/decompose-agent.md:38-57`). There is no rule for an "SME Input" section | Same rules, moved to `pr40:workloads/policies/rhai/v1/decompose.md:28-48`. Still prompt-only. No SME rule | As PR #40 typed |
| Re-check at submit | No. Submit uses local artifacts only | The live attachment `id` and `created` must still equal the fetched values. Otherwise: "approved strategy attachment changed; fetch and review again" (`pr40:scripts/workload_submit.py:157-172`) | No |

---

## 3. Review gate

| Aspect | main | PR #40 |
| --- | --- | --- |
| Review step | Yes, LLM `REVIEW_DECOMP`, then one unconditional `REVISE_DECOMP`, then re-review and revise loops up to a cap (`main:scripts/pipeline_state.py:80-110,232-311`) | Same phases. Criteria and thresholds come from the descriptor `review_gate`: 7 criteria × 2 points, `pass_score: 10`, `zero_fails: true` (`pr40:workloads/rhai-initiative.yaml:38-49`) |
| Reads | `artifacts/strat-tasks/{ID}.md`, `epic-tasks/{ID}-decomposition.md`, `{ID}-E*.md`, `-ai-signals.md` sidecars, `BRANCH` files (`main:skills/epic-decompose/prompts/review-agent.md:6-19`) | Same, plus `POLICY_FILE=workloads/policies/rhai/v1/review.md` |
| Writes | `artifacts/epic-reviews/{ID}-decomp-review.md` with `strat_id, score, pass, recommendation(accept\|revise), issues[], error` (`main:scripts/artifact_utils.py:227-256`) | Also `criterion_scores` (an ordered list), all provenance fields, and issues as `{severity, criterion, description}`. Typed reviews are checked: the score must equal the sum, `pass` must equal the gate result, `recommendation` must agree, and critical or major issues require a 0 on that criterion (`pr40:scripts/workload.py:71-93`; `artifact_utils.py:357-379`) |
| Gate at submit | `pass: true` in the review file and nothing else (`main:scripts/submit.py:163-178,710-716`) | Typed: full revalidation, plus `review["pass"]` (`pr40:scripts/workload_submit.py:39-44`). Legacy: as main |
| E2E bypass | `e2e:run-epic-decompose.yaml:56-74` writes `strat_id, score: 100, pass: true, recommendation: accept, issues: []` if no review exists. `score: 100` exceeds the real maximum of 14, but legacy validation does not check it | That synthetic file would **fail** typed submission: no `criterion_scores` or provenance, and a score outside the gate. A synthetic approval on the typed path would need every provenance field and digest copied from the strat-task, plus consistent `criterion_scores` |

---

## 4. Components, repo mapping and required Jira state

| Aspect | main | PR #40 |
| --- | --- | --- |
| Component source | `GET /rest/api/3/project/RHAI/components` → `.context/rhai-components.txt` (relative to the working directory). Skipped if `EPIC_SKIP_COMPONENT_FETCH` is set (`main:scripts/fetch_components.py:21-71`) | Same project and file. With `--workload`, the path is resolved relative to the **repo root** (`pr40:scripts/workload.py:47-50`; `fetch_components.py:46-57`) |
| Decompose-time constraint | Prompt: you MUST use a name from the list (`main:…/decompose-agent.md:61`) | The typed schema enumerates the canonical names. `frontmatter.py set` rejects unknown names (`pr40:scripts/artifact_utils.py:459-461`) |
| Submit-time validation | File missing: the raw value passes through. Unknown or empty list: no component, and label `epic-creator-needs-component` (`main:scripts/submit.py:82-108,210-237`) | Typed: a missing or empty cache, or any unknown component (branches included), is a hard error before any write (`pr40:scripts/workload_submit.py:89-91`). Legacy: as main |
| Epic↔repo mapping | **None.** No label, custom field or component→repo table in either version. The only repo-related values are `implementation_type` labels (`epic-creator-impl-repo-onboarding`, …) and the `repo_access` AI signal. Downstream codegen chooses the repo itself (unverified; the e2e uses `codegen_target_repo` in `e2e/vars.yaml`) | None |
| Custom fields | None are read or written. There is no Target Version or `customfield_*` in code | None |

**Jira state a run needs (both versions, unless noted):**

- Projects `RHAISTRAT` (sources) and `RHAI` (Epics). The PR #40 typed
  Initiative path also needs `RHOAIENG`.
- Issue types:
  - `Feature` and/or `Initiative` on the source project;
  - `Epic` on `RHAI`.
- The Jira hierarchy must accept `parent = <Feature|Initiative>` for an `RHAI`
  Epic, across projects (emulator behaviour unverified).
- Priorities `Critical`, `Major` and `Minor` must exist
  (`main:scripts/submit.py:64-68`).
- `RHAI` components, seeded by `e2e:seed-jira-components.yaml` through
  `POST /rest/api/2/component` from `e2e/vars.yaml:30+`. A real run must then
  run `fetch_components.py` and not use the demo's empty file.
- Link type `Blocks`.
- For `cleanup_epics.py` only: a `Closed` transition and resolution
  `Obsolete`.
- Source labels:
  - main: whatever the JQL filters on;
  - PR #40 typed: both strat-creator labels;
  - not yet `epic-creator-auto-decomposed`.
- The source must have `updated` set (PR #40 typed requires it).
- A `{key}-strategy.md` attachment:
  - PR #40 typed: mandatory for Initiatives;
  - its `content` URL must be HTTPS on the same host as `JIRA_SERVER`.
- An assignee on the source is optional; it is copied to the Epics.
- `GET /myself` must return `accountId` and `active: true`
  (`main:scripts/jira_utils.py:145-155`).
- `JIRA_SERVER` must be `https://` (`:112-121`). TLS trust for the emulator CA
  is not handled; the e2e monkeypatches `ssl` (`e2e:run-epic-decompose.yaml:86-89`).

---

## 5. Epic writes

All calls go to `/rest/api/3` (`main:scripts/jira_utils.py:74-77`). Descriptions
are ADF built by `markdown_to_adf`.

### 5.1 main and PR #40 legacy `submit.py`

The order is in `main:scripts/submit.py:565-653`. PR #40 has the same code,
with line numbers shifted by about +4.

1. `GET /myself`.
2. Only if no epic has a `jira_key` yet:
   - `GET /issue/{src}?fields=issuelinks`;
   - for each `Incorporates` link without a type, `GET /issue/{linked}?fields=issuetype`;
   - `GET /search/jql?jql=key = {src} OR (parent = {src} AND issuetype = Epic)&maxResults=2&fields=key`.

   If the source already has Epics, submission is blocked.
3. `GET /issue/{src}?fields=assignee`.
4. For each epic, in order: `POST /issue` with:
   - `project.key=RHAI`, `issuetype.name=Epic`;
   - `summary`, `description` (ADF), `priority.name`;
   - `labels`, `components[{name}]`;
   - `parent.key={src}`;
   - `assignee.accountId`.

   The returned key goes straight into the epic's frontmatter `jira_key`. On
   the first failure it stops (`:299-372`; `jira_utils.py:385-407`).
   - Epic labels:
     - `epic-creator-auto-created`;
     - `epic-creator-investigation` (Investigation epics only);
     - `epic-creator-impl-<type>`;
     - `epic-creator-ai-impl-<high|medium|low>`;
     - `epic-creator-needs-component` (when no valid component).
5. `POST /issueLink {type: Blocks, inwardIssue: blocker, outwardIssue: blocked}`
   for every dependency. Links are not checked first. The code assumes a
   duplicate link is harmless, but the emulator might store duplicates
   (unverified) (`:375-410`).
6. For each epic: `GET /issue/{epic}?fields=attachment`, then
   `DELETE /attachment/{id}` if the file already exists, then
   `POST /issue/{epic}/attachments` (multipart, `X-Atlassian-Token: no-check`)
   with `{epic}-frontmatter.yaml` (`:428-562`).
7. Branch plans: the same delete-and-replace with
   `{gateEpic}-branch-{x}-plan.md` on the gating Investigation epic
   (`:478-511`).
8. Only when every epic exists:
   `PUT /issue/{src} {update.labels:[{add: epic-creator-auto-decomposed}]}`
   (`:643-651`).

**Idempotency:** `jira_key` in the local frontmatter is the only marker. If the
artifacts are lost, Epics are duplicated, unless the existing-Epic guard in
step 2 catches it (that guard runs only when no key is recorded).

### 5.2 PR #40 typed (`submit.py --workload ID` → `workload_submit.py`)

**Preflight, before any network call** (`pr40:scripts/workload_submit.py:32-111`):
- provenance;
- the summary epic count;
- a passing review;
- branch identities;
- that gates are Investigations;
- that the DAG is acyclic;
- canonical components.

**Two labels added to every Epic:**
- `epic-creator-id-<sha256(workload, source, epic_id)>`;
- `epic-creator-plan-<sha256(fields, provenance, body, branches, policy)>`.

**Journal:** `artifacts/submissions/<workload>/<src>.json`, under an `flock`
(`:134-154`).

**Calls in `_execute`** (`:242-308`):

1. `GET /issue/{src}?fields=project,issuetype,labels,attachment,assignee,description`.
   This rechecks the binding, both approval labels, and that the attachment
   `id` and `created` are unchanged. A Feature with no attachment has its
   description compared instead (`:157-172`). Typed submission does **not**
   call `GET /myself` or the existing-Epic check.
2. For each epic, before any write:
   `POST /search/jql {jql: labels = "epic-creator-id-…", fields:[key], maxResults:2}`,
   then `GET /issue/{k}?fields=project,issuetype,labels,parent` to verify any
   match (`:189-217`). The search must return `isLast: true`.
3. For each epic: save intent to the journal, then `POST /issue` (same body as
   §5.1, from the descriptor, with `parent.key={src}`, sent once with no retry)
   (`:253-275`; `pr40:scripts/jira_utils.py:389-412`). A 4xx removes the
   intent. An unknown outcome blocks reruns until the issue shows up in search.
4. For each epic: `GET /issue/{e}?fields=labels,parent`, then
   `PUT /issue/{e}` to add missing labels and set `fields.parent` only if it is
   empty (`:278-291`).
5. Dependencies: `GET /issue/{blocker}?fields=issuelinks`, then
   `POST /issueLink {Blocks, inward: blocker, outward: dependent}` unless that
   issue already shows an `outwardIssue` equal to the dependent (`:220-228,292-293`).
   Whether that idempotency check matches how the emulator renders links is
   unverified.
6. Evidence attachments, never deleted:
   - `GET /issue/{e}?fields=attachment`, then `POST /issue/{e}/attachments`
     with `{e}-frontmatter-<sha>.yaml`;
   - `{gate}-branch-x-plan-<sha>.md`, sent once with no retry (`:231-239,295-302`).
7. `GET /issue/{src}?fields=labels`, then
   `PUT /issue/{src} {update.labels:[{add: epic-creator-auto-decomposed}]}`
   (`:304-307`).

**Policy:** both descriptors use `RHAI` / `Epic`, `parent.relation: parent`
(`relation: link` with `link_type` is also supported), and `Blocks`
(`pr40:workloads/*.yaml:17-28`). There is no Epic Link field, no
Initiative↔Epic issue link, and nothing is written to any custom field.

### 5.3 Cleanup (both versions, legacy)

`pr40:scripts/cleanup_epics.py` is the same as main:
- `GET /search/jql?jql=parent = {src} AND project = RHAI AND labels = epic-creator-auto-created&fields=summary,status&maxResults=100`;
- `GET /issue/{e}/transitions` and `POST /issue/{e}/transitions` (to `Closed`, resolution `Obsolete`);
- `PUT /issue/{e} {fields.parent: null}`;
- `PUT /issue/{src} {update.labels:[{remove: epic-creator-auto-decomposed}]}`.

(`main:scripts/cleanup_epics.py:44-145`)

---

## 6. Every Jira REST call and JQL

### main

| Caller | Method | Path (`/rest/api/3` unless noted) | JQL or body |
| --- | --- | --- | --- |
| `fetch_strategy.py fetch` | GET | `/myself` | n/a |
| `fetch_strategy.py fetch` | GET | `/search/jql?jql=…&maxResults&fields&nextPageToken` | **caller JQL** |
| `--skip-if-has-epics`, `submit.py` | GET | `/issue/{linked}?fields=issuetype` | n/a |
| `--skip-if-has-epics`, `submit.py` | GET | `/search/jql` | `key = K OR (parent = K AND issuetype = Epic)`, `maxResults=2` |
| `fetch_strategy.py fetch-one` (FETCH phase) | GET | `/issue/{K}?fields=summary,description,labels,issuelinks,status,priority,attachment` | n/a |
| Attachment download | GET | `<attachment.content>` (absolute URL, same host) | n/a |
| `fetch_components.py` | GET | `/project/RHAI/components` | n/a |
| `submit.py` | GET | `/myself`; `/issue/{src}?fields=issuelinks`; `/issue/{src}?fields=assignee`; `/issue/{e}?fields=attachment` | n/a |
| `submit.py` | POST | `/issue`; `/issueLink`; `/issue/{e}/attachments` | Epic body (§5.1) |
| `submit.py` | DELETE | `/attachment/{id}` | n/a |
| `submit.py` | PUT | `/issue/{src}` | add the `epic-creator-auto-decomposed` label |
| `cleanup_epics.py` | GET | `/search/jql` | `parent = K AND project = RHAI AND labels = epic-creator-auto-created` |
| `cleanup_epics.py` | GET/POST | `/issue/{e}/transitions` | n/a |
| `cleanup_epics.py` | PUT | `/issue/{e}` (parent null); `/issue/{src}` (remove label) | n/a |
| e2e seed (Breadboard, not epic-creator) | POST | `/rest/api/2/component` | `{name, project: RHAI}` |

Defined in `jira_utils.py` but not called by the paths above: `get_comments`,
`add_comment`, `update_issue`, `transition_issue`.

### PR #40

| Caller | Method | Path | JQL or body |
| --- | --- | --- | --- |
| Every main call in the legacy path | | | Unchanged |
| `fetch_strategy.py fetch [--workload]` | GET | `/myself`; `/search/jql` | **caller JQL**. Fields add `project,issuetype,updated` |
| `--skip-if-processed` (`child-epics` policy) | GET | `/search/jql` | `key = K OR (parent = K AND issuetype = Epic)` |
| `--skip-if-processed` (`processed-label` policy) | n/a | No call; it reads labels from the search result | n/a |
| `fetch-one [--workload]` | GET | `/issue/{K}?fields=…,project,issuetype,updated` | n/a |
| `fetch_components.py [--workload]` | GET | `/project/{planning.components.project}/components` (`RHAI`) | n/a |
| `workload_submit` | GET | `/issue/{src}?fields=project,issuetype,labels,attachment,assignee,description` | n/a |
| `workload_submit` | **POST** | `/search/jql` (JSON body) | `labels = "epic-creator-id-<sha>"`, `maxResults: 2` |
| `workload_submit` | GET | `/issue/{e}?fields=project,issuetype,labels,parent`; `?fields=labels,parent`; `?fields=issuelinks`; `?fields=attachment`; `/issue/{src}?fields=labels` | n/a |
| `workload_submit` | POST | `/issue` (no retry); `/issueLink`; `/issue/{e}/attachments` (no retry) | §5.2 |
| `workload_submit` | PUT | `/issue/{e}` (labels and parent); `/issue/{src}` (add processed label) | n/a |
| Documented intake JQL | n/a | n/a | `project = RHOAIENG AND issuetype = Initiative AND labels = strat-creator-rubric-pass AND labels = strat-creator-human-sign-off AND labels != epic-creator-auto-decomposed` |

---

## 7. No-write and dry-run modes; running intake on its own

**Intake (discovery) writes nothing to Jira in either version.** It writes:
- `artifacts/strat-tasks/*.md`;
- the IDs file;
- on PR #40, `tmp/pipeline-status/*.json`.

It can run on its own with `python3 scripts/fetch_strategy.py fetch "<JQL>" --ids-file <f> [--skip-if-has-epics|--skip-if-processed] [--workload ID]`.
The IDs file then lists exactly what was selected, and stderr explains each
skip or rejection. PR #40 statuses are in `tmp/pipeline-status/<sha(key)>.json`
(`pr40:scripts/pipeline_status.py`). This is the M6a/M7a probe.

**Decomposition writes nothing to Jira either.** `/epic-decompose` ends at
REPORT and never calls `submit.py`. The Fullsend sandbox also forbids writes.

- Explicit-ID mode (`/epic-decompose K1 K2 [--workload ID] --headless`) skips
  JQL. The FETCH phase still re-reads each ID with `fetch-one`. On PR #40 typed,
  that run still checks labels, binding and attachment (`pr40:skills/epic-decompose/prompts/fetch-agent.md:10-13`).
- JQL mode runs intake and then FETCH. Each source is read twice.

**Submission dry runs:**
- main: `submit.py --dry-run …` needs no credentials and makes no network
  calls. It prints a plan (`main:scripts/submit.py:571-583,674-680`).
- PR #40 typed: `submit.py --workload ID --dry-run …` runs the full local
  preflight. It needs a populated component cache but no credentials, makes no
  network calls, and writes no journal (`pr40:scripts/workload_submit.py:326-335`).

`pipeline_state.py advance --dry-run` shows the next transition without
running it (`main:scripts/pipeline_state.py:685-716`).

---

## 8. `@main`, unpinned clones and remote URLs reached at run time

| Item | main | PR #40 |
| --- | --- | --- |
| Architecture context | `curl https://api.github.com/repos/opendatahub-io/architecture-context/contents/architecture` picks the **latest** `rhoai-*`. Then `git clone --depth 1 --sparse https://github.com/opendatahub-io/architecture-context`, or `pull` if present. Unpinned. Skipped when `EPIC_SKIP_BOOTSTRAP` is set (`main:scripts/fetch-architecture-context.sh:1-27`) | Same |
| CI shim | `fullsend-ai/fullsend/.github/workflows/reusable-dispatch.yml@main` (`main:.github/workflows/fullsend.yaml:47`). `prioritize.yml:39` also uses `@main` | Same (`:48`, `prioritize.yml:39`) |
| Fullsend policy | Pinned by SHA and sha256: `raw.githubusercontent.com/fullsend-ai/agents/11dd3ad…/policies/base.yaml` (`epic-creator.yaml:8`). Sandbox image pinned by digest (`:7`) | Same |
| Inference | `fullsend-inference-gateway-…run.app` in `config.yaml:43`; Vertex through `gcp-vertex.env` | Same (`:41`) |
| Data repo | `scripts/clone_results_repo.py` defaults to `gitlab.com/<path>` with `DATA_REPO_TOKEN`, a sparse clone of `latest`. It is not called by the skill; it is a CI or reporting helper | Same |
| HTML report | Mermaid, marked and DOMPurify from `cdn.jsdelivr.net`, pinned versions (`generate_html_report.py:527-529`). Loaded by the viewer's browser, not at run time | Same |
| Jira host | `JIRA_SERVER` from env. The OpenShell profile allows only `redhat.atlassian.net` | Same |
| Breadboard e2e | Skill `github.local/{{org}}/epic-creator@main:epic-decompose` (`e2e:run-epic-decompose.yaml:21`). Submit does an **unpinned** `git clone --depth 1 https://github-emulator…/{{org}}/epic-creator.git` with `GIT_SSL_NO_VERIFY=1` (`:47-54`), and reuses `/tmp/epic-creator-submit` if it is already present | n/a. A PR #40 run must change both the `@main` ref and the clone ref, or the run uses main's `submit.py` |

---

## Unverified items

- The production Feature discovery JQL: its text, its Target Version field id
  and its values.
- How the dashboard or agentic-ci runner turns `issue=<key>` into the
  `/epic-decompose` arguments, and whether it can pass `--workload` or `--jql`.
- Jira emulator behaviour:
  - the shape of `/search/jql` (GET and POST): `isLast` and `nextPageToken`;
  - the host and scheme of `attachment.content`;
  - cross-project `parent` for an Epic under a Feature or Initiative;
  - `Blocks` link direction and how `issuelinks` renders it;
  - duplicate-link handling;
  - whether `updated` is present;
  - `GET /myself` `active`/`accountId`.
- TLS trust for the emulator CA inside the agent pod.
- Whether strat-creator PR #100's attachment frontmatter carries `type`,
  `strat_id`, `jira_key` or `source_initiative`. This matters only on the typed
  path.
