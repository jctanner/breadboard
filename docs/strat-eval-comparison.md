# Strat Creator PR comparisons

The Evals page previews a comparison between the current base and head SHAs of
a PR in `fullsend-ai/strat-creator`. A moved PR must be previewed again before
submission. Both arms use the same evaluation definition, cases, models and
assets. The report lists paired change in each rubric dimension, boolean gate
changes, reported cost and duration, and unmeasured cases. The verdict describes
observed results, not statistical significance.

## Operator configuration

The optional `breadboard-strat-eval` ConfigMap in the dashboard namespace takes
these keys. Until configured, the form is disabled.

- `BREADBOARD_STRAT_ADAPTER_IMAGE` is a digest-pinned build of
  `pipeline-agent` with the packaged `/usr/local/bin/breadboard-strat-adapter`
  and `/usr/local/bin/breadboard-strat-sandbox`. Breadboard's OpenShell backend
  uses the native harness stages and the scoped Messages route. It does not
  call the upstream GitLab CI wrapper, which uses direct Vertex. Do not use
  the older adapter-only build. The first backend recipe supports
  `eval/strat-refine.yaml` and exact cases from the public-v1 dataset only.
- `BREADBOARD_STRAT_RELAY_SECRET` names a Kubernetes Secret with an `api-key`
  entry scoped to Strat evaluations. The job exposes the Relay Messages
  endpoint as `ANTHROPIC_BASE_URL` and the key as `ANTHROPIC_API_KEY`. The
  adapter rejects alternate inference URLs and passes no direct Vertex
  credentials or provider switches into the backend. The backend still needs
  to enforce that route for candidate, subagent, SDK and agent judges inside
  the evaluation sandbox.
- `BREADBOARD_STRAT_PROFILE` is a JSON object. Set `definition`, `harness`,
  `dataset`, `rubric`, `context` and `runner` to full commit SHAs.
  Set `config` to `eval/strat-refine.yaml` for the public-v1 backend. Set
  `runner` to the recipe source pin supported by the backend. Set
  `skill_model`, `subagent_model`,
  `judge_model` and `cases` (a list of exact IDs). A one-element case list
  configures a paired smoke. No private data or credentials belong in this
  ConfigMap. Correct the associated dataset and asset provisioning before a
  case is offered for launch.

## Adapter contract

The worker calls the executable twice with two positional paths, the request
JSON and the output result JSON. The request includes all pins and case IDs,
`arm` (`base` or `candidate`), and `target` (that arm's SHA). Each call
gets a separate artifact directory. The adapter calls the fixed sandbox backend
with the request path and a private temporary output directory. The backend
must stage the pinned dataset and assets, evaluate the pinned target in its
isolation boundary, and use the pinned **definition** for config, hooks and
judges rather than loading those from the candidate. It returns the harness
`summary.yaml` and a `receipt.json` containing verified `provenance` and any
whole-arm metrics. The adapter normalizes measurements and does not copy raw
traces or judge prose into the report. The job pod alone is not the sandbox for executing PR code. Use this backend
only for reviewed PRs. It puts execution and judges in the same isolated arm,
so it does not provide an adversarial-grade measurement boundary against a
candidate trying to tamper with its own scores. Qualify sandbox startup and
Relay routing for both Claude Code and SDK judging before relying on the
profile. An unreported cost is left blank.

On successful measurement, including failed quality gates, exit zero and write
a JSON object with:

- `provenance`, the exact request object, returned only after validating the
  actual inputs against it.
- `cases`, a map keyed by case ID. Each entry has `scores` with numeric
  `feasibility_score`, `testability_score`, `scope_score` and
  `architecture_score` on a 0–2 scale, and `gates` with the boolean
  `files_exist`, `strategy_nonempty`, `frontmatter_valid`,
  `recommendation_consistency`, `architecture_context_used` and
  `cost_budget` outcomes. Omit any unmeasured value rather than imputing zero
  or treating it as a gate failure.
- Optional `cost_usd` and `duration_seconds` over the entire arm, including
  judging when reported. Omit unknown totals.

Use nonzero exit for infrastructure errors. The Breadboard worker treats a
failed arm or missing evidence as incomplete. Reports are stored on
`pipeline-artifacts` independently of the Kubernetes Job TTL.

## Compare Skill Drafts

Paste two complete versions of `strategy-refine/SKILL.md` in the Skill Drafts
tab. Preview stays in the browser. Running uses the configured Strat profile
and the same pinned checkout on both sides, replacing only that file. Inputs
are limited to 64,000 UTF-8 bytes per draft. The two SHA-256 digests are saved
with the result. Draft text is not included in reports or routine runner logs.

Submitting sends both drafts to the local cluster as per-job inputs. Cluster
operators can inspect the Job until its TTL expires, and the runner sends model
context through the configured Relay upstream. Do not paste credentials or
content that cannot be sent to that upstream.

## Epic Creator profile

The same dashboard and paired runner also support Epic Creator's native
Claude Code eval at `eval/epic-decompose.yaml`. Select **Epic Creator** above
the PR or Skill Drafts form. Drafts replace `skills/epic-decompose/SKILL.md`.
Epic stages exact cases from its pinned `eval/cases` tree, uses its own
1–5 decomposition scores and artifact, DAG and pipeline protocol checks,
and distinguishes explicitly skipped conditional checks from missing scores.

The dashboard reads `BREADBOARD_EPIC_PROFILE` and
`BREADBOARD_EPIC_RELAY_SECRET` from the same ConfigMap. It uses
`BREADBOARD_EPIC_ADAPTER_IMAGE` if supplied, otherwise the shared agent
image in `BREADBOARD_STRAT_ADAPTER_IMAGE`. The Epic profile pins
`definition`, `dataset`, `harness` and `runner`, and supplies `config`,
the three model IDs and the exact case list. It does not require separate
Strat rubric and architecture-context pins. Testbox uses Epic's synthetic
`case-001-simple-two-component` for both arms. This profile is for the
native Claude Code baseline, not the Fullsend overlay.

## Case selection and evidence

A profile's optional `case_catalog` lists the approved IDs from its pinned
dataset. The original `cases` list is its default selection. Testbox exposes
24 public Strat cases and 30 Epic cases. Both modes let the operator pick
individual cases, select all, or return to the recommended smoke case.
Preview and launch validate the selection against the same catalog. Both
arms use the same IDs, in catalog order.

The report stores the selection and labels one case as a smoke test rather
than an overall verdict. A rerun link opens the same mode with those cases
selected. Draft text needs to be pasted again. More cases require more
model calls. The UI does not estimate cost or runtime without measurements.

## Custom skill-draft cases

The Skill Drafts tab defaults to **Write a test case**. Supply an RFE or
problem statement for Strat, or a strategy for Epic. The runner turns the
text into the selected profile's native fixture. Both drafts use the same
fixture and standard judges. Optional success criteria add a separate
0–2 judge score without replacing the profile's rubric, and are not supplied
to the skill as task instructions. Use **Use existing cases** for
pinned-suite regression coverage.

Preview is browser-only. On launch the scenario and criteria travel to
testbox as temporary Job inputs, like the drafts. The durable report stores
a scenario digest and the results, not the pasted text. A saved custom
comparison does not recover the original scenario for a rerun.

## Standalone drafts

**Compare Skill Drafts** does not require a repository profile. Paste two
drafts, the same task, and optional success criteria. The standalone recipe
runs each draft as system instructions for a text-only response in a separate
OpenShell sandbox, then scores task completion and optional criteria through
Model Relay. It does not execute a SKILL.md plugin, load repository files,
enable tools, or check the Strat or Epic rubric. The durable report contains
scores and input hashes, not the submitted text or answers.

Use **Compare drafts in an existing repository instead** when the skill needs
files, tools, a repository-specific rubric, or a pinned regression suite.
The standalone route has its own scoped credential and uses
`BREADBOARD_STANDALONE_PROFILE` (execution and judge model IDs),
`BREADBOARD_STANDALONE_RELAY_SECRET`, and a digest-pinned agent image.

## History and reruns

**Runs** lists the saved PR and skill-draft comparisons independently of
Kubernetes Job retention. Open a terminal run and select **Run again** to
submit a new comparison with the same pins and cases, after confirming model
spend. A PR rerun uses the original commits, not the live PR head. If the
profile's execution pins changed, start a new comparison.

Draft reruns reuse the input from the original Job only while it still
exists. The input is not returned to the browser and is not retained in the
report. After the Job expires, the original report remains and the user
must paste the drafts and any custom case again.

## Live progress

Comparison reports poll **Job progress** while active and refresh to the
finished report automatically. This is a timestamped, allowlisted event log
rather than raw Kubernetes output. Drafts, case text, model answers and raw
errors are not sent to the browser. Older runs show their recorded status
because they did not emit these events.

## Model Relay usage

New jobs label inference requests with the comparison ID, arm and phase
(execution or judging). The report reads only matching generation rows in
the profile's Relay project and shows measured requests and input, output
and cache tokens. Requests without complete usage are counted but not
treated as zero; the report marks partial measurements. Older untagged
requests are not matched by timestamp. No dollar estimate is shown without
verified upstream pricing. The Relay read credential stays in the dashboard
control plane and is never passed into a comparison Job or sandbox.
