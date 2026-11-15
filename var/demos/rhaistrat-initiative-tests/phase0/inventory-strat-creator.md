# strat-creator Jira inventory (PR #100)

Phase 0.2 inventory for the initiative-strategy test plan
(`.ledger/plans/initiative-strategy-test-plan.md`).

- **Head:** `e4fca89`, at
  `checkouts.tmp/fullsend-ai/worktrees/strat-creator-pr-100`.
- **Base:** `15b93ac`, at `.../strat-creator-pr-100-base`.
- **Method:** the code was read only. No JQL was executed, no tests were run,
  and no network calls were made. Every `path:line` reference is at pr-100
  unless it says otherwise.
- **Notation:** `RS` means rfe-strategy (RHAIRFE input, cloned into a RHAISTRAT
  Feature). `IS` means initiative-strategy (a RHAISTRAT Initiative that is its
  own strategy ticket, `relation.kind: self`).
- **Skill scripts:** `.claude/skills/*/scripts` is a symlink to
  `strategy-common/scripts`, which links to `../../../scripts`. A skill's
  `${CLAUDE_SKILL_DIR}/scripts/x.py` is therefore `scripts/x.py`.
- **Code paths:** every Jira call goes through `scripts/jira_utils.py`, with
  one exception: `fetch_issue.py` has its own attachment downloader. The
  host-side `.fullsend/` scripts and the sandboxed skills use the same module.

## 0. Summary: every distinct endpoint and method

All requests use Basic auth (`JIRA_USER:JIRA_TOKEN`) and send
`Accept: application/json`; `jira_utils.py:85-97`. Bodies are JSON unless the
table says otherwise.

| # | Method | Endpoint | Ver | Purpose | Types | Made by |
|---|---|---|---|---|---|---|
| E1 | POST | `/rest/api/3/search/jql` | v3 | All JQL: intake, processed lookups, clone-marker lookup | RS, IS | `jira_utils.search_issues` :183-208 |
| E2 | GET | `/rest/api/3/issue/{key}?fields=a,b,...` | v3 | Every issue read: labels, links, attachments, description, issuetype, status, `customfield_10855` | RS, IS | `jira_utils.get_issue` :399-404 (≈40 call sites) |
| E3 | GET | `/rest/api/3/issue/{key}?fields=summary&expand=changelog` | v3 | History cursor and change evidence | RS, IS (batch, live) | `strat_history.histories` :23 |
| E4 | GET | `/rest/api/3/issue/{key}/changelog?startAt=N&maxResults=100` | v3 | Changelog paging, used only when E3 is truncated | RS, IS | `strat_history.histories` :31 |
| E5 | GET | `/rest/api/3/issue/{key}/comment?startAt=N&maxResults=100` | v3 | Comment read and reconcile | RS, IS | `jira_utils.get_comments` :423-435 |
| E6 | POST | `/rest/api/3/issue/{key}/comment` | v3 | Review summary comment, body `{"body": ADF}` | RS, IS | `jira_utils.add_comment` :490-497 |
| E7 | GET | `/rest/api/2/myself` | **v2** | Own account, to drop own comments from the input digest | **IS only** | `jira_utils.myself` :418-420, called from `strat_freshness.jira_rfe` :195 |
| E8 | PUT | `/rest/api/3/issue/{key}`, body `{"update":{"labels":[{"add":x}…]}}` | v3 | Add labels | RS, IS | `jira_utils.add_labels` :569-577 |
| E9 | PUT | `/rest/api/3/issue/{key}`, body `{"update":{"labels":[{"remove":x}…]}}` | v3 | Remove labels | RS, IS | `jira_utils.remove_labels` :580-588 |
| E10 | PUT | `/rest/api/3/issue/{key}`, body `{"fields":{...}}` | v3 | Replace description (ADF) and/or summary | **RS only** | `jira_utils.set_fields_verified` :601-608 |
| E11 | POST | `/rest/api/3/issue` | v3 | Create the RHAISTRAT Feature clone | **RS only** | `jira_utils.create_issue` :525-556 |
| E12 | POST | `/rest/api/3/issueLink` | v3 | Cloners link from the clone to the RFE | **RS only** | `jira_utils.create_issue_link` :611-629 |
| E13 | GET | `/rest/api/3/project/{key}` | v3 | Project versions, to map Target Version names to ids | **RS only** | `jira_utils.get_project_versions` :393-396 (`clone_issue.py:147`) |
| E14 | POST | `/rest/api/3/issue/{key}/attachments` (multipart) | v3 | Upload a strategy or review attachment | RS, IS | `jira_utils.add_attachment` :632-664 |
| E15 | GET | `{attachment.content}`: an absolute URL taken from E2 | n/a | Download attachment bytes | RS, IS | `jira_utils.download_attachment` :688-715; `fetch_issue._download_attachment` :97-106 |

Defined but never called by production code:

- `DELETE /rest/api/3/attachment/{id}` (`jira_utils.py:735-770`) is
  deprecated. Its docstring says the pipeline never deletes attachments.
- `GET/POST /rest/api/3/issue/{key}/transitions` (`:773-786`).
- `query_label_counts` (`:211`) is used only by `generate-dashboard.py:2721`.
  The dashboard also calls `GET /issue/{key}/changelog` at
  `generate-dashboard.py:2753`. Both are reporting tools, not the pipeline.

The code never uses `/rest/api/2/search`, `/rest/api/3/search` (startAt),
`/attachment/meta`, `renderedFields`, transitions, watchers, worklogs or
`/field`.

## 1. Jira REST calls in detail

### 1.1 HTTP layer (`scripts/jira_utils.py`)

- **`make_request`** (`:85-122`):
  - Auth and headers: Basic auth, `Accept: application/json`, and
    `Content-Type: application/json` when there is a body.
  - Responses: 204 or an empty body returns `None`. Anything else must be
    JSON.
  - Redirects are followed by hand, at most 5. A redirect is refused unless it
    goes to **https** on the same host or a `*.atlassian.net` host
    (`_allowed_redirect` :65-82).
  - **Emulator impact:** an `http://` emulator that sends any redirect, such
    as a trailing-slash 307, fails with `RuntimeError("Redirect to disallowed
    origin")`.
- **`api_call`** (`:125-128`) always prefixes `/rest/api/3`. The only v2 call
  is `myself`, which builds its own URL.
- **`api_call_with_retry`** (`:131-170`):
  - It retries only GET, HEAD and `/search/jql`. Writes are sent once.
  - It retries on 429 (`Retry-After`), on 502/503/504 (backoff 1s, 4s, 16s)
    and on `URLError`.
  - Any other HTTP error is raised, with its body kept in `e.error_body`.
- **TLS:** `ssl.create_default_context()` plus certifi (`:37-42`). An
  internal-CA emulator therefore needs `SSL_CERT_FILE` or an equivalent
  (unverified for the sandbox).
- **Write protocol (`strat_side_effects.perform`, :108-172).** Every
  production write goes through it:
  1. In a managed run, `check_owner` (2–3 GETs) and
     `strat_freshness.verify_progress`. The latter does the live re-reads in
     §3.8, with E2, E5, E7 and E15 per target.
  2. `read()` reconciles; if the effect is already visible, nothing is sent.
  3. Journal `pending` → write → `read()` again. An absent read-back raises
     `UncertainWrite`.

  So each mutation costs at least GET → write → GET, plus the freshness and
  owner re-reads. A 4xx response other than 408/429 is journalled as
  `rejected`.

### 1.2 Calls by script

| Script / function | Calls | Types | Notes |
|---|---|---|---|
| `scripts/list-rfe-ids.py` `ids_from_jql` :52-62 | E1 `fields=["key"]` | RS, IS | `--jql-default --type <t>` builds the JQL from that type's settings (:107-123); processed exclusion at :144-162 (E1 ×1–3) |
| `.fullsend/shared/prepare_run.py` `discover` :87-121 | runs list-rfe-ids.py | RS, IS | Every key must match `desc.input_key_re`: RS `^RHAIRFE-\d+$`, IS `^RHAISTRAT-\d+$` |
| `prepare_run.labels_of` :124-127 | E2 `fields=labels` | RS, IS | IS `resume_point` :157-160; dry-run lock check :374 |
| `prepare_run.resolve_strat` :130-140 | E2 `fields=issuelinks` | RS (resume only) | IS refuses resume mode (:267-271) |
| `prepare_run.resume_point` :154-180 | RS: `find_strat_clones`; IS: E2 labels | RS, IS | §4.2 |
| `prepare_run.expected_create_skip` :183-224 | E2 `fields=status,labels,issuetype,customfield_10855`; RS also `find_strat_clones` | RS, IS | |
| `prepare_run.lock` :227-238 | runs `lock_issues.py lock --owner` | RS, IS | |
| `strat_freshness.initialize` :230-249 (from `prepare_run.py:399`) | `jira_rfe` per acquired key: E2, E5, and E7 for IS; batch mode also `strat_history.initial_evidence` (E3, E2) | RS, IS | The baseline is taken before the agent runs |
| `scripts/lock_issues.py` `lock_owned` :165-212 | E2 labels → E8 `[processing, owner-label]` (one PUT) → E2 labels | RS, IS | Input ticket: the RFE (RS) or the Initiative (IS) |
| `lock_issues.unlock_owned` :215-228 | E2 labels → E9 `[processing, owner-label]` | RS, IS | Called by `release-locks.sh:57` |
| `lock_issues.lock` / `unlock` (unowned) :105-162 | E2 → E8/E9 `[processing]` | legacy/manual | |
| `lock_issues.lock_strat` / `unlock_strat` :231-271 | E2 labels, E2 issuelinks (Cloners → RHAIRFE) | RS only (manual) | Uses `derived_required_label` |
| `.fullsend/shared/release-locks.sh` :12-64 | `lock_issues.py unlock --owner` per recorded key | RS, IS | :25-28 accepts any registered type's input key (base: `^RHAIRFE-`) |
| `.fullsend/shared/pre-strategy.sh` :97-115 | E2 `fields=labels` per previous acquired key | RS, IS | Refuses to start while a previous owner label or processing label remains |
| `scripts/find_strat_for_rfe.py` `find_strat_clones` :49-85 | E2 RFE `issuelinks`; E2 `status,labels` per Cloners-linked `RHAISTRAT-*` | RS | **No issue-type filter** (finding M1) |
| `scripts/clone_issue.py` main :105-181 | E2 source `COPY_FIELDS`; E13 (only if the source has Target Versions); E2 parent `status,issuetype`; `create_clone` → E2 source issuelinks + E1 marker search → E11 → read-back; `create_issue_link` → E2 clone issuelinks → E12 → read-back | RS only | Refuses any IS key (:115-119); detect() needs no extra GET for a `RHAIRFE-` key |
| `scripts/fetch_issue.py` | E2 (requested fields); E5 when `comment` is requested; `--fetch-all`: E2 linked issues (`summary,description`) and E15 for text attachments | RS, IS | Its downloader (:97-106) uses plain `urlopen`: it follows redirects and sends Basic auth to any host |
| `scripts/pull_strategy.py` `pull_strategy` :97-330 | E2 `summary,description,labels,priority,issuelinks,attachment,issuetype`; E15 strategy attachment; RS: E2 RFE `description`, E5 RFE comments; E5 strategy comments; E15 `{key}-review.md` | RS, IS | main :343-344 makes an extra E2 `issuetype` call only when the key is not `RHAISTRAT-` |
| `scripts/import_strategy.py` :74-127 | `pull_strategy(..., pipeline_rfe=rfe)` | RS (Path A) | IS cannot use it; see §4.3 |
| `scripts/push_strategy.py` main :405-517 | §4 | RS, IS | |
| `scripts/push_refined_strategies.py` :71-145 | runs push_strategy.py per `status: Refined` file; E8 `strat-creator-auto-refined` | RS, IS | Globs every type's prefixes; both are `RHAISTRAT-` (:86-88) |
| `scripts/publish_review.py` `publish` :52-109 | E6 comment (reconcile E5); E14 `{key}-review.md` (reconcile E2 + E15); E9 the other verdict label; E8 the verdict label | RS, IS | |
| `publish_review.verify_publication` :131-156 | E2 labels, E5, E2 attachment + E15 | RS, IS | Called by `validate_result.py:283` |
| `.fullsend/shared/validate_result.py` `check_jira` :257-285 | RS: `find_strat_clones`; E2 labels; `verify_publication` | RS, IS | §4.4: requires `strat-creator-auto-created` |
| `scripts/strat_label_gate.py` :62-64 | E2 labels | RS, IS | Accepts only `RHAISTRAT-[1-9]\d*` |
| `scripts/strat_reprocess.py` `inspect_strategy` :14-38 | E2 `labels,status,issuelinks`; `find_strat_clones` | RS only (resume) | |
| `scripts/remove_draft_prefix.py` :40-55 | E2 `summary,issuetype`; E10 `{summary}` | RS writes; IS read only and skipped | |
| `scripts/strat_history.py` | E3/E4 (`histories`); E2 `issuelinks`, E2 `labels,status` (`initial_evidence`); E2 `issuelinks,labels,status` (`proves_change`) | RS, IS | Batch and live only |
| `scripts/strat_pipeline_state.py` :383-395 | `check_owner` (E2) when deferring a created ticket | RS, IS | |
| `strategy-create/SKILL.md:41-49` (IS stub) | E2 `fields=attachment`, then E15 of the newest `{KEY}-strategy.md` | IS | Inline python |
| `strategy-create/SKILL.md:370-375` | E8 `strat-creator-auto-created` | RS only | |
| `strategy-refine/SKILL.md:315-325` | push_strategy.py + E8 `auto-refined` | RS only (IS skips, :75) | Interactive/local path |
| `strategy-signoff/SKILL.md:61,69-74,87-91,104-108,119` | push_strategy.py; E6; E14; E8 `human-sign-off`; remove_draft_prefix.py | RS, IS (IS skips the DRAFT step) | Human-run |
| `strategy-push/SKILL.md:38,48-65` | push_strategy.py; E9 `needs-attention`/`rubric-pass` | RS, IS | Human-run |
| `.fullsend/shared/post-strategy.sh` | **no Jira calls** (GitHub data repo, Org Pulse) | — | IS goes to subdir `initiative-strategy/` and skips Org Pulse (:89-118) |

Model-side MCP: `strategy-create/SKILL.md:5,88` lists
`mcp__atlassian__getJiraIssue` and `searchJiraIssuesUsingJql`. The skill
says to try them first and fall back to `fetch_issue.py`. If an Atlassian MCP
server is configured in the test sandbox, those reads bypass the REST
inventory. **Unverified** whether the managed sandbox has one; the policy
(`.fullsend/shared/policy.yaml`) allows only python3 egress to Jira.

## 2. JQL

All JQL goes through E1 (POST `/rest/api/3/search/jql`, `nextPageToken`
pagination, `maxResults: 50`, `fields` usually `["key"]`).

### 2.1 Intake JQL rendering (`jira_utils.build_jql_from_config`, :221-266)

The clauses are joined with ` AND ` in this order:

1. `project = <project>`
2. `issuetype = "<issue_type>"`, if set (new in pr-100)
3. The release-scope clause, built from `required_labels` and
   `target_versions` (`cf[10855] in (...)`)
4. The quality clause, `(labels = "q1" OR ...)`
5. `(labels NOT IN (...) OR labels IS EMPTY)`
6. `status NOT IN (...)`
7. ` ORDER BY <order_by>`

**IS intake**, rendered by hand from `config/initiative-settings.yaml`:

```text
project = RHAISTRAT AND issuetype = "Initiative" AND (labels = "initiative-autofix-rubric-pass") AND (labels NOT IN ("strat-creator-processing") OR labels IS EMPTY) AND status NOT IN ("Closed", "Resolved") ORDER BY key ASC
```

It has no release-scope clause, because `required_labels` and
`target_versions` are absent. `batch_size: 10`.

**RS intake**, rendered by hand from `config/pipeline-settings.yaml`, which is
unchanged from base. The 42 target versions are abbreviated here and are
listed in full in the settings file:

```text
project = RHAIRFE AND (labels = "strat-creator-3.5" OR labels = "strat-creator-3.6" OR labels = "strat-creator-3.7" OR labels = "strat-creator-3.8" OR cf[10855] in ("rhoai-3.5", "rhoai-3.5.EA1", ..., "3.7 GA  RHAII RELEASE", ..., "3.8 GA RHELAI RELEASE")) AND (labels = "rfe-creator-autofix-rubric-pass" OR labels = "tech-reviewed") AND (labels NOT IN ("strat-creator-processing") OR labels IS EMPTY) AND status NOT IN ("Closed", "Resolved", "Draft") ORDER BY key ASC
```

Note the version name with a double space (`"3.7 GA  RHAII RELEASE"`); it
must round-trip exactly. The RS query has no `issuetype` clause.

### 2.2 Processed-input exclusion (`jira_utils.find_processed_rfe_ids`, :311-390)

This runs after intake in JQL modes unless `--include-processed` is given.

**IS** (relation `self`, :334-342): one query.

```text
project = RHAISTRAT AND issuetype = "Initiative" AND (labels = "strat-creator-rubric-pass" OR labels = "strat-creator-needs-attention" OR labels = "strat-creator-processing")
```

It has no status clause, because `excluded_strat_statuses` is empty, and no
override rule (`skip_if.single_open_unlabeled_override: false`, though the
code does not read that flag). The matching keys are dropped from intake.

**RS** (relation `clones`, :346-388): up to three queries. Each reads
`issuelinks`, and the third also reads `labels`. From each issue, the code
takes the `RHAIRFE-*` keys of its Cloners links.

```text
project = RHAISTRAT AND (labels = "strat-creator-rubric-pass" OR labels = "strat-creator-needs-attention" OR labels = "strat-creator-processing")
project = RHAISTRAT AND status IN ("In Progress", "Review", "Release Pending", "Closed", "Resolved")
project = RHAISTRAT AND status NOT IN ("In Progress", "Review", "Release Pending", "Closed", "Resolved")
```

None of these has an issue-type filter, so they also return Initiatives. An
Initiative counts only if it carries a Cloners link to an `RHAIRFE-` key.
That is the M1 exposure: an Initiative cloned from, or into, an RFE would
exclude that RFE, or be counted as its open clone. The third query runs only
if something was excluded; it un-excludes an RFE with exactly one open,
unlabelled clone.

### 2.3 Other JQL

- **Clone marker reconcile** (`jira_utils.create_clone` :515, RS only):
  `project = "RHAISTRAT" AND labels = "strat-creator-clone-<32 hex>"`.
  - The project is quoted.
  - The marker is `"strat-creator-clone-" + sha256(json({server, source,
    project}))[:32]`.
- **Dashboard only:** `labels = "<label>"` (`query_label_counts` :215).
- **No `labels = strat-creator-processing` lookup exists.** Locks are found
  per key, by reading labels with E2. The processing label appears in JQL
  only as the exclusion in §2.1 and the skip label in §2.2.

### 2.4 JQL capabilities used

- `=` on `project` (quoted and unquoted), `issuetype` (quoted), `labels` and
  `status`
- `IN` / `NOT IN` on `labels` and `status`
- `labels IS EMPTY`
- `cf[10855] in (...)`: a custom field referenced by numeric id with
  version-name values
- `OR`, `AND` and parentheses
- `ORDER BY key ASC`. Order matters:
  - batch slicing (`--batch-offset`, `--batch-size`) works on that order;
  - `BATCH_EXPECTED_KEYS` must equal the discovered list exactly
    (`prepare_run.py:326-329`);
  - key order must be numeric (`-9` before `-10`), as in Jira.

No JQL functions are used: no `currentUser()`, `issueFunction` or
`updated >=`. `labels NOT IN (x)` must follow Jira's multi-value semantics:
true when the issue has none of the listed values. The `OR labels IS EMPTY`
covers issues with no labels.

## 3. Fields, issue types, links, labels, comments, attachments

### 3.1 Fields read and written

| Field | Read by | Written by | Types |
|---|---|---|---|
| `summary` | pull :104, push n/a, freshness `RFE_FIELDS` :28 and `jira_human` :205, clone :127, remove_draft_prefix :40, fetch_issue | clone create (E11, `"[DRAFT] "` + source); remove_draft_prefix E10 `{summary}` | write RS only |
| `description` (ADF) | pull, push :334/:440, freshness `jira_rfe`/`jira_human`/`jira_published`, clone (copied verbatim), fetch_issue | push E10 `{description}`; clone E11 | write **RS only** |
| `priority` `{name}` | pull, clone, freshness | clone E11 `{"name": p}` | RS write |
| `labels` | everywhere (§3.4) | E8/E9; clone E11 `fields.labels` at create | RS, IS |
| `issuelinks` | find_strat_clones, pull, check_owner, resolve_strat, lock_strat, strat_history, reprocess, create_clone/create_issue_link read-back, list-rfe-ids processed lookup | — (E12 creates them) | RS (IS reads only in `initial_evidence`) |
| `attachment` | pull, push, freshness `jira_published`, add_attachment reconcile, fetch_issue, strategy-create IS stub | — (E14 creates them) | RS, IS |
| `issuetype` `{name}` | `issue_type_name` :407-415, push :440-447, pull :105, remove_draft_prefix :40, prepare_run `expected_create_skip` :194-199, clone parent gate :82 | clone E11 `{"name": "Feature"}` | RS, IS |
| `status` `{name}` | find_strat_clones :69, prepare_run :200, freshness, strat_history, reprocess, clone parent gate | — | RS, IS |
| `components` `[{name}]` | clone, freshness | clone E11 | RS |
| `versions` `[{name}]` (Affects) | clone, freshness | clone E11 | RS |
| `fixVersions` | freshness only (`RFE_FIELDS`) | — | RS, IS |
| `customfield_10855` (Target Version, multi-version `[{name,id}]`) | prepare_run :74,:194,:204 (by name); clone :143; freshness `RFE_FIELDS`; JQL `cf[10855]` | clone E11 `[{"id": <target-project version id>}]` (:145-153; names not in RHAISTRAT are dropped) | RS (IS reads only in `expected_create_skip`) |
| `parent` `{key}` | clone :65; freshness `RFE_FIELDS`; signoff skill `fetch_issue --fields labels,parent` | clone E11 `{"key": <Outcome>}`, only when the RFE's parent is a RHAISTRAT Outcome that is not Closed (:63-102) | RS |
| `assignee` | — | clone E11 `null` (:537) | RS |
| `project` `{key}` | — | clone E11 | RS |

The field list is sent as `?fields=a,b,c` without encoding
(`get_issue` :402-403). `updated` is never read. Freshness compares content
digests (§3.8) and changelog items, not timestamps.

### 3.2 Issue types

- **Initiative:** the IS input and strategy. It is detected by
  `issuetype.name == "Initiative"` when the `RHAISTRAT-` prefix is tied
  between the two types (`type_registry.detect` :295-320,
  `identity.jira.issue_type`).
- **Feature:** the RS clone (`clone_issue.py:41,111`; default
  `--issue-type Feature`). The registry also uses it to resolve the
  `RHAISTRAT-` tie.
- **Feature Request:** RHAIRFE. It is prose only; nothing queries it.
- **Outcome:** the clone parent gate (`types/rfe-strategy/type.yaml`
  parent_gate). At emulator `621136d` the seed has no Outcome type, so the
  gate always logs and skips (harmless).
- A RHAISTRAT key whose issue type is neither Feature nor Initiative makes
  `detect()` return `None`. The scripts then fall back to RS behaviour, for
  example in push_strategy.

### 3.3 Issue links

- **Cloners** is the only link type created or read (RS
  `inputs.0.relation.link_type`).
  - Created by: `clone_issue.py:176-179`, as
    `create_issue_link(type="Cloners", inward_key=<new STRAT>, outward_key=<RFE>)`.
    The E12 body is
    `{"type":{"name":"Cloners"},"inwardIssue":{"key":STRAT},"outwardIssue":{"key":RFE}}`.
  - **Direction-sensitive read-back** (`jira_utils.py:618-624`): a GET on
    the *inward* issue (the STRAT) must return the link with
    `outwardIssue.key == RFE`. That is the Jira Cloud representation, where
    an issue sees the other end on the opposite side. Every other reader
    checks both `inwardIssue` and `outwardIssue`.
  - Readers match `type.name == "Cloners"`. `fetch_issue` also reads
    `type.inward` and `type.outward` (display text).
- **IS creates no links.** `strat_history.initial_evidence` (:65-76) still
  walks an Initiative's Cloners links to `RHAISTRAT-*` keys and snapshots
  them. This is harmless evidence, but shows a cross-type walk.
- **Blocks / parent:** named only in the IS descriptor's `produces` block
  (epic-creator's job). strat-creator never writes them.

### 3.4 Labels

Every label write uses the `update` verb, as a PUT with
`{"update":{"labels":[{"add"|"remove": x}]}}`. Each write is reconciled by
reading `fields=labels` before and after (`_label_write` :591-598).
Production code never overwrites `fields.labels`. The only `fields.labels`
write is at create time (E11). The tests overwrite labels, but the code under
test does not.

| Label | Verb / call | On which ticket | Types | Where |
|---|---|---|---|---|
| `strat-creator-processing` + `strat-creator-owner-<sha256(json(run_id))[:32]>` | add both in one PUT (lock); remove both in one PUT (release) | input: the RFE (RS) or the Initiative (IS) | RS, IS | `lock_issues.py:203,226`; `strat_side_effects.owner_label` :41-44 |
| `strat-creator-processing` (alone) | add/remove | input | legacy unowned lock | `lock_issues.py:122,133,160` |
| `strat-creator-clone-<32 hex>` | set at create; never removed | clone | RS | `jira_utils.py:506-509` |
| copied source labels, minus `strat-creator-processing`, `strat-creator-owner-*` and `rfe-creator-*` | set at create | clone | RS | `clone_issue.py:51-60,138` |
| `strat-creator-auto-created` | add | clone | **RS only** | `strategy-create/SKILL.md:370-375` (Step 6) |
| `strat-creator-auto-refined` | add | clone (RS); Initiative (IS) | RS, IS | `push_refined_strategies.py:133`; `strategy-refine/SKILL.md:325` (RS only) |
| `strat-creator-rubric-pass` / `strat-creator-needs-attention` | remove the other, then add the verdict | strategy ticket (clone or Initiative) | RS, IS | `publish_review.py:105-108` |
| same two | remove (human resubmit) | strategy ticket | RS, IS | `strategy-push/SKILL.md:52,65` |
| `strat-creator-human-sign-off` | add (human) | strategy ticket | RS, IS | `strategy-signoff/SKILL.md:108` |

Labels that are only read:

- **Lock blocking** (`pipeline.lock.blocking_labels`):
  `strat-creator-processing`, `strat-creator-needs-attention`,
  `strat-creator-human-sign-off`, and any `strat-creator-owner-*`.
- **Resume gates** (`prepare_run.py:68-72`): `strat-creator-human-sign-off`,
  `strat-creator-needs-attention`, `strat-creator-rubric-pass`.
- **Quality gate:** IS `initiative-autofix-rubric-pass`; RS
  `rfe-creator-autofix-rubric-pass` and `tech-reviewed`.
- **Human gates** (`strat_side_effects.HUMAN_GATES`):
  `strat-creator-human-sign-off`, `strat-creator-needs-attention`.
- **Pipeline gate** (`strat_label_gate.py:39-42`).
- **Reprocess:** requires `strat-creator-auto-created`
  (`strat_reprocess.py:22`).

### 3.5 Comments

- **Writes:**
  - Only one comment is written: the review summary
    (`publish_review.py:103`, and the signoff skill :69-74). It is ADF built
    by `markdown_to_adf`.
  - The text starts with `*[Strat Creator]* Strategy Review — <REC>
    (Score: N/8)` and contains a **markdown table**, so the ADF has `table`,
    `tableRow`, `tableHeader` and `tableCell` nodes (`publish_review.py:112-128`).
  - The prefix comes from `conventions.comment_prefix`, `[Strat Creator]`
    for both types.
- **Reconcile (`find_matching_comment`, :482-487):**
  - Every comment on the issue is read (E5) and its `body` compared to the
    posted ADF with `canonical_adf` (:438-479). `localId`, table attribute
    defaults and adjacent same-mark text splits are ignored.
  - **The emulator must return `comment.body` as ADF equivalent to what was
    posted.** Otherwise the write is "acknowledged but read-back is absent"
    → `UncertainWrite`.
  - Two equal bodies → `RuntimeError` (duplicate).
  - The ledger slot is `review-summary` per issue per run.
- **Author expectations (IS only):**
  - `strat_freshness.own_comment` (:168-176) drops a comment from the input
    digest only when both hold:
    - the comment's `author.accountId`, `author.emailAddress` or
      `author.name` equals the same key in `GET /rest/api/2/myself`;
    - its markdown, after stripping `*_ `, starts with `[Strat Creator]`.
  - The code says the emulator's authors "carry only email and name".
  - If the authors don't match, the run's own review comment changes the
    Initiative's input digest. The next managed write then raises
    `StaleTicket`.
- **Reads:**
  - `pull_strategy.extract_review_comment` (:80-94) takes the **last**
    comment in API order whose markdown contains `[Strat Creator]`
    anywhere. There is no author check.
  - The input-ticket comments are read for context: author `displayName`
    and `created`.
  - strategy-refine scans the input comments for the removed-context marker:
    - RS: `[RFE Creator]` + "The following technical implementation details
      were removed from the RFE description during review."
    - IS: `[Initiative Creator]` + "...from the Initiative description during
      review." (`types/*/type.yaml` `removed_context_marker`)
- **Pagination:** `startAt` / `maxResults=100`, ending when
  `startAt + len >= total`. Without `total`, only the first page is read.

### 3.6 Attachments

- **Upload (E14, `add_attachment` :632-664):**
  - Headers: `Content-Type: multipart/form-data; boundary=...` and
    `X-Atlassian-Token: no-check`.
  - One form part, `name="file"`, with an explicit `filename` and the
    guessed `Content-Type` (`.md` → `text/markdown`).
  - The body is built by hand; a 120 s timeout applies.
  - The response must be JSON.
  - No retry loop runs in practice: `max_retries` is unused, and the write
    goes through `perform`.
- **Filenames:**
  - `{issue_key}-strategy.md` (`pipeline.body_overflow.attachment`, the same
    in both descriptors). `strat_freshness.jira_published:219` hard-codes
    it.
  - `{key}-review.md` (the basename of `artifacts/strat-reviews/{key}-review.md`).
- **Append-only, but idempotent:**
  - Before uploading, `find_matching_attachments` (:667-678) takes the newest
    attachment with that filename, downloads it and compares bytes.
  - **Identical bytes → no new upload.** A re-push of unchanged content does
    not append.
  - Nothing is ever deleted.
- **Listing:** always through `GET /issue/{key}?fields=attachment`
  (`fields.attachment[]`), never `/attachment/meta` or
  `/attachment/{id}`.
  - Keys used: `filename`, `created`, `id` and `content`.
  - `fetch_issue` also uses `mimeType` and `size` to choose text
    attachments.
- **Ordering:** "newest" is `max(..., key=attachment_sort_key)`
  (`jira_utils.py:718-732`). The key is `(created, id_key, content)`.
  - **This confirms creation time with id as the tie-breaker**, with one
    caveat: `created` is compared as a **raw string**, not a parsed
    timestamp.
  - The emulator must emit one lexicographically sortable format, with a
    fixed offset and fixed precision.
  - `id` is compared as an integer when it parses as one (non-numeric ids
    sort below numeric ids). The `content` URL is the last tie-breaker.
- **Download (`download_attachment` :688-715):**
  - It GETs the `content` URL with `Accept: */*`.
  - Basic auth is sent **only if the scheme, host and port equal
    `JIRA_SERVER`'s**.
  - It follows up to 5 redirects by hand, refuses an https→http downgrade,
    and refuses URLs with embedded credentials.
  - **Emulator requirement:** `content` must be an absolute URL on the same
    origin as `JIRA_SERVER`, for example from `BASE_URL`. An internal
    service hostname gets no credentials and probably a 401.
  - `fetch_issue._download_attachment` (:97-106) is a separate downloader
    that always sends credentials and follows redirects automatically.
- **Readers of the strategy attachment:**
  - pull_strategy :132-167: IS always uses it; RS uses it only when the
    description carries the "exceeds Jira's description size limit" notice.
  - push_strategy `_push_same_ticket` :378-388: the newest attachment's
    Staff section is the live SME input.
  - The strategy-create IS stub (`SKILL.md:41-49`).
  - freshness `jira_published`.
- **Size:** no client-side size limit. The RS description overflow depends on
  the server: Jira must reject an oversized description with **HTTP 400 and a
  body containing `CONTENT_LIMIT_EXCEEDED`** (`push_strategy.py:500-514`).
  Only then does push fall back to the attachment and a TL;DR stub.
  `perform` journals that 400 as `rejected`.

### 3.7 `myself`

`GET /rest/api/2/myself` is the only v2 call. It is called once per
`jira_rfe` for IS only: in `initialize`, `verify`, `verify_progress` and
`reusable`. The keys compared are `accountId`, `emailAddress` and `name`.

### 3.8 Freshness and changelog

- **`jira_rfe(key)`** (`strat_freshness.py:179-198`) is a digest of the
  input ticket. It is taken at preparation and rechecked before every
  managed write, by `perform` → `verify_progress` → `verify`. It covers:
  - `RFE_FIELDS`: `summary, description, priority, components, versions,
    fixVersions, customfield_10855, parent, status, labels`;
  - labels minus `strat-creator-processing` and `strat-creator-owner-*`, and
    for **IS also minus every `strat-creator-*` label**;
  - comments (`id`, `body`), minus own comments for IS (§3.5).
- **`jira_human(key)`** (:201-212) reads `description` (its Staff section
  only), `summary`, `priority`, `status` and the human-gate labels of the
  strategy ticket. For IS, that is the Initiative itself.
- **`jira_published(key)`** (:215-227) is a digest of the canonical
  description ADF plus the sha256 of the newest `{key}-strategy.md`.
- **Changelog** (`strat_history.py`, batch and live runs only):
  - E3 must return `changelog.histories[]` and `changelog.total`, with an
    optional `startAt`.
  - If `startAt != 0` or `len != total`, the code pages E4 and expects
    `values` and `startAt`.
  - Each item needs `id`, plus `field`/`fieldId`, `from`, `fromString`, `to`
    and `toString`.
  - Description history values are parsed as an ADF JSON string, or as
    markdown containing `## Staff Engineer / SME Input`.
  - Label history values are parsed as a JSON list, or as a space- or
    comma-separated list.
  - The comment at :103 notes that the emulator appends items to an existing
    per-second history group, and the code tolerates that.
  - If E3 lacks `changelog`, `cursor()` returns `None` and `proves_change`
    returns False, so a batch deferral fails with "lacks host-anchored
    change evidence".
  - **Unverified:** whether emulator `621136d` serves E4. The router has
    `expand=changelog` (`routers/issues.py:188`); no `/changelog` route was
    seen.

## 4. Per-type behaviour

### 4.1 rfe-strategy (clone path)

1. **Intake:** the §2.1 RS query, then the §2.2 RS exclusion.
2. **Lock:** the RFE gets `processing` + `owner`.
3. **Create:**
   - `find_strat_clones(RFE)` decides between Path A, which imports the
     existing open clone through `import_strategy` → `pull_strategy` with
     `pipeline_rfe`, and Path B, which clones.
   - Path B creates the Feature with `[DRAFT] ` + summary, the copied
     description, priority, labels, components, versions, mapped Target
     Version ids, the Outcome parent and the marker label.
   - It then adds the Cloners link and the `auto-created` label.
4. **Refine** (local).
5. **Push:**
   - push_strategy reads `description,attachment,issuetype`.
   - It rewrites the description: an RFE reference to
     `{JIRA_SERVER}/browse/RHAIRFE-N`, then the Strategy section, then the
     Staff section. It writes it with E10 and reads it back for canonical
     ADF equality.
   - On a `CONTENT_LIMIT_EXCEEDED` 400 it uploads the attachment and a stub
     description.
   - Then E8 adds `auto-refined`.
6. **Review:** the comment, the `{key}-review.md` attachment and the verdict
   label.
7. **Validate:** the clone exists through Cloners, and the labels are ⊇
   `{auto-created, auto-refined, verdict}`.
8. **Release:** remove `processing` and `owner` from the RFE.
9. **Sign-off** (human): push, add `human-sign-off`, remove the `[DRAFT] `
   summary prefix (E10 summary).

- **`check_owner`** (`strat_side_effects.py:203-250`): a write to a
  RHAISTRAT clone is authorized through its unique Cloners-linked RFE, which
  must hold this run's owner label and `processing`. It also checks the
  clone's own human gates.

### 4.2 initiative-strategy (same-ticket path)

1. **Preparation refuses** (`prepare_run.py:255-304`):
   - an unknown `STRAT_TYPE`;
   - resume mode or `CONFIG_FILE` (:267-271);
   - an `RFE_KEY` that does not match `^RHAISTRAT-\d+$` (:298-303).

   An empty `STRAT_TYPE` means RS, so an Initiative key without
   `STRAT_TYPE` fails the `^RHAIRFE-` check.

   **Not refused:** a RHAISTRAT *Feature* key with
   `STRAT_TYPE=initiative-strategy`.
   - It passes the key regex, and `resume_point` → `create`.
   - **The Feature is then locked**: Jira writes E8 and later E9.
   - `expected_create_skip` records "issue type: Feature, not Initiative".

   This matters for D7-run, which expects zero Jira writes.
2. **`resume_point`** (:157-160): it reads the Initiative's labels. Without
   `strat-creator-auto-refined`, the result is `create` **before** the gate
   labels are checked (P-11).
3. **`expected_create_skip`** (:193-213) checks:
   - `issuetype == "Initiative"`;
   - status not Closed or Resolved;
   - `initiative-autofix-rubric-pass` present (release scope is skipped).

   It then returns `None`. **It does not predict the skill's
   "already processed (rubric_pass/needs_attention)" skip**
   (`strategy-create/SKILL.md:36`). The `strat-creator-rubric-pass`
   Initiative without `auto-refined` that P-11 says gets re-created would be
   skipped by the skill. The validator would then reject that skip, because
   it is not in `expected_skips` (`validate_result.py:145-160`). Likely, but
   **unverified at runtime**.
4. **Lock:** `processing` + `owner` go on the Initiative itself.
5. **Create (skill):**
   - E2 `summary,description,priority,labels,status`.
   - E2 `attachment`, and E15 to download the newest `{KEY}-strategy.md`.
   - The local stub is `## Business Need (from Initiative)` + the
     description verbatim + the imported attachment, or the templates.
   - **No Jira writes**: no clone, no link, no `auto-created` label
     (`strategy-create/SKILL.md:70`).
6. **Push** (`push_strategy._push_same_ticket`, :363-402), chosen when the
   file's frontmatter says `type: initiative-strategy` (`stamped_type`
   :215-220):
   - Managed run: E2 `fields=attachment`, then E15 of the newest strategy
     attachment, to check that the local Staff section equals the live one.
   - Then E14 uploads `{KEY}-strategy.md`, which contains the Strategy and
     Staff/SME sections. Unchanged bytes are not re-uploaded.
   - push_refined_strategies then adds E8 `strat-creator-auto-refined` to
     the Initiative.
7. **Review:** the same as RS. The comment, the `{KEY}-review.md` attachment
   and the verdict label go on the Initiative.
8. **Validate:** `strat == rfe` (`check_keys` :127-128). No clone lookup.
   The labels must be ⊇ `compute_strat_labels("Reviewed", rec)`. That set
   **includes `strat-creator-auto-created`** (`artifact_utils.py:261`), and
   nothing writes it on an Initiative. Expected to fail `check_jira`
   (`validate_result.py:275-278`) with "missing Jira label(s)
   strat-creator-auto-created". **Unverified at runtime**; no test covers
   the IS validator end to end.
9. **Release:** remove `processing` and `owner` from the Initiative.
10. **Sign-off** (human): the push writes only an attachment, then
    `human-sign-off` is added. `remove_draft_prefix` skips, because IS has no
    `summary_prefix` (:42-45).

- **`check_owner`** for IS (`strat_side_effects.py:223,241-245`): it follows
  no clone link, and the target is the Initiative itself. A human gate on
  the Initiative stops writes, unless the gate is this run's own
  journalled `needs-attention` (`check_human_gates`).

**What IS must NOT do** (these are the assertions for the request audit):

- No E10 (PUT `fields.description` or `fields.summary`) on the Initiative.
  - Guard 1: `_push_same_ticket` never reads or writes either field.
  - Guard 2: an *unstamped* local file for an Initiative is refused before
    any write (`push_strategy.py:439-447`, which checks `issuetype` through
    `detect`).
  - Guard 3: `remove_draft_prefix` skips IS.
  - Guard 4: `strategy-refine` skips its push (`SKILL.md:75`).
  - The `[DRAFT]` prefix is never added.
- No E11 issue creation, no E12 links, no E13. `clone_issue.py:115-119`
  refuses an IS source key.
- No `strat-creator-auto-created` label. That is what the descriptor
  intends, and it conflicts with the validator (above).
- Never deletes or replaces an attachment; it only appends.
- Never removes non-`strat-creator-*` labels, such as rfe-creator's
  `initiative-autofix-*`. Label writes are `update` verbs only.

Stamp caveat: the same-ticket branch is chosen by the file's `type:` stamp,
**without checking the live issue type**. A file stamped
`type: initiative-strategy` pushed to a *Feature* key would append an
attachment to the Feature and leave its description alone. Low risk; worth
one negative test.

### 4.3 Other per-type asymmetries

- `import_strategy.py` / `pull_strategy(pipeline_rfe=...)`: for IS,
  `strat_links=[]`, so `sources != {pipeline_rfe}` and it raises
  (`pull_strategy.py:184-190`). IS must never take Path A. The skill's
  same-ticket section does not call it.
- `find_strat_clones`, `resolve_strat`, `lock_strat`, `strat_reprocess` and
  the RS branch of `check_owner` treat any Cloners-linked `RHAISTRAT-*`
  ticket as an RFE's strategy, whatever its issue type (M1).
- `post-strategy.sh`: IS results go to `initiative-strategy/` in the data
  repo, and Org Pulse is skipped.
- Sandbox egress (`.fullsend/shared/policy.yaml`) allows only
  `redhat.atlassian.net:443` and `api.media.atlassian.com:443`. Emulator
  runs need a policy override (runner contract, out of scope here).

## 5. Emulator capability assumptions

The status column shows what the emulator `621136d` source suggests. It comes
from a quick grep of `checkouts/jira-emulator`; none of it was probed.

| Assumption | Where | Emulator status |
|---|---|---|
| `POST /rest/api/3/search/jql` with `nextPageToken`. The client never sends `startAt` and ignores `total`/`isLast`. | `jira_utils.py:183-208` | Route present (`routers/search.py:25`). Probe paging. |
| JQL: `issuetype = "X"`, `labels NOT IN (...) OR labels IS EMPTY`, `status NOT IN`, `cf[10855] in (...)`, quoted `project = "RHAISTRAT"`, `ORDER BY key ASC` with numeric key order | §2.4 | Unverified. Real Jira rejects unknown status or version values in JQL. The emulator seed has no `Resolved`, `Draft` or `Release Pending` status and no `customfield_10855` (the strat-creator test fixture adds it as multiselect, `tests/conftest.py:96-112`). Probe whether these clauses error or match nothing. |
| v3 bodies are ADF: `description` and `comment.body` are returned as the posted ADF (canonical-equal), including tables, links, headings and code blocks | `set_fields_verified` :601-608; `find_matching_comment` :482-487 | Probe the round trip. A mismatch causes `UncertainWrite`. |
| `update.labels` add/remove verbs, several in one PUT, other labels kept; 204 or empty body | :569-598 | Probe |
| 400 with `CONTENT_LIMIT_EXCEEDED` in the body for an oversized description (RS overflow) | `push_strategy.py:500-514` | The emulator has `exceptions.py:46` `code = "CONTENT_LIMIT_EXCEEDED"`. Probe the threshold and the body text. |
| Multipart upload: `name="file"`, filename from Content-Disposition, `X-Atlassian-Token: no-check`, JSON response; several same-name uploads kept | :632-664 | Probe (the plan's 0.3) |
| `fields.attachment[]` items with `id`, `filename`, `created` (one sortable string format), `content` (absolute, same origin as `JIRA_SERVER`), `mimeType`, `size` | §3.6 | Probe the `content` origin (`BASE_URL`) and the `created` format and precision. |
| Attachment content GET with Basic auth; no redirect, or a same-origin one | :688-715 | Probe |
| Snapshot/restore keeps attachment bytes | plan P-10 | Known gap |
| `GET /rest/api/2/myself` returns `emailAddress` and/or `name` (or `accountId`) equal to comment `author` fields for the same credentials | `own_comment` :168-176 | The route exists (`routers/auth.py:38`). Probe the field equality; IS needs it. |
| Comments: `startAt`/`maxResults`/`total` paging, `id`, `author{displayName,…}`, `created`, ADF `body` | :423-435 | Probe |
| `expand=changelog` returning `histories`, `total`, `startAt`; `/issue/{key}/changelog` paging (`values`, `startAt`) | `strat_history.py:23-43` | `expand` is present; the `/changelog` route was not seen (unverified). |
| Issue links: Cloners type; on a GET of the `inwardIssue` of a POST, the link shows `outwardIssue` | :611-629 | Cloners is seeded (`seed_service.py:94`). Probe the direction. |
| `POST /issue` accepting `assignee: null`, `priority{name}`, `components[{name}]`, `versions[{name}]`, `customfield_10855[{id}]`, `parent{key}`, `labels` | :525-556 | Probe (RS only). `customfield_10855` is not seeded. |
| `GET /project/{key}` returns `versions[{id,name}]` | :393-396 | Probe (RS only; only when the source has Target Versions) |
| No redirect for http, or https with same-host redirects only | `make_request` :106-122 | Probe the `BASE_URL` and trailing-slash behaviour |
| HTTPS trust for `jira.local` from the agent image | `ssl_ctx` :37-42 | Runner contract |

The client sends no `If-Match`, ETag or optimistic-concurrency headers and no
`notifyUsers`, and it does not rely on `Location` from creates. It needs no
webhooks.

## 6. pr-100 compared with base: Jira usage on the rfe-strategy path

The RS request surface is almost unchanged. Differences:

1. **JQL text is unchanged.**
   - `build_jql_from_config` gained an optional `issuetype` clause
     (`jira_utils.py:228,237-238`). `pipeline-settings.yaml`, which is
     byte-identical to base, sets no `issue_type`.
   - The project default now comes from the descriptor (`RHAIRFE`, as
     before).
   - The `find_processed_rfe_ids` queries are textually identical. The link
     extraction was refactored (`_linked_input_key` :276-290) and gives the
     same result: one `RHAIRFE-*` key per Cloners link, outward side first.
2. **Extra `issuetype` in existing GETs, with no new requests:**
   - push_strategy (`fields=description,attachment,issuetype`, :439-440);
   - pull_strategy (adds `issuetype`, :104-105);
   - remove_draft_prefix (`summary,issuetype`, :40);
   - prepare_run `expected_create_skip` (adds `issuetype`, :194).
3. **New guard in push_strategy** (:441-447): if the live issue type is
   `Initiative` and the file is unstamped, it exits 1 before any write. For a
   Feature, `detect` gives RS (or `None`) and the behaviour is the old one.
4. **clone_issue.py** calls `detect()` with an `issuetype` callback. For a
   `RHAIRFE-` source there is no prefix tie, so **no extra GET**. The copied
   field list and `--issue-type Feature` now come from the descriptor and
   equal the base literals (:41-45,127-128).
5. **pull_strategy:** the base had an unused `find_linked_rfe` helper with
   its own `issuelinks` GET (base `pull_strategy.py:53`); it was removed. No
   change to live requests.
6. **`strat_side_effects.check_owner`:** the RS branch is unchanged. It only
   skips the Cloners walk when the run type is same-ticket.
7. **New `myself()`** (v2): not called for RS (`jira_rfe` :195 is IS only).
   The RS input digest is unchanged in content, but `run.json` now carries
   `"type"`, which changes the `parameters` digest (not a Jira effect).
8. **Freshness:**
   - `SOURCE_TREES` adds `types/` (local only).
   - The key regex in `source_rfe` loosened to `[A-Z][A-Z0-9]*-\d+`.
   - No change to which Jira fields are read for RS.
9. **release-locks.sh:** key validation moved from `^RHAIRFE-` to "an input
   key of any registered type" (:25-28). For RS, the same keys are accepted.
   As a side effect, `RHAISTRAT-*` keys in an RS lock record are now accepted
   too.
10. **push_refined_strategies.py:** it globs per type prefix instead of
    `RHAISTRAT-*.md`. The file set is the same.
11. **post-strategy.sh:** the RS publication folder is still `RHAISTRAT/`.
    No Jira change.
12. **Not changed:** `fetch_issue.py`, `import_strategy.py`,
    `strat_reprocess.py`, `strat_label_gate.py`, `pre-strategy.sh`,
    `policy.yaml` and `config/pipeline-settings.yaml`.

So for RS, the only Jira-visible change is the extra `issuetype` key in
`fields=` on four GETs.

## 7. Unverified items

- Whether the managed sandbox has an Atlassian MCP server that
  strategy-create would prefer over REST (§1.2).
- Whether the IS validator fails on the missing `strat-creator-auto-created`
  label (§4.2 step 8). This was read from the code, not run.
- Whether the P-11 rubric-pass re-create path ends in a rejected skill skip
  (§4.2 step 3).
- Every "Emulator status" cell in §5.
- Whether attachment `created` values from the emulator share one format and
  precision.
