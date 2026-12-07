# CC-172 Breadboard Strat Creator A/B

## Goal

Compare a Strat Creator PR against its base on the same cases with fixed
evaluation inputs, using testbox and Breadboard.

## Evidence

- Testbox Evals API returned an empty list during inventory. K3s had Model
  Relay, MLflow, Observatory and the artifacts claim. The legacy run
  documented in [the July bug record](../../bugs/eval-job-143610-bugs.md)
  was architecture-context, not strat.
- The [inspected upstream main](https://github.com/fullsend-ai/strat-creator-evals/tree/0b234f1b90280e18d999035aea94cca64f3e0ba2)
  used an OpenShell CI runner and had a redacted dataset not yet wired to
  the runner. Keep runner migration and dataset ownership with CC-171.
- Implemented PR preview with base/head pins, paired job submission, and
  durable paired comparison. Fixture validation covers moved heads,
  isolation-related manifest settings, failed arms and incomplete scores.

## Remaining

- Agree on the production adapter and supported dataset contract with CC-171.
  See [Breadboard integration contract](../../../docs/strat-eval-comparison.md).
- Configure the production adapter and verify Relay and the runner with an
  explicitly approved paid smoke later. No eval was run or submitted.

## Testbox rollout (2026-12-06)

Deployed the dashboard-only image `localhost/pipeline-dashboard:cc172-ab`
(manifest digest `sha256:018b0d4d065358269fe5736db1e2886732823757a66a2c6f8481715f543d5340`).
The dashboard rollout completed and the pod was ready with zero restarts.
The [Evals page](https://dashboard.testbox.local/evals) returned HTTP 200 and
showed the new comparison section. The preview endpoint returned the expected
HTTP 503 with the adapter unconfigured. No eval Jobs were present. The prior
dashboard image tag was preserved.

## Pipeline agent packaging

The Strat adapter is packaged in `pipeline-agent`. The testbox image
`localhost/pipeline-agent:cc172-strat-relay` was built on the existing agent
image and imported into K3s at digest
`sha256:952b7627aad0f7d9c8b4ebe341077c3d316d6989802b85438d9553097f0ca844`.
The adapter only passes the scoped Messages key and in-cluster Model Relay URL
as inference configuration. Thirteen fixture tests and an offline container
check passed. Existing default agent image was unchanged.

The upstream runner still uses direct Vertex and rotating GCP credentials,
so the Relay-compatible isolated backend remains open. The dashboard profile
was left disabled, and K3s reported no eval Jobs.

## Skill draft preview

Testbox dashboard image `localhost/pipeline-dashboard:cc172-draft-preview`
(digest `sha256:d86f0ea060845712c493f00a531db8357f6e79db8b4aba39b372b930f94f7f8d`)
rolled out successfully. The live Evals page serves the two-draft preview and
its JavaScript. The drafts are browser-only. Identical drafts are rejected
in the preview check, and neither draft is submitted or scored.
K3s reported no eval Jobs after rollout.

The Evals page now separates Compare a PR (default), Compare Skill Drafts,
and Legacy Runs into individually linkable tabs. The testbox deployment
`localhost/pipeline-dashboard:cc172-tabs` rolled out successfully. Verified
that each live tab shows only its own panel and no eval Jobs were created.

## Model Relay route

Provisioned the dedicated `strat-evals` Relay project in testbox and assigned
the ready `gcp-strat-creator-evals` upstream. Created the scoped Messages
credential in Secret `ai-pipeline/strat-evals-relay` and recorded its Secret
name in the optional `breadboard-strat-eval` dashboard ConfigMap. Catalog GET
authenticated with five entries and no inference. Re-running targeted
provisioning retained the credential and route. The adapter image and case
profile are unset in the ConfigMap pending the sandbox backend, and the
dashboard preview still reports the expected disabled state.

## OpenShell runner wiring

Added the Breadboard OpenShell backend for the public-v1 Strat recipe.
It fetches exact public Git trees without invoking their hooks while staging,
replaces each arm's eval directory with the same pinned definition, stages the
same exact cases and assets, and uses the native harness stages. The scoped
Model Relay key is supplied only to execution and scoring RPCs, not stored in
the sandbox spec. No shared pipeline PVCs are mounted in the arm.

Verified real source staging for public case
`RHAIRFE-9001-red-hat-ai-inference-ui-mvp`, fixture command sequencing, and
the live gateway's `breadboard` workspace. Staging did not execute hooks.
Sandbox startup and actual model/judge routing are not yet qualified. Keep
the profile disabled until its preflight and operational choices are settled.

Testbox imported `localhost/pipeline-agent:cc172-openshell`
(`sha256:d56fcee6eb711cdcc252fe8e7967dfc308347762a2a79267c5f1a8a4ee24c58d`)
and rolled out dashboard image `localhost/pipeline-dashboard:cc172-runner`.
The preview returned the expected disabled HTTP 503 and there were no eval
Jobs. Focused tests passed (29 tests and 7 subtests).

## Profile connected

The no-inference OpenShell check surfaced the gateway's 19-character sandbox
name limit and a cleanup RPC timeout after successful deletion. The runner
now uses a compliant name and verifies final deletion after that timeout.
The digest-pinned image
`localhost/pipeline-agent@sha256:4bd5ceaeeb098c1c84fb06759196a2ac204c854cb74a6d9dc0da4b22d80dcbed`
started in OpenShell, authenticated to Relay's model catalog with the scoped
key and completed cleanup. Configured one public-v1 case on testbox with
Sonnet 4.6 for skill/subagents and Opus 4.6 as the fixed judge. Dashboard
rollout succeeded and PR #150 preview returned distinct base/head SHAs
using that profile. No eval Jobs or inference calls were made.

## Skill draft runs connected

The Skill Drafts tab submits two full `strategy-refine/SKILL.md` drafts to the
same paired OpenShell runner. The arms share the pinned checkout and profile.
Reports contain draft hashes, not the pasted text. Job metadata temporarily
contains the inputs, so this is not a private channel from cluster operators.

Deployed `localhost/pipeline-dashboard:cc172-draft-runs` and configured agent
digest `sha256:856b0d4ef40ecf78cf41c425a061d42596ef42556b1a728ab2b72e9be753535c`.
Verified the live draft form, PR preview and rejection of an invalid launch.
Offline staging of both drafts against the pinned public case confirmed that
only the intended skill file changed. 35 tests and 7 subtests passed.
No eval Job or inference request was made.

## Shared profiles and Epic Creator

Extracted the profile registry for repository, skill file, eval config,
input pins, score ranges, gates and conditional judges. Strat and Epic use
the same launch and paired report. Epic uses the native Claude Code recipe,
not the Fullsend overlay. Staged the pinned public Epic definition, synthetic
case and draft overlay without inference, and verified Epic-specific
normalization and launch behavior with fixtures.

Deployed the testbox dashboard `cc172-profiles` and configured both profiles
with agent digest
`sha256:212529a6a31d2b8ce4c31f290c1c4bdc83e58d631e852fe8885e06ae225210c1`.
Epic has a separate `epic-evals` Model Relay project and scoped key on the
same Vertex upstream as Strat. Verified the Epic key via the no-inference
model catalog, live Strat PR #150 and Epic PR #89 previews, and the Epic
draft tab. Focused tests passed (37 tests, 7 subtests). No eval was submitted.

## Run-plan frontend

Deployed dashboard `cc172-run-plan` on testbox. Both profiles and launch
modes show the exact cases, model roles, scores, gates and pinned inputs.
PR previews link to exact commit comparisons. Draft previews show the
changed span locally without transmitting draft text. PR launch now asks
for inference confirmation and rejects a preview if the profile changed
since the page loaded. Verified all four live mode/profile combinations
and both GitHub previews. 38 tests and 7 subtests passed. No eval ran.

The skill picker is now a native dropdown on testbox
(`pipeline-dashboard:cc172-profile-select`). Switching preserves PR vs.
draft mode. Verified selections in both live modes. No eval Jobs were present.
RFE Creator's existing root `eval.yaml` targets `rfe-speedrun` in batch mode.
It is a candidate third profile, not wired by this frontend change.

## Case selection and evidence UX

Deployed `pipeline-dashboard:cc172-cases` and runner digest
`sha256:65354496c931bac92f950661e6a83e10e69860f1fe56c916ae42207831417091`.
Live previews verified one, three, and all cases for Strat (24) and Epic
(30), and both draft forms showed their pinned catalogs. Both arms receive
the same validated IDs. The report distinguishes smoke, subset and full
catalog evidence and links back to the same selection. Skill selection now
applies immediately with a discard prompt for pasted drafts. Old runs moved
outside the comparison tabs. No invented estimates are shown. 44 tests and
7 subtests passed. No eval Jobs or inference calls were made.

## Custom cases for skill drafts

Deployed `pipeline-dashboard:cc172-custom` and the agent digest
`sha256:6fed758dd98472bd3e018bf30b790b19f90d067e072ae2ebbe8dd8e045164725`.
The default Skill Drafts mode now accepts a custom RFE or strategy plus
optional success criteria. Existing pinned cases remain selectable. Both
arms get the same task fixture, and criteria add a separately reported 0–2
judge score. The report stores a digest, not the pasted task or criteria.

Verified real pinned Strat and Epic custom fixture staging, live forms,
the Epic PR preview and rejection of an empty custom case. 49 tests and
7 subtests passed. No eval Jobs or inference requests were made.

## Standalone drafts without profile selection

The primary Compare Skill Drafts tab now uses a standalone, text-only
comparison without a repo or skill picker. Repository-integrated drafts
remain available separately. The standalone recipe uses OpenShell and a
dedicated `draft-evals` Model Relay key for a fixed execution and judge
model. It returns scores for task completion and optional criteria without
retaining task, draft, or answer text in the report.

Deployed dashboard `cc172-standalone` and agent digest
`sha256:140b493b9eb570dc8b8fb60fdb471608aa30493f25114b68c98fc651341415ca`.
Verified the live standalone form has no skill dropdown, the repository
mode retains it, the scoped key can list models, and empty scenarios are
rejected. 51 tests and 7 subtests passed. No eval Jobs or inference calls.

Fixed and deployed the [OpenShell SDK import failure](../../bugs/fixed/cc172-openshell-adapter-pythonpath.md)
found by the first standalone comparison. The original failed job was not
retried.

## Comparison history and repeat

Deployed `pipeline-dashboard:cc172-history`. The Runs tab lists durable
comparison reports. A terminal report's Run again action creates a new job
using original pins and cases only after confirmation. Draft text is read
from the original Job while it exists and is never returned or added to the
report. Verified the original failed standalone run is listed, its inputs
are still present in the Job, and an unconfirmed repeat is rejected. 53 tests
and 7 subtests passed. No rerun or eval was submitted.

Deployed dashboard `cc172-style` with shared eval button and tab styles.
Launch and rerun are primary buttons, Preview and case controls are
secondary buttons, and the Runs table has an explicit View run action.
Verified live markup and stylesheet. No additional eval Jobs were created.

## Job progress

The user-submitted standalone comparison `strat-a79374a65d4d0b03` succeeded
in 102 seconds. Draft B scored 2/2 vs 0/2 on the custom criteria and 2/2 vs
1/2 on task completion. No missing measurements.

Deployed dashboard `cc172-progress` and runner digest
`sha256:e755774eb1f5ddd4946e94af305e6802b4470385717b0b2aaf45176b6c2edd75`.
Reports show a scrolling, timestamped stage feed and switch to results when
the job ends. Only allowlisted events are persisted and shown. Older reports
show recorded status, not a reconstructed log. Verified the live report
and terminal feed, and passed 54 tests and 7 subtests. No additional eval
was submitted.

## Model Relay telemetry

Deployed dashboard `cc172-telemetry` and runner digest
`sha256:20771e68aa4d5613c4330ba15aa7fe410bc19b826b5f9441614b8cbf28bbbff3`.
New requests are tagged by comparison, arm and phase, including standalone
SDK calls and harness SDK/Claude Code execution. Reports show the scoped
Relay request counts, tokens and model IDs without raw request data. Older
untagged runs are not guessed from timestamps. No dollar estimates without
verified pricing. Packaged header propagation and live scoped reads were
verified without inference. 57 tests and 7 subtests passed. No new eval
was submitted by this deployment.

The first post-telemetry user run `strat-213686ec9022085a` completed but
had no request labels. The worker derived the comparison ID from its
output directory, which Kubernetes mounts as the constant `/comparison`.
The launcher now injects the validated Job ID explicitly. Deployed
dashboard `cc172-relay-id` and runner digest
`sha256:b0a6250b642618624cdee720c264331f2054efda6f589fa33cab28b3bc9c3bc8`.
Verified a fixture worker with the constant mount and a mocked Job built
by the live dashboard process. 58 tests and 7 subtests passed. No eval
was retried; the old run still correctly reports itself as untagged.
