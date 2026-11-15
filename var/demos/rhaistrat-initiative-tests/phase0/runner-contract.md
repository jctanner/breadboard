# Phase 0: the runner contract for `run-strat.sh`

This is what `fullsend run strat-single` and `fullsend run strat-batch` give
the harness scripts of strat-creator PR #100. `run-strat.sh` must reproduce
it in a dashboard job, without Fullsend or OpenShell. It also defines the
deterministic R1 and R2 cases, which use a stub `claude` and keep the
production validator.

The plan step is "Phase 0, 0.2, the runner contract", with Phase 2 rows R1
and R2 and the Phase 3 section "How strat-creator and Claude are started"
([plan](../../../../.ledger/plans/initiative-strategy-test-plan.md)).

## Sources and how references are written

| Prefix | Source | Version used |
| --- | --- | --- |
| `PR/` | `checkouts.tmp/fullsend-ai/worktrees/strat-creator-pr-100` | HEAD `e4fca89e9f0a6b8f92fea83319c52cd9a163b7c6` |
| `FS/` | `checkouts.tmp/jctanner-fullsend-ai/fullsend` | **tag `v0.47.1`**, read with `git show v0.47.1:<path>`. `PR/.fullsend/ci/fullsend-versions.env:1` pins `FULLSEND_VERSION=0.47.1`. The checked-out tree is at `v0.54.0-31-gd667f9323` and was not used. |
| `BB/` | the Breadboard repository root | working tree |

Line numbers in `FS/` are for the `v0.47.1` blobs. Anything not settled by
reading code is marked **unverified**.

---

## 1. Stage-by-stage contract

### 1.0 What Fullsend does, in order

`FS/internal/cli/run.go` `runAgent` (from line 460) does the following for a
harness with a `validation_loop`:

1. **Load and resolve the harness.** Relative paths (`agent`, `policy`,
   `pre_script`, `post_script`, `validation_loop.script`/`schema`, plugins)
   resolve against the harness directory inside `--fullsend-dir`
   (`FS/internal/harness/harness.go:647-722`). For the CI runner the
   `--fullsend-dir` is a private copy of strat-creator's `.fullsend/` without
   `ci/`, `README.md` or `config.yaml`. `PR/.fullsend/ci/fullsend-config.py:153-187`
   makes this copy, and `config.yaml` is then copied back from the consumer.
2. **Validate environment references.** Every `${VAR}` in `env.runner`,
   `env.sandbox`, `host_files[].src` and `validation_loop.schema` must be
   *set* on the host. Empty is allowed, unset is a hard error
   (`FS/internal/harness/harness.go:744-789`, called at `run.go:1091`). The
   values are then expanded from the host environment (`run.go:1094-1109`).
3. **Merge `env.runner` into `RunnerEnv`**, with `env.runner` winning
   (`run.go:1141-1154`).
4. **Preflight.** `validation_loop.preflight_check` runs on the host through
   `sh -c` with the child script environment
   (`run.go:1312-1328`). For both harnesses this is
   `python3 -c "import jsonschema, yaml, certifi, diff_match_patch"`
   (`PR/.fullsend/strat-single/strat-single.yaml:34`). If it fails, the run
   fails before any pre-script.
5. **Pre-script** on the host, before any sandbox exists
   (`run.go:1759-1848`, `runPreScript` at `run.go:4924-4990`).
6. **Sandbox creation** and **bootstrap**: `.env`, `host_files`, schema,
   agent definition, plugins and hooks (`run.go:1855`, `2193`, `2196`,
   `bootstrapEnv` at `run.go:3637-3755`).
7. **Upload the target repository** into the sandbox at
   `/sandbox/workspace/<basename of --target-repo>` (`run.go:2085-2091`,
   `2216`). This is a copy taken *after* the pre-script, so it includes
   `tmp/strat-input.json`.
8. **Iteration loop**, once here because `max_iterations: 1`
   (`run.go:2397-2836`):
   1. Run the agent (`run.go:2550`).
   2. Extract `/sandbox/workspace/output/*` to
      `<runDir>/iteration-1/output/` (`run.go:2688-2690`).
   3. Extract transcripts and, with `--debug`, the debug log.
   4. Download the sandbox repository to `hostRepositoryDownloadDir`
      (`$TMPDIR/<sandboxName>`, `run.go:1917`, `2754`).
   5. Run the validation script (`run.go:2787-2833`).
9. If validation did not pass, a **post-loop validation sweep** reruns the
   validation script for each iteration with `TARGET_REPO_DIR=""`
   (`run.go:2836-2843`, `4055-4076`).
10. **Sandbox deletion**, through a deferred call.
11. **Post-script**, through a deferred call that runs after sandbox deletion
    and before the download directory is removed (`run.go:1936-2058`).
    `postScriptGate` (`run.go:3568-3590`) allows it only when validation
    passed.
12. **Exit.** `runTerminalError` (`run.go:3530-3543`) decides the result,
    and `cmd/fullsend/main.go:46-57` maps it to a process status: **0** on
    success or on a pre-script skip, **1** on any error. None of the
    harness errors carries its own exit code.

Lock release is **not** part of `fullsend run`. The CI wrapper does it after
`fullsend run` returns (`PR/.fullsend/ci/run-fullsend.sh:51-80`;
`PR/.fullsend/README.md:587-591`).

### 1.1 Directories and identities

The CI recipe is `PR/.fullsend/ci/run-fullsend.sh:31-40,96-99,112-115`. It
sets these values; the right-hand column shows what Fullsend derives from
them.

| Name | CI value (`run-fullsend.sh`) | Fullsend role |
| --- | --- | --- |
| `TARGET_REPO_DIR` | `$STRAT_PRIVATE_DIR/target`: a fresh clone of strat-creator at `STRAT_CREATOR_REF` (`fullsend-config.py:190-215`) | `--target-repo`. Fullsend exports it into its own process environment (`run.go:853-855`), so the pre- and post-scripts inherit the **trusted** checkout. Validation gets the **downloaded** copy instead (see 1.4). |
| `STRAT_STATE_DIR` | `$STRAT_PRIVATE_DIR/strat-state` | Host only, through `env.runner`. Holds `strat-creator/` (the verified clone), `run.json`, `owned-rfe-ids.txt*`, `recovery/` and `previous-progress.json`. It is never in the sandbox. |
| `STRAT_PUBLISH_DIR` | `$STRAT_PRIVATE_DIR/publish` | The post-script's `handoff/`, `bundle/`, `bundle.json`, `results/` and `post.lock` (`post-strategy.sh:45-52`). |
| `STRAT_RUNTIME_DIR` | `$STRAT_PRIVATE_DIR/fullsend` | `--fullsend-dir`, a copy of `.fullsend/`. The scripts Fullsend executes are this copy's `shared/*.sh`. |
| `--output-dir` | `$FULLSEND_OUTPUT_DIR/runs`, where the host `FULLSEND_OUTPUT_DIR` is `$CI_PROJECT_DIR/fullsend-output` | `runDir = <output-dir>/<sandboxName>` (`run.go:1689`). `sandboxName` is `fs-<slug>-<hash>` (`run.go:5904-5910`). The default without the flag is `$TMPDIR/fullsend` (`run.go:5562-5571`). |
| iteration dir | `<runDir>/iteration-1/` | Holds `output/` (the extracted agent output), `output.jsonl` (the stream), `transcripts/`, `claude-debug.log` and `validation-feedback.txt` on failure (`run.go:2472-2475`, `4011-4017`). |
| `hostRepositoryDownloadDir` | `$TMPDIR/<sandboxName>` | The downloaded, agent-writable repository. Validation sees it as `TARGET_REPO_DIR` and the post-script as `REPO_DIR`. It is removed at exit unless `--keep-sandbox` is set. |
| `STRAT_RUN_ID` | `gitlab-job-$CI_JOB_ID` | The run and lock owner. It must match `^[A-Za-z0-9._-]{1,100}$` (`prepare_run.py:75,282`). |

The host `FULLSEND_OUTPUT_DIR` exported by `run-fullsend.sh:32` is the CI
artifact root. Fullsend does **not** pass it to the agent: inside the sandbox,
`FULLSEND_OUTPUT_DIR` is always `/sandbox/workspace/output` (`run.go:3639,3643`).
The host value leaks into the pre-, validation and post-script environments
by inheritance, but none of PR #100's host scripts reads it.

### 1.2 The pre-script (`shared/pre-strategy.sh`)

- **Command:** `exec.Command(<fullsend-dir>/shared/pre-strategy.sh)`, made
  executable first (`run.go:1124-1131`, `4933`).
- **Working directory:** not set, so it inherits Fullsend's own working
  directory. The script `cd`s to `$TARGET_REPO_DIR` itself
  (`pre-strategy.sh:54`).
- **Environment** (`childScriptEnv`, `run.go:5119-5142`, plus
  `run.go:4934`), in order:
  1. The inherited host environment, minus `JIRA_TOKEN`, `JIRA_USER_EMAIL`
     and `OTEL_EXPORTER_OTLP_*_HEADERS` (`run.go:3162-3192`). This
     inheritance is how `TARGET_REPO_DIR`, `STRAT_MODE` and others arrive.
  2. `RunnerEnv`, the expanded `env.runner`. For strat-single this is
     `STRAT_MODE=single`, `STRAT_TYPE`, `STRAT_CREATOR_REF`,
     `STRAT_CREATOR_REPO`, `RFE_KEY`, `STRAT_RUN_ID`, `STRAT_STATE_DIR`,
     `STRAT_DRY_RUN`, `STRAT_PREVIOUS_PROGRESS`,
     `STRAT_ARCHITECTURE_CONTEXT_PATH`, `STRAT_PUBLISH_DIR`, `JIRA_SERVER`,
     `JIRA_USER`, `JIRA_TOKEN`, `RESULTS_REPO_URL`, `RESULTS_PUSH_TOKEN`,
     `RESULTS_GIT_USER`, `ORG_PULSE_URL` and `ORG_PULSE_API_TOKEN`
     (`strat-single.yaml:60-85`). strat-batch has `STRAT_MODE=batch` and
     replaces `RFE_KEY` with `BATCH_SIZE`, `BATCH_OFFSET`,
     `BATCH_EXPECTED_KEYS`, `CONFIG_FILE` and `RFE_FILTER`
     (`strat-batch.yaml:60-89`). Because the harness declares `JIRA_TOKEN`
     explicitly, it survives the deny-list.
  3. OIDC and provider-only keys are stripped.
  4. `PYTHONDONTWRITEBYTECODE=1` is forced (`run.go:5144-5160`).
  5. `TRACEPARENT` is set.
  6. `FULLSEND_PRESCRIPT_OUTPUT=<runDir>/prescript-*.out`, an empty temp file
     (`FS/internal/prescript/prescript.go:111-122`).
- **What it does** (`pre-strategy.sh:21-153`):
  1. Validates `STRAT_DRY_RUN`, which defaults to `1`, `STRAT_MODE` and the
     40-character `STRAT_CREATOR_REF`.
  2. Clones `STRAT_CREATOR_REPO@STRAT_CREATOR_REF` into
     `$STRAT_STATE_DIR/strat-creator`, verifying HEAD.
  3. Reuses a verified prepared run, or refuses when a lock record is
     outstanding.
  4. Runs `vendor.py`, which copies nothing when the target is strat-creator
     itself (`vendor.py:18,38`).
  5. Removes `artifacts/strat-*`, `artifacts/reports`, `tmp` and the
     artifact tables.
  6. Fetches the architecture context into `.context/architecture-context`
     from `STRAT_ARCHITECTURE_CONTEXT_PATH`, if set, and requires
     `LATEST_VERSION` and `PLATFORM.md`.
  7. Runs `prepare_run.py <mode>`.
- **`prepare_run.py` writes** (`prepare_run.py:32-35,331-411`):
  - `$STRAT_STATE_DIR/run.json`, the trusted run record, including the
    `freshness` baseline from `strat_freshness.initialize(..., live=True,
    trusted_source=<clone>)` (`prepare_run.py:399`);
  - `$STRAT_STATE_DIR/owned-rfe-ids.txt` and `owned-rfe-ids.txt.owner.json`,
    in live mode only, through `lock_issues.py lock --owner $STRAT_RUN_ID
    --locked-keys-file` (`prepare_run.py:227-238`). The locks are the Jira
    labels `strat-creator-processing` and
    `strat-creator-owner-<digest32>` (`lock_issues.py:203`,
    `strat_side_effects.py:21,41-44`);
  - `$TARGET_REPO_DIR/tmp/strat-input.json`, the agent's copy of
    `run.json`, written only when something was acquired
    (`prepare_run.py:401-403`).
- **Exit codes** (`runPreScript`, `run.go:4907-4990`; `prescript.go`):
  - `0`: proceed, unless the output file says `skipped=true`. A malformed
    output file is a hard error.
  - `78`: skip regardless of the file. The reason is taken from the file's
    `reason=` line, or else from the last line of stdout. `prepare_run.py`
    writes `skipped=true` and `reason=...` before returning 78
    (`prepare_run.py:246-252`).
  - Any other value: hard failure. The run ends before the sandbox, and
    `fullsend run` exits **1**.
- **On skip:** no sandbox, no agent, no validation and no post-script.
  `runAgent` returns `nil` (`run.go:1836-1848`), so **`fullsend run` exits
  0, not 78**. `run-fullsend.sh` then still runs lock release, which finds
  no record. The exit happens in both cases where `prepare_run` exits 78:
  when no candidate was discovered, and when nothing was acquired.

### 1.3 The agent (inside the sandbox)

- **Working directory:** `/sandbox/workspace/<basename TARGET_REPO_DIR>`. For
  CI this is `/sandbox/workspace/target`.
- **User:** `sandbox`, under the filesystem and network policy in
  `PR/.fullsend/shared/policy.yaml`.
- **Environment:** the sandbox does **not** inherit the host environment. It
  has the image's environment plus `/sandbox/workspace/.env`, which the
  launch sources (`bootstrapEnv`, `run.go:3637-3712`; `harnessEnvLines`,
  `run.go:3429-3445`). The `.env` sets, in order:
  1. `PATH=/usr/local/go/bin:$HOME/go/bin:$PATH:/sandbox/workspace/bin`,
     plus a read-only copy in `FULLSEND_RUNNER_PATH` (`run.go:3395-3425`).
  2. `CLAUDE_CONFIG_DIR=/sandbox/claude-config` (`FS/internal/runtime/claude.go:57,67-69`).
  3. `FULLSEND_OUTPUT_DIR=/sandbox/workspace/output`.
  4. `FULLSEND_TARGET_REPO_DIR=/sandbox/workspace/target`.
  5. `FULLSEND_ROLE='triage'` and `FULLSEND_SLUG='opendatahub-io-strat-creator'`
     (`strat-single.yaml:15-16`; `run.go:3316-3328`).
  6. `FULLSEND_OUTPUT_SCHEMA=/sandbox/workspace/.fullsend/output-schema.json`,
     an uploaded copy of `validation_loop.schema`, which is
     `shared/result.schema.json`.
  7. Every `/sandbox/workspace/.env.d/*.env` file, sourced. Here that is
     `gcp-vertex.env`, a `host_files` entry with `expand: true`. It is
     expanded on the host with shell-safe escaping (`run.go:3714-3738`), and
     its effect is described in 1.7.
  8. The `env.sandbox` exports, sorted, with reserved keys skipped
     (`run.go:3227-3249,3286-3314`):
     - `STRAT_MANAGED_RUN=1`;
     - `JIRA_SERVER`, `JIRA_USER` and `JIRA_TOKEN`;
     - `RFE_SKIP_BOOTSTRAP=1`;
     - `DISABLE_AUTOUPDATER=1`;
     - `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS=10`;
     - `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS`: `5400000` for single,
       `17700000` for batch;
     - `ANTHROPIC_DEFAULT_{SONNET,HAIKU,FABLE,OPUS}_MODEL=claude-opus-4-6`;
     - `CLAUDE_CODE_SUBAGENT_MODEL=claude-opus-4-6`

     (`strat-single.yaml:42-59`).
  9. The `PATH` restore.
  10. `/sandbox/workspace/.fullsend/iteration.env`, which exports
      `FULLSEND_TIMEOUT_MINUTES` (90 for single, 295 for batch),
      `FULLSEND_ITERATION_DEADLINE` (Unix seconds) and `TRACEPARENT`
      (`run.go:3370-3371,3489`).

  The sandbox has **no** `STRAT_STATE_DIR`, `STRAT_PUBLISH_DIR`,
  `STRAT_CREATOR_REF`, `RESULTS_*`, `ORG_PULSE_*` or `TARGET_REPO_DIR`.
- **Files placed in the sandbox:**
  - `/sandbox/workspace/bin/fullsend` and
    `/sandbox/workspace/bin/fullsend-check-output` (`run.go:2936-3033`);
  - `/sandbox/workspace/.env`, plus the `.env.d/` and `.security/`
    directories;
  - `/sandbox/workspace/.env.d/gcp-vertex.env`, expanded;
  - `/tmp/.gcp-credentials.json`, a copy of the host
    `$GOOGLE_APPLICATION_CREDENTIALS` file (`strat-single.yaml:20-25`);
  - `/sandbox/workspace/.fullsend/output-schema.json`;
  - `/sandbox/claude-config/agents/strat-single.md`, which is `prompt.md`
    with harness skills injected into its frontmatter, of which this harness
    has none (`claude.go:71-126`);
  - `/sandbox/claude-config/plugins/strat-pipeline/`, the copy of
    `<fullsend-dir>/plugins/strat-pipeline`, registered as an enabled
    plugin of a synthetic marketplace `claude-plugins-official`
    (`claude.go:540-600`);
  - `/sandbox/claude-config/hooks.json`, Fullsend's own security hooks.
    Security is enabled by default (`harness.go:246-251`), and this harness
    has no `security:` block.
- **Repository changes:** Fullsend appends `.agentready/` and
  `.fullsend-workspace/` to `.git/info/exclude` (`run.go:162-165,5613-5629`).
  The repository root has `CLAUDE.md` and no `AGENTS.md`, and
  `.fullsend/AGENTS.md` does not exist, so **no `AGENTS.md` or `CLAUDE.md`
  is injected** (`run.go:2222-2245`). This matters because both names are
  freshness inputs (`PR/scripts/strat_freshness.py:22-25`).
- **Exit and timeout:** `rt.Run` returns the Claude exit code. It returns an
  error only when `openshell exec` itself fails (`claude.go:172-224`). A
  transcript that ends with `is_error` can set `transcriptErrorOverride`
  (`run.go:2593-2608`). The timeout is `timeout_minutes`: 90 for single,
  295 for batch.

### 1.4 Validation (`validation_loop`)

| Field | strat-single and strat-batch |
| --- | --- |
| `script` | `shared/validate-output.sh` |
| `schema` | `shared/result.schema.json` |
| `max_iterations` | `1` (`fullsend-config.py:144-146` refuses any other value for trial jobs) |
| `feedback_mode` | `append`. With one iteration, the feedback is never injected into a prompt. It is only written to `iteration-1/validation-feedback.txt`, after redaction (`run.go:2449-2452,2503-2510,2807-2816`). |
| `preflight_check` | `python3 -c "import jsonschema, yaml, certifi, diff_match_patch"`, run before the pre-script (see 1.0) |

- **Command:** `exec.Command(<fullsend-dir>/shared/validate-output.sh)`,
  with stdout and stderr combined (`run.go:2788-2791`).
- **Working directory:** `<runDir>/iteration-1`. The script reads the
  relative path `output/agent-result.json` (`validate-output.sh:27`).
- **Environment** (`validationScriptEnv` and `validationEnv`,
  `run.go:5205-5232`): the inherited host environment with the deny-list
  applied, then `RunnerEnv`, then:
  - `TARGET_REPO_DIR=<hostRepositoryDownloadDir>`, the **downloaded,
    agent-writable** copy and not the trusted checkout;
  - `FULLSEND_RUN_DIR=<runDir>`;
  - `FULLSEND_OUTPUT_SCHEMA=<fullsend-dir>/shared/result.schema.json`, an
    absolute host path;
  - `PYTHONDONTWRITEBYTECODE=1`.

  OIDC and provider keys are stripped.
- **What the script does** (`validate-output.sh:8-58`):
  1. Fails when `output/agent-result.json` is missing.
  2. Fails when `TARGET_REPO_DIR` is unset or missing, or when the clone's
     HEAD differs from `STRAT_CREATOR_REF`.
  3. Runs the clone's `validate_result.py --result output/agent-result.json
     --repo $TARGET_REPO_DIR --schema $FULLSEND_OUTPUT_SCHEMA --run
     $STRAT_STATE_DIR/run.json`.
  4. If the result lists `deferred` entries, runs `capture_failure.py
     --deferred`.
  5. On **any** nonzero exit, its `EXIT` trap copies the downloaded
     repository's `artifacts/` and `tmp/`, plus the result, into
     `$STRAT_STATE_DIR/recovery/failed-*/` with a `manifest.json`
     (`validate-output.sh:15-26`, `capture_failure.py`).
- **On failure:**
  - The feedback file is written.
  - The **post-loop sweep reruns the script** with `TARGET_REPO_DIR=""`
    (`run.go:4061-4063`). It then fails again with "downloaded repository
    unavailable" or "not found", and its trap skips capture because
    `TARGET_REPO_DIR` is empty. The visible effect is that the script runs
    twice and captures once.
  - The post-script is skipped ("validation did not pass",
    `run.go:3569-3570`), and `fullsend run` exits **1**
    (`run.go:3535-3536`).
- **A nonzero agent exit does not decide the outcome when there is a
  `validation_loop`.** Validation still runs. If it passes,
  `runTerminalError` returns `nil` and the post-script runs, unless the
  transcript reported an error (`run.go:3530-3543,3568-3590`). If it fails,
  the result is exit 1, as above.

### 1.5 The post-script (`shared/post-strategy.sh`)

- **Gate:** it runs only when validation passed. It runs after the sandbox
  is deleted (`run.go:1936-1948`). `--no-post-script` would skip it.
- **Working directory:** `<runDir>` (`run.go:1986`).
- **Environment:** `childScriptEnv`, the same as the pre-script but without
  `FULLSEND_PRESCRIPT_OUTPUT`, plus the following (`run.go:5192-5198`,
  `2023-2047`):
  - `FULLSEND_OUTPUT_SCHEMA=<fullsend-dir>/shared/result.schema.json`.
  - `REPO_DIR=<hostRepositoryDownloadDir>`. It is empty if the download
    failed or the sweep validated an earlier iteration (`run.go:4032-4041`).
    The harness does not declare `REPO_DIR` itself; Fullsend's value wins.
  - `FULLSEND_VALIDATED_ITERATION_DIR=<runDir>/iteration-1/output`, absolute.
    The script reads `$FULLSEND_VALIDATED_ITERATION_DIR/agent-result.json`
    (`post-strategy.sh:25-26`).
  - `FULLSEND_AGENT_EXIT_REASON` and `FULLSEND_AGENT_EXIT_CODE`, only in
    their special cases.
  - `TARGET_REPO_DIR`, inherited as the **trusted** checkout.
  - `FULLSEND_RUN_DIR` is **not** set for the post-script.
    `post-strategy.sh:45` falls back to `$PWD`, which is `runDir`.
- **What it does** (`post-strategy.sh:15-122`):
  1. Requires the clone at `STRAT_CREATOR_REF`.
  2. Runs `fullsend-redact.py check` on the result.
  3. Requires `action == completed` and an existing `REPO_DIR`.
  4. Runs `flock` on `$PUBLISH_DIR/post.lock`.
  5. Runs `handoff.py REPO_DIR → $PUBLISH_DIR/handoff`, which copies the
     listed artifacts and `tmp/strat-progress.json`.
  6. Copies the handoff into `$TARGET_REPO_DIR/artifacts/`.
  7. Runs `prepare_publication.py`, which builds the report and
     `pipeline-data.json` under `$PUBLISH_DIR/bundle`. The label argument is
     `single-rfe`, or `pipeline-settings` for batch.
  8. If `RESULTS_REPO_URL` is set, clones and pushes the results, then sends
     to Org Pulse. Otherwise it prints "nothing pushed" and exits 0.
- **On failure:** `runErr` becomes "post-script ... failed", and `fullsend
  run` exits **1** (`run.go:2051-2055`). Lock release still runs in the
  wrapper.
- **`run-fullsend.sh` blanks** `RESULTS_REPO_URL`, `ORG_PULSE_URL` and
  `ORG_PULSE_API_TOKEN` unless `FULLSEND_PUBLISH=1`
  (`run-fullsend.sh:47-49,86-91`).

### 1.6 Cleanup and lock release

Lock release belongs to the CI wrapper, not to Fullsend. `run-fullsend.sh`
traps `EXIT` and turns `HUP`, `INT` and `TERM` into exits 129, 130 and 143
(`run-fullsend.sh:51-83`). Its cleanup:

1. Runs `$STRAT_STATE_DIR/strat-creator/.fullsend/shared/release-locks.sh
   $STRAT_STATE_DIR $TARGET_REPO_DIR`, but only if the clone exists and its
   HEAD equals `STRAT_CREATOR_REF`. Otherwise `release_rc=1`. The script
   uses only its first argument (`release-locks.sh:12`).
2. Copies `run.json`, `owned-rfe-ids.txt*` and `recovery/` into
   `$FULLSEND_OUTPUT_DIR/host-state/`.
3. Writes `$FULLSEND_OUTPUT_DIR/exit-status.json` as
   `{"run_exit":<rc>,"release_exit":<rc>}`.
4. Redacts the output tree.
5. Sets the final status to the first nonzero of `run_exit`,
   `release_exit` and `scrub_rc`.

`release-locks.sh` (`PR/.fullsend/shared/release-locks.sh:12-64`) works as
follows:

- With no record, it prints "no lock record" and exits 0. An empty record
  also exits 0.
- It validates each key against the type registry.
- It requires `owned-rfe-ids.txt.owner.json`.
- From an empty temporary directory, with `STRAT_EFFECTS_DIR` and
  `STRAT_RUN_ID` unset, it runs `lock_issues.py unlock --owner <owner>
  <key>` for each key.
- When every unlock succeeds, it renames the record to
  `owned-rfe-ids.txt.released`. When an unlock fails, the subshell's
  failure aborts the script under `set -e` before the rename, so the record
  stays live for a retry.

The README's minimal recipe is the same idea without the extra steps
(`PR/.fullsend/README.md:587-591`).

### 1.7 What `gcp-vertex.env` provides

`PR/.fullsend/shared/gcp-vertex.env:1-10` sets, inside the sandbox:

- `CLAUDE_CODE_USE_VERTEX=1`;
- `ANTHROPIC_VERTEX_PROJECT_ID`, `CLOUD_ML_REGION` and
  `GOOGLE_CLOUD_PROJECT`, expanded from the host;
- `GOOGLE_APPLICATION_CREDENTIALS=/tmp/.gcp-credentials.json`;
- `NO_GCE_CHECK=true` and `METADATA_SERVER_DETECTION=none`.

On the host side, `run-fullsend.sh:41-44,93-95` derives
`ANTHROPIC_VERTEX_PROJECT_ID`, `GOOGLE_CLOUD_PROJECT`, `CLOUD_ML_REGION` and
`GOOGLE_APPLICATION_CREDENTIALS`. It **unsets** `ANTHROPIC_API_KEY`,
`ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `ANTHROPIC_VERTEX_BASE_URL`,
`FULLSEND_MODEL`, `FULLSEND_FALLBACK_MODELS` and `FULLSEND_RUNTIME`, then
exports `CLAUDE_CODE_USE_VERTEX=1` and `DISABLE_AUTOUPDATER=1`. The
OpenShell `vertex-ai` provider and profile (`strat-single.yaml:87-91`) may
inject more credentials or routing into the sandbox. **Unverified**: the
provider YAML is remote and was not read.

---

## 2. How Fullsend invokes Claude

### 2.1 The command

`buildRunCommand` (`FS/internal/runtime/claude.go:387-476`) builds the
command below. It runs through `openshell` exec in the sandbox, with
`--output-dir`, `--model claude-opus-4-6`, `--effort high` and
`--debug=api,hooks` coming from `run-fullsend.sh:112-114`:

```sh
cd /sandbox/workspace/target \
  && <pin FULLSEND_CLAUDE_BIN=$(command -v claude)> \
  && . /sandbox/workspace/.env && unset -f claude \
  && unset LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT PYTHONPATH PYTHONHOME PYTHONSTARTUP NODE_OPTIONS NODE_PATH BUN_OPTIONS \
  && "$FULLSEND_CLAUDE_BIN" \
     --print --verbose --output-format stream-json \
     --settings '/sandbox/claude-config/hooks.json' \
     --debug-file '/sandbox/workspace/claude-debug.log' --debug 'api,hooks' \
     --model 'claude-opus-4-6' \
     --effort 'high' \
     --plugin-dir '/sandbox/claude-config/plugins/strat-pipeline' \
     --agent 'strat-single' \
     --dangerously-skip-permissions \
     'Run the agent task'
```

- **Prompt.** `prompt.md` is **not** passed as the user prompt. It becomes
  the agent definition `$CLAUDE_CONFIG_DIR/agents/strat-single.md`, and its
  frontmatter `name:` must equal the agent name (`claude.go:84-92`). It is
  selected with `--agent strat-single`. The user prompt is the constant
  `"Run the agent task"` (`FS/internal/runtime/runtime.go:60`). A
  validation-feedback prompt would replace that constant only on iteration
  2 or later, which `max_iterations: 1` never reaches. The prompt bodies of
  `strat-single/prompt.md` and `strat-batch/prompt.md` differ only in name
  and description.
- **Model and effort.** The harness `model: claude-opus-4-6` and
  `effort: high` are overridden by identical `--model` and `--effort`
  values. `config.yaml` defines no `models.aliases`, so the model is not
  remapped. No `--fallback-model` is passed.
- **Settings.** Security hooks go through `--settings
  /sandbox/claude-config/hooks.json`, used when security is enabled
  (`run.go:2547-2548`). Plugin marketplace state is in
  `$CLAUDE_CONFIG_DIR/settings.json` (`claude.go:478-490`).
- **Permissions and output.** `--dangerously-skip-permissions`, with
  `--print --verbose --output-format stream-json`. The stream is tee'd to
  `<iteration>/output.jsonl` (`claude.go:181-190`).
- **Plugin hooks.** These are the plugin's own hooks, which run inside
  Claude: `PR/.fullsend/plugins/strat-pipeline/hooks/hooks.json`.
  - `PreToolUse` runs `strat_freshness_guard.py` for `Workflow` and
    `Skill`, and `review_scope.py` for everything.
  - `PreToolUse` on `StructuredOutput` runs `refine_checkpoint_guard.py`
    and `strat_completion_guard.py`.
  - `PostToolUse` on `Bash` and `Skill` runs `review_composition.py hook`.
  - `SubagentStop` runs `review_scope.py`.
  - `SessionStart` runs `check_claude_runtime.py`, which **requires Claude
    Code `2.1.296` exactly** (`check_claude_runtime.py:9-16`).

### 2.2 `fullsend-check-output`

- **What it is.** A bash script embedded in the Fullsend binary at
  `FS/internal/scaffold/fullsend-repo/scripts/fullsend-check-output`.
  Fullsend uploads it to `/sandbox/workspace/bin/fullsend-check-output`,
  which is on the agent's `PATH` (`run.go:2995-3018`).
- **What it checks**, for `fullsend-check-output <file>`:
  - `FULLSEND_OUTPUT_SCHEMA` is set and the schema exists;
  - the file exists;
  - its basename equals `${FULLSEND_OUTPUT_FILE:-agent-result.json}`;
  - `python3 -c "import jsonschema"` works;
  - both files are valid JSON;
  - `jsonschema.validate` passes. It uses the default validator, so it does
    **not** pin Draft 2020-12 as `validate_result.py:96-104` does.
  - It prints `PASS:` or `FAIL:` and exits 0 or 1.
- **Where the prompt calls it.** Only on the failure path:
  `prompt.md:28-32` runs `strat_pipeline_state.py result --failed workflow`
  and then `fullsend-check-output "$FULLSEND_OUTPUT_DIR/agent-result.json"`.
  The script is a self-check only. Fullsend does not treat its exit as a
  gate.
- **What our wrapper must provide.** A verbatim copy of the v0.47.1 script.
  Extract it with `git -C checkouts.tmp/jctanner-fullsend-ai/fullsend show
  v0.47.1:internal/scaffold/fullsend-repo/scripts/fullsend-check-output`,
  check it in beside `run-strat.sh`, and copy it into a private `bin/`
  directory ahead of the image `PATH`. Also export `FULLSEND_OUTPUT_SCHEMA`
  to a copy of `result.schema.json` that the agent can read, and do not set
  `FULLSEND_OUTPUT_FILE`, as the harness does not.

---

## 3. What `validate_result.py` checks, and who produces each piece

`PR/.fullsend/shared/validate_result.py:286-326` runs from the host clone
(`ROOT` = `$STRAT_STATE_DIR/strat-creator`). It reads the downloaded
repository as data. It exits 0 only when every check passes. Each failure
prints a `FAIL:` line, followed by a final `FAIL: <RESUME hint>`.

| # | Check (file:line) | What must be true | Produced by |
| --- | --- | --- | --- |
| 1 | Schema (`94-104`, `293`) | Draft 2020-12 validation against `result.schema.json`. A failure here stops further checks. | `scripts/strat_pipeline_state.py result`, which runs `assemble` (`strat_pipeline_state.py:631-714`) and then `strat_pipeline_outcome.finalize` (`strat_pipeline_outcome.py:304-350`) and writes `$FULLSEND_OUTPUT_DIR/agent-result.json` |
| 2 | `action` (`295-298`) | `completed`. A `failed` result fails, and the agent may never return `skipped`. | `finalize`, which sets `failed` when the business checks fail |
| 3 | Freshness baseline (`300-309`) | `run.json` has `freshness`, and `tmp/strat-input.json["freshness"]` is identical. `strat_freshness.verify(repo, data, live=False, trusted_source=ROOT)` must pass: the same contract and run_id, the same `parameters` digest, the source trees (`scripts`, `config`, `workflows`, `types`, `.claude/skills`, `.claude/agents`, `.fullsend/{shared,plugins,strat-*}`, `CLAUDE.md`, `AGENTS.md`, `.claude/CLAUDE.md`, `.claude-plugin/plugin.json`, `hooks/hooks.json`) hash-identical to preparation, the architecture context identical, and the trusted clone's instructions identical (`strat_freshness.py:22-25,124-134,258-309`). `result.deferred` must equal `batch_deferred(repo, data, progress)`, which is a **live** Jira recheck. | `prepare_run.py:399-403`, through `strat_freshness.initialize(live=True)`. The fixture must **not** touch any source tree; `tmp/` and `artifacts/` are not hashed, nor are `__pycache__` and `.pyc` (`strat_freshness.py:100-105`). |
| 4 | Run record (`107-115`) | `run_id`, `mode`, `input_keys`, `acquired_keys` and `dry_run` equal `run.json`. Every host skip is reported. `architecture_context == "available"`. | Copied from `tmp/strat-input.json` by `assemble` |
| 5 | Keys (`118-128`) | Every key matches the run type's input or strategy pattern. For a same-ticket type, `strat == rfe`. | `record-create` pairs, from task frontmatter (`strat_pipeline_state.py:229-242`) |
| 6 | Coverage (`131-139`) | Every acquired key has a strategy, a skip or a deferral. Every strategy belongs to an acquired key. | `record-create` (`strat_pipeline_state.py:402-443`) |
| 7 | Create skips (`142-165`) | An agent-claimed skip must be in `run.json.expected_skips`. A key in `expected_skips` must not have a strategy. | `prepare_run.expected_create_skip` (`prepare_run.py:183-224`), from the type's `discovery.settings` |
| 8 | Progress (`168-199`) | `tmp/strat-progress.json` has the same `run_id`. `refine` and `review` are dicts, and `push` is a dict or null. Refine is recorded for each strategy not resuming at `review`, and review for each strategy. `push.strategies` covers the refined ones. A push recorded as skipped is allowed only in a dry run. | `strat_pipeline_state.py mark refine KEY`, `mark push [--skipped]` and `record-review KEY` |
| 9 | Artifacts (`216-254`) | Each listed path is a regular file without symlinks that the handoff allows (`handoff.py:20-44`). The list includes `strat-tasks/K.md` and `strat-reviews/K-review.md`. Task frontmatter has `strat_id == K` and `<source_field> == rfe`. The review frontmatter's `recommendation` and `needs_attention` match the claim and the score-derived verdict (`parse_results.compute_verdict`). `review_composition.verify_review` passes, and its manifest's review, scorer, role reports and provenance file are all listed. | The task comes from create and refine (`strategy-create` and `strategy-refine`, or the fixture through `scripts/frontmatter.py`). The review comes from `apply_scores.py` (provisional), then `review_composition.py begin` → PostToolUse `hook` captures → `compose`, which writes `K-review.md`, `K-review-provenance.json`, `K-review-{feasibility,testability,scope,architecture}.md` and `K-review-scorer.md` (`review_composition.py:90-281`). The listing is made by `assemble`. |
| 10 | Business completion receipt (`316-319`) | `strat_pipeline_outcome.verify_completion(repo, result_path)` (`strat_pipeline_outcome.py:353-390`). `tmp/strat-completion.json` has contract `strat-business-validation-v1` and the same run_id. Every input hash in it (`tmp/strat-input.json`, `tmp/strat-progress.json` and every listed artifact) is unchanged. The canonical result hash equals the file hash. `completion.receipt_id` and `check_exit` match. `action` is `completed` with `check_exit` 0. The deferrals are rechecked **live**. `_business_errors` is empty (`158-287`). That function requires task `status` Refined or Reviewed, a non-placeholder `## Strategy` section, refine and push timestamps, a review timestamp, `composition_session == manifest.session_id`, `manifest.workflow_run_id == run_id`, a comment matching `publish_review.review_comment()` if listed, and `completed_phases == [create, refine, push, review]`. | `strat_pipeline_state.py result` → `finalize`. This must be the **last** write, because any later change to a listed file breaks the receipt. |
| 11 | Jira readback (`257-283`, run only when `dry_run` is false and `JIRA_*` are set) | `find_strat_clones` contains the strategy (skipped for a same-ticket type). The strategy's labels include `compute_strat_labels("Reviewed", rec)` = `strat-creator-auto-created`, `strat-creator-auto-refined`, and `strat-creator-rubric-pass` or `strat-creator-needs-attention` (`artifact_utils.py:255-272`). `publish_review.verify_publication` passes: the verdict label is present and the opposite one absent, human gates are checked, the exact summary comment exists, and the exact review attachment exists (`publish_review.py:131-156`). | The `auto-refined` label comes from `push_refined_strategies.py:133`. The verdict label, comment and attachment come from `publish_review.py KEY` (`publish_review.py:96-109`). For the `rfe-strategy` type, the `auto-created` label comes from the `strategy-create` skill (`SKILL.md:374`). **For `initiative-strategy` nothing in PR #100 adds it** (see the surprises at the end). |

Live Jira dependencies, even in a dry run:

- `prepare_run` snapshots the live RFE or Initiative inputs (`jira_rfe`).
- `verify_completion` and `batch_deferred` recheck them, with `live=True`
  by default.
- The validator therefore needs `JIRA_*` and an unchanged ticket between
  preparation and validation, apart from the station's own labels and
  comments, which a same-ticket type excludes (`PR/.fullsend/README.md:605-613`).

---

## 4. Wrapper design for `run-strat.sh`

### 4.1 Placement and launch

The dashboard's script jobs accept an **image** script only under
`var/benchmarks/` (`BB/src/dashboard/job_scripts.py:15,53-58`;
`BB/scripts/run_script.sh:62-65`). A path such as `scripts/run-strat.sh` at
the Breadboard root can run only from a `repo`/`ref` clone. There are two
options:

- put the script under `var/benchmarks/<name>/scripts/run-strat.sh`, as
  `strat-workflow` does; or
- launch it with `script: {repo, ref, path}` from a github.local mirror of
  Breadboard.

`run_script.sh` already provides the following, which the wrapper relies
on:

- the CA, Claude settings for Vertex, MLflow, OTel, strace and the model
  environment (`run_script.sh:83-90`);
- `PIPELINE_TMP_DIR`, `JOB_ARTIFACT_DIR=/app/artifacts/scripts/<job>` and
  `PIPELINE_JOB_NAME`;
- `FULLSEND_OUTPUT_DIR=$JOB_ARTIFACT_DIR/output`, which the wrapper must
  treat as the **host** output root only and never hand to the agent;
- `JIRA_*`, `CLAUDE_CODE_USE_VERTEX`, `CLOUD_ML_REGION`,
  `ANTHROPIC_VERTEX_PROJECT_ID` and `GOOGLE_APPLICATION_CREDENTIALS`;
- `ANTHROPIC_VERTEX_BASE_URL` and `GOOGLE_CLOUD_PROJECT` when the relay is
  configured;
- `extra_env` (`BB/src/dashboard/k8s_orchestrator.py:466-590`).

The image is `pipeline-agent:latest`, with an 8 Gi and 2 CPU limit
(`k8s_orchestrator.py:437-454`).

### 4.2 Arguments and inputs

`run-strat.sh strat-single|strat-batch`. The ticket is `RFE_KEY` for single.

| Variable | Meaning |
| --- | --- |
| `STRAT_TYPE` | Empty for `rfe-strategy`, or `initiative-strategy` |
| `STRAT_CREATOR_REPO` and `STRAT_CREATOR_REF` | The github.local mirror and a 40-character SHA |
| `STRAT_DRY_RUN` | `0` for the emulator in Phase 3 |
| `BATCH_SIZE`, `BATCH_OFFSET` and `BATCH_EXPECTED_KEYS` | Batch only |
| `STRAT_ARCHITECTURE_CONTEXT_PATH` | The architecture-context snapshot |
| `RESULTS_*` and `ORG_PULSE_*` | Normally empty |
| `STRAT_CLAUDE_BIN` | Default `claude`; R1 and R2 point it at the stub |

### 4.3 Layout

The layout mirrors the sandbox and keeps host and agent state apart. The
root is `W=$PIPELINE_TMP_DIR/run-strat/$STRAT_RUN_ID`.

| Path | Use |
| --- | --- |
| `$W/target/` | `TARGET_REPO_DIR`: the trusted clone at `STRAT_CREATOR_REF`, as in `fullsend-config.py:190-201` |
| `$W/state/` | `STRAT_STATE_DIR`, host only |
| `$W/publish/` | `STRAT_PUBLISH_DIR` |
| `$W/runtime/` | The `--fullsend-dir` analogue: a copy of `$W/target/.fullsend` without `ci/`, `README.md`, `config.yaml`, `fleet-entry.example.yaml` or `__pycache__`. Scripts are executed from here. |
| `$W/runs/<run>/iteration-1/output/` | The agent's output, the extracted analogue, plus `output.jsonl`, `claude-stderr.log` and `validation-feedback.txt` |
| `$W/sandbox/workspace/target/` | The agent's copy of the repository, taken after the pre-script |
| `$W/sandbox/workspace/output/` | The agent's `FULLSEND_OUTPUT_DIR` |
| `$W/sandbox/workspace/bin/fullsend-check-output` | The self-check script |
| `$W/sandbox/workspace/.env.d/gcp-vertex.env` | The expanded Vertex settings |
| `$W/sandbox/workspace/.fullsend/output-schema.json` | The schema copy for the agent |
| `$W/sandbox/workspace/.fullsend/iteration.env` | The iteration deadline file |
| `$W/sandbox/claude-config/` | The agent's `CLAUDE_CONFIG_DIR`, with `agents/strat-<mode>.md` and `plugins/strat-pipeline/` |
| `$W/sandbox/tmp/.gcp-credentials.json` | The credentials copy (the analogue of `/tmp/.gcp-credentials.json`; see step 6) |
| `$W/download/target/` | The `hostRepositoryDownloadDir` analogue |

### 4.4 Ordered steps

1. **Bad arguments:** exit 2. Install `trap cleanup EXIT` and the `HUP`,
   `INT` and `TERM` traps as in `run-fullsend.sh:80-83`. Run `set +x` and
   `umask 077`.
2. **Defaults** as `run-fullsend.sh:16-49`:
   - `STRAT_MODE`;
   - `STRAT_DRY_RUN` default `1`;
   - `BATCH_SIZE=10` and `BATCH_OFFSET=0`;
   - `STRAT_RUN_ID=${PIPELINE_JOB_NAME}`, checked against the run-id
     pattern;
   - `BATCH_EXPECTED_KEYS=` and `STRAT_PREVIOUS_PROGRESS=` unless the
     test sets them.

   **Deviation:** keep `ANTHROPIC_VERTEX_BASE_URL` and
   `GOOGLE_CLOUD_PROJECT` for the relay, rather than unsetting them.
3. **Clone** `$W/target` at the reference and verify HEAD. Build
   `$W/runtime` from it.
4. **Check environment references:** every name referenced in the
   harness's `env.runner`, `env.sandbox` and `host_files` must be *set*.
   Fail with exit 1 when one is unset, as Fullsend does (`harness.go:744-789`).
   The cheapest way is to parse `<runtime>/strat-<mode>/strat-<mode>.yaml`
   with `yaml` and evaluate each `${VAR}`. **Expand** `env.runner` into a
   `RUNNER_ENV` array.
5. **Preflight:** run `sh -c '<preflight_check>'`. On failure, exit 1, with
   no pre-script and no lock.
6. **Pre-script.** Create `PRE_OUT=$(mktemp $W/runs/<run>/prescript-XXXX.out)`.
   Run it as:

   ```sh
   env -u JIRA_TOKEN -u JIRA_USER_EMAIL "${RUNNER_ENV[@]}" \
     TARGET_REPO_DIR=$W/target PYTHONDONTWRITEBYTECODE=1 \
     FULLSEND_PRESCRIPT_OUTPUT=$PRE_OUT \
     bash $W/runtime/shared/pre-strategy.sh
   ```

   The working directory is the job's: `$SCRIPT_ROOT`, which is not
   important. Then:
   - **78**, or the output file says `skipped=true`: record `pre_skipped`
     and the reason, then go to the cleanup with **run status 0**. A
     malformed output file on exit 0 means run status 1.
   - **Other nonzero:** run status 1, then cleanup.
7. **Stage the sandbox analogue:**
   - **Repository:** `cp -a $W/target/. $W/sandbox/workspace/target/`, then
     append `.agentready/` and `.fullsend-workspace/` to that copy's
     `.git/info/exclude`.
   - **Vertex settings:** expand `$W/runtime/shared/gcp-vertex.env` with
     the host values, with `$`, backquote, backslash and double quote
     escaped, into `.env.d/gcp-vertex.env`. Copy the host
     `$GOOGLE_APPLICATION_CREDENTIALS` to `$W/sandbox/tmp/.gcp-credentials.json`.
     **Deviation:** in a shared pod, `/tmp/.gcp-credentials.json` is not
     private. Either use `/tmp` or override `GOOGLE_APPLICATION_CREDENTIALS`
     after sourcing the file, and record which.
   - **Schema:** copy the schema to `.fullsend/output-schema.json`.
   - **Self-check:** copy the v0.47.1 `fullsend-check-output` into `bin/`
     and make it executable.
   - **Claude configuration:** create `claude-config/agents/strat-<mode>.md`
     from `$W/runtime/strat-<mode>/prompt.md`, unchanged, and
     `claude-config/plugins/strat-pipeline/` from
     `$W/runtime/plugins/strat-pipeline`. **Never** write the agent into the
     repository's `.claude/agents`: it is a freshness source tree, so
     validation would fail.
   - **Iteration file:** write `.fullsend/iteration.env` with
     `FULLSEND_TIMEOUT_MINUTES` (90 or 295), `FULLSEND_ITERATION_DEADLINE`
     and `TRACEPARENT`.
8. **Agent.** Build a clean environment with `env -i` containing:
   - `HOME`, `USER` and `LANG`;
   - `PATH=<image PATH>:$W/sandbox/workspace/bin`;
   - `CLAUDE_CONFIG_DIR=$W/sandbox/claude-config`;
   - `FULLSEND_OUTPUT_DIR=$W/sandbox/workspace/output`;
   - `FULLSEND_TARGET_REPO_DIR=$W/sandbox/workspace/target`;
   - `FULLSEND_ROLE=triage` and `FULLSEND_SLUG=opendatahub-io-strat-creator`;
   - `FULLSEND_OUTPUT_SCHEMA=$W/sandbox/workspace/.fullsend/output-schema.json`;
   - the sourced `.env.d/*.env`;
   - the `env.sandbox` values;
   - the `iteration.env` values;
   - the relay and telemetry variables, as a documented **deviation**:
     `ANTHROPIC_VERTEX_BASE_URL`, `OTEL_*`, `CLAUDE_CODE_ENABLE_TELEMETRY`,
     `MLFLOW_*` and CA variables.

   Pass **no** `STRAT_STATE_DIR`, `STRAT_PUBLISH_DIR`, `STRAT_CREATOR_*`,
   `RESULTS_*`, `ORG_PULSE_*` or `TARGET_REPO_DIR`. Unset the loader
   variables. From `$W/sandbox/workspace/target`, run:

   ```sh
   timeout $((T*60)) "$STRAT_CLAUDE_BIN" --print --verbose --output-format stream-json \
     --model claude-opus-4-6 --effort high \
     --plugin-dir "$W/sandbox/claude-config/plugins/strat-pipeline" \
     --agent strat-<mode> --dangerously-skip-permissions 'Run the agent task' \
     > iteration-1/output.jsonl 2> iteration-1/claude-stderr.log
   ```

   Tee the output to the log as well. Add `--debug-file iteration-1/claude-debug.log
   --debug api,hooks` to match `--debug=api,hooks`. Fullsend's security
   `--settings hooks.json` is not reproduced (see section 6). Record
   `claude_rc`. **It does not decide the run** (see 1.4).
9. **Extract:** copy `$W/sandbox/workspace/output/.` to
   `iteration-1/output/`, then `cp -a $W/sandbox/workspace/target/.
   $W/download/target/`, the analogue of `SafeDownload`. Its exact
   sanitisation is **unverified**.
10. **Validate.** From `iteration-1/`, run:

    ```sh
    env -u JIRA_TOKEN -u JIRA_USER_EMAIL "${RUNNER_ENV[@]}" \
      TARGET_REPO_DIR=$W/download/target \
      FULLSEND_RUN_DIR=$W/runs/<run> \
      FULLSEND_OUTPUT_SCHEMA=$W/runtime/shared/result.schema.json \
      PYTHONDONTWRITEBYTECODE=1 \
      bash $W/runtime/shared/validate-output.sh
    ```

    Capture the combined output to `validation.txt`.
    - On failure, write `validation-feedback.txt`, then **rerun once with
      `TARGET_REPO_DIR=`** (the sweep). If that unexpectedly passes,
      `REPO_DIR` must be empty for the post-script.
    - Set `validation_passed`.
11. **Post-script**, only when validation passed. From `$W/runs/<run>`, run:

    ```sh
    env -u JIRA_TOKEN -u JIRA_USER_EMAIL "${RUNNER_ENV[@]}" \
      TARGET_REPO_DIR=$W/target REPO_DIR=$W/download/target \
      FULLSEND_VALIDATED_ITERATION_DIR=$W/runs/<run>/iteration-1/output \
      FULLSEND_OUTPUT_SCHEMA=... PYTHONDONTWRITEBYTECODE=1 \
      bash $W/runtime/shared/post-strategy.sh
    ```

    Record `post_rc`.
12. **Run status**, as Fullsend computes it:
    - 0 on a pre-script skip;
    - 1 if the preflight or pre-script failed;
    - 1 if validation failed;
    - 1 if the post-script failed;
    - 1 on a timeout with failed validation;
    - otherwise 0.
13. **Cleanup**, always, from the trap:
    1. If `$W/state/strat-creator` exists at the reference, run
       `bash $W/state/strat-creator/.fullsend/shared/release-locks.sh
       $W/state` and record `release_rc`. Otherwise set `release_rc=1`
       with "unverified host clone".
    2. Copy `run.json`, `owned-rfe-ids.txt*`, `recovery/`, the iteration
       directory, `$W/download/target/{tmp,artifacts}`, `$W/publish` and
       `$W/target/artifacts` into `$JOB_ARTIFACT_DIR`.
    3. Write `exit-status.json` as `{"run_exit","release_exit"}`, plus
       `run-summary.json` with `pre_rc`, `pre_skipped`, `claude_rc`,
       `validate_rc`, `post_rc`, `release_rc` and `exit`.
    4. Exit with `run_exit`, or with `release_exit` when the run succeeded.

### 4.5 Differences from `var/benchmarks/strat-workflow/scripts/run-workflow.sh`

| `run-workflow.sh` (PR #83) | `run-strat.sh` (contract) |
| --- | --- |
| Launches the slash command directly, `/strat-pipeline:strat-pipeline`, with no agent definition (`run-workflow.sh:206-210`) | `--agent strat-<mode>` from `prompt.md`, prompt `Run the agent task` |
| The agent runs in `TARGET_REPO_DIR`, and `REPO_DIR=TARGET_REPO_DIR` (`:75-76`) | Separate trusted (`target/`), agent (`sandbox/workspace/target/`) and downloaded (`download/target/`) trees, with validation on the download and post on both |
| The agent inherits the whole job environment, including `STRAT_STATE_DIR` and secrets | A clean agent environment: `env.sandbox`, `.env.d` and the `FULLSEND_*` variables only |
| No `env.sandbox`: `STRAT_MANAGED_RUN`, the model pins and `WORKFLOW_MAX_CONCURRENT_AGENTS` are not set, and the background-wait ceiling defaults to 30 minutes (`:194-198`) | Exactly the harness `env.sandbox`, with a ceiling of 5400000 or 17700000 |
| No `fullsend-check-output`, no `FULLSEND_OUTPUT_SCHEMA` for the agent, and no `FULLSEND_PRESCRIPT_OUTPUT` | All three provided |
| Runs `pre-strategy.sh` from the target checkout (`:173`) | Runs it from the runtime copy, the same commit |
| Exits **78** on a pre-script skip (`:175-177`) | Run status **0** on a skip, as `fullsend run` does |
| The final status puts **claude's exit first** (`:228`) | Claude's exit is recorded but not decisive; the validator decides, then the post-script, then release |
| Validation runs from `$RUN_OUT` with the schema from the clone (`:217-218`), once | Runs from `iteration-1/` with the runtime schema, plus the rerun sweep on failure |
| The post-script runs from `$OUT` (`:224`); `STRAT_PUBLISH_DIR=$OUT/publish` | Runs from `runDir`; `STRAT_PUBLISH_DIR` is private |
| No preflight check and no check of environment references | Both reproduced |
| Pins PR #83 `6b78355`, uses `ANTHROPIC_MODEL` from the job, and has mixed-state and native-capture extras | PR #100 or base references, and `--model claude-opus-4-6` per the harness, unless the plan's relay setup changes it |

---

## 5. R1 and R2 test cases (stub `claude`, no model)

### 5.0 Common setup

- **Stub:** `STRAT_CLAUDE_BIN=<stub-claude>`. The stub records its argv,
  environment and working directory to a marker file, so the agent contract
  in 1.3 and 2.1 can be asserted. It then runs the case's action and exits
  with the case's code. It writes no stream-json, so the transcript-error
  override never applies.
- **Settings:** `STRAT_TYPE=initiative-strategy`, `strat-single`,
  `STRAT_DRY_RUN=0`, the Jira emulator, and an empty `RESULTS_REPO_URL`.
- **Seed** one RHAISTRAT `Initiative`, `RHAISTRAT-<n>`, that passes
  `config/initiative-settings.yaml`:
  - issue type `Initiative`;
  - status not `Closed` or `Resolved`;
  - label `initiative-autofix-rubric-pass`;
  - no `strat-creator-*` gate, lock or owner labels;
  - no `<KEY>-strategy.md` attachment.

  The result is `resume_points` of `create` and `expected_skips: []`
  (`prepare_run.py:154-224`).
- **Lock assertions**, for every case where the pre-script acquired a lock:
  - afterwards the Initiative has **no** `strat-creator-processing` label
    and **no** `strat-creator-owner-*` label;
  - `$STRAT_STATE_DIR/owned-rfe-ids.txt` is absent;
  - `owned-rfe-ids.txt.released` and `owned-rfe-ids.txt.owner.json` exist;
  - `release_rc` is 0;
  - the log contains `release-locks: releasing RHAISTRAT-<n>`.

### 5.1 R1: success with the production validator

The fixture producer runs inside the stub with the agent environment. Its
working directory is the agent copy. Its key is
`tmp/strat-input.json.acquired_keys[0]`. It uses only strat-creator's own
helpers, from the agent copy for sandbox-side steps, as the real skills do.
Every step must exit 0. The producer is a test script kept **outside** the
repository, so no source tree is touched.

1. Confirm the start state:
   - `python3 scripts/strat_pipeline_state.py completion-status` reports
     `work_complete: false`.
   - `python3 scripts/strat_pipeline_state.py read` agrees with the
     prepared input.
2. **Create.** This follows the same-ticket path of `strategy-create`
   (`.claude/skills/strategy-create/SKILL.md:31-66`):
   1. Run `python3 scripts/fetch_issue.py K --fields summary,description,priority,labels,status --markdown`
      and write `artifacts/strat-originals/K.md`. Run `fetch_issue.py K
      --fields comment --markdown` and write
      `artifacts/strat-originals/K-comments.md`. The exact Step 4 and 4a
      layout is **unverified**. Any regular file satisfies the review scope
      and freshness checks, provided it is not changed afterwards.
   2. Write `artifacts/strat-tasks/K.md` with:
      - `## Business Need (from Initiative)`, followed by the description,
        verbatim;
      - `## Strategy (AI Generated by Agentic SDLC Pipeline)`, using the
        template;
      - `## Staff Engineer / SME Input`, using the template.
   3. Set the frontmatter with `python3 scripts/frontmatter.py set
      artifacts/strat-tasks/K.md strat_id=K title="<summary>"
      source_initiative=K jira_key=K priority=<priority> status=Draft
      type=initiative-strategy`. Check the field list with `frontmatter.py
      schema initiative-strategy-task`. The required fields are
      **unverified**.
   4. Run `python3 scripts/strat_pipeline_state.py record-create`. Expect
      the strategy `{"rfe":"K","strat":"K"}` and `pending: []`.
3. **Refine.**
   1. Replace the Strategy section with fixed text that names no other
      ticket key.
   2. Run `frontmatter.py set ... status=Refined`.
   3. Run `python3 scripts/strat_pipeline_state.py mark refine K`.
   4. `refine-status` should report `refined: [K]`.
   5. Do not edit the Staff section. `record` runs `verify_staff` against
      live Jira (`strat_freshness.py:369-395`). With no strategy attachment,
      the empty-template equivalence is **unverified**, and R1 is the test
      of it.
4. **Push.** Run `python3 scripts/push_refined_strategies.py`. It uploads
   the `K-strategy.md` attachment and adds `strat-creator-auto-refined`
   (`push_refined_strategies.py:86,133`). Then run
   `python3 scripts/strat_pipeline_state.py mark push`.
5. **Score.** Run `python3 scripts/strat_pipeline_state.py prepare-reviews`
   and expect `reviewed: []`. Write `tmp/strat-assess/K/K.result.md` with a
   score table that `parse_results.extract_scores` reads
   (`scripts/assess-strat/parse_results.py:53-...`), for example
   `| Feasibility | 2/2 | ok |` for each of the four criteria, giving a
   total of 8 and **approve**.
6. **Review.** This follows `strategy-review` Steps 5–8 with
   `--scores-from tmp/strat-assess/K`
   (`.claude/skills/strategy-review/SKILL.md:170-268`):
   1. Run `python3 scripts/assess-strat/parse_results.py tmp/strat-assess/K/`.
   2. Run `python3 scripts/apply_scores.py tmp/strat-assess/K/scores.csv
      --review-dir artifacts/strat-reviews --result-dir tmp/strat-assess/K`.
      This writes the provisional `K-review.md` with scores and the
      decision.
   3. Run `python3 scripts/review_composition.py begin K --scorer-result
      tmp/strat-assess/K/K.result.md` and keep its JSON line.
   4. Bind the session owner. Without Claude, the fixture pipes
      a synthetic event to the **plugin's** hook, the same command
      `hooks.json` runs:

      ```sh
      echo '<event>' | python3 <plugin>/scripts/review_composition.py hook
      ```

      The event is:

      ```json
      {"hook_event_name":"PostToolUse","cwd":"<repo>","tool_name":"Bash",
       "tool_response":{"stdout":"<begin JSON>"},
       "session_id":"fixture-session","agent_id":"fixture-agent"}
      ```

      The hook code is at `review_composition.py:134-160`.
   5. For each role in `feasibility`, `testability`, `scope` and
      `architecture`, pipe a captured Skill event:

      ```json
      {"hook_event_name":"PostToolUse","cwd":"<repo>","tool_name":"Skill",
       "tool_input":{"skill":"strategy-<role>-review","args":"K"},
       "tool_response":{"success":true,"status":"forked","agentId":"fixture-<role>",
                        "commandName":"strategy-<role>-review",
                        "result":"### K: <title>\n\n**Recommendation**: approve\n\n<text>"},
       "session_id":"fixture-session","agent_id":"fixture-agent",
       "tool_use_id":"toolu_fixture_<role>"}
      ```

      The report must have exactly one `### K:` heading, contain no other
      strategy key, and give one consistent `**Recommendation**`
      (`review_scope.py:173-185`; `review_composition.py:61-73,162-199`).
   6. Run `python3 scripts/review_composition.py compose K`, then
      `python3 scripts/review_composition.py verify K`.
   7. Run `python3 scripts/publish_review.py K`. This posts the
      `[Strat Creator]` summary comment, attaches `K-review.md`, and adds
      `strat-creator-rubric-pass` (`publish_review.py:96-109`).
   8. Run `python3 scripts/strat_pipeline_state.py record-review K`. It
      checks `verify_publication` live.
7. **Result.** Run `python3 scripts/strat_pipeline_state.py result`. It
   writes `$FULLSEND_OUTPUT_DIR/agent-result.json` and
   `tmp/strat-completion.json`. Then:
   - `completion-status` must report `work_complete: true`;
   - `fullsend-check-output "$FULLSEND_OUTPUT_DIR/agent-result.json"` must
     print `PASS`. This is not a gate, but it checks that the self-check
     wiring works.
8. Exit 0.

**Expected outcome:**

- Preflight, pre-script, stub, validation and post-script run in order.
- `validation.txt` ends with `PASS: result matches the run record,
  progress, artifacts and scores`.
- The post-script runs: `$STRAT_PUBLISH_DIR/handoff` and `bundle/` exist,
  `$TARGET_REPO_DIR/artifacts/strat-tasks/K.md` exists, and the log shows
  "nothing pushed".
- The run status is 0 and the lock assertions hold.
- The Initiative keeps `strat-creator-auto-refined`,
  `strat-creator-rubric-pass`, the comment and the attachments.

**Expected blocker to confirm first.** Check 11 requires
`strat-creator-auto-created` on the strategy ticket, and for
`initiative-strategy` nothing in PR #100 adds it:

- the same-ticket create path says "no provenance label (Step 6)"
  (`SKILL.md:66`);
- `lock_issues.lock_owned` adds only the processing and owner labels;
- `push_refined_strategies` adds only `auto-refined`.

A live Initiative run is therefore expected to fail validation with
`RHAISTRAT-<n> is missing Jira label(s) strat-creator-auto-created`. This is
**unverified until R1 runs**. Run R1 once unseeded to record the
behaviour as a finding. Then decide whether R1 seeds that label to qualify
the remaining contract. Seeding it does not affect gating:
`prepare_run.py:68-73,157-170` checks neither label.

**Hook-side checks not exercised.** Because the stub is not Claude, the
plugin's hook-side checks never run in R1: the freshness guard, the review
scope guard, the completion guard and the runtime version check. They belong
to Phase 3.

### 5.2 R2: failure paths (wrapper mechanics)

| Case | Setup | Stub runs? | Validation | Post-script | Run status (as `fullsend run`) | Lock assertions |
| --- | --- | --- | --- | --- | --- | --- |
| **R2a** exit 78 | Seed the Initiative with `strat-creator-rubric-pass`, a gate label. `resume_point` then skips, nothing is acquired, `run.json` is written, `tmp/strat-input.json` is absent, and the pre-script output file holds `skipped=true` and `reason=...` (`prepare_run.py:166-168,401-402`). | **No**; the stub marker is absent | Not run | Not run | **0**. `run-workflow.sh` would give 78. | No record. Release prints `release-locks: no lock record` with rc 0. The ticket's labels are unchanged: no processing or owner label was ever added. |
| **R2b** missing `agent-result.json` | The stub exits 0 and writes nothing to `FULLSEND_OUTPUT_DIR`. One variant runs the R1 fixture through step 6 but not `result`. | Yes | Fails: `FAIL: output/agent-result.json not found ...` (`validate-output.sh:29-35`), then runs again (the sweep) | Not run: `$STRAT_PUBLISH_DIR/handoff` is absent | **1** | Locks released; `$STRAT_STATE_DIR/recovery/failed-*/manifest.json` exists |
| **R2c** schema-invalid result | The stub writes `{"action":"completed"}` to `$FULLSEND_OUTPUT_DIR/agent-result.json`. A sub-variant writes non-JSON and expects `agent-result.json is unreadable`. | Yes | Fails with `FAIL: schema: (root): 'mode' is a required property` and similar lines, then the `RESUME` line (`validate_result.py:94-104,339-342`) | Not run | **1** | Released; recovery capture includes `agent-result.json` |
| **R2d** nonzero stub exit | **d1:** the stub exits 3 with no result. **d2:** the stub runs the full R1 fixture, then exits 3. | Yes | **d1:** fails, as R2b. **d2:** **passes** | **d1:** not run. **d2:** **runs** | **d1: 1. d2: 0.** A nonzero agent exit does not fail a run with a `validation_loop` (`run.go:3530-3543,3568-3590`). Record `claude_rc=3` in `run-summary.json`. | Released in both |
| **R2e** failing post-script | The R1 fixture. Make `STRAT_PUBLISH_DIR` a regular file (`: > $W/publish-file; STRAT_PUBLISH_DIR=$W/publish-file`). `mkdir -p` at `post-strategy.sh:49` then fails, which is deterministic and needs no network. An alternative is `RESULTS_REPO_URL=https://github.local/none/none.git` with a dummy token, which fails in `clone-data-repo.sh`. | Yes | Passes | Runs and fails nonzero | **1** (`run.go:2051-2055`) | Released. In the alternative trigger, `$TARGET_REPO_DIR/artifacts` is already populated, because the handoff happens before the failure point. |

Every R2 case also checks two things:

- the stub marker shows the agent contract: the working directory, the
  absence of `STRAT_STATE_DIR` and `TARGET_REPO_DIR`, `FULLSEND_OUTPUT_DIR`
  pointing at the sandbox output, `fullsend-check-output` on `PATH`, and the
  argv in 2.1;
- the post-script never ran when validation failed. Use the absence of the
  post log marker and of `$STRAT_PUBLISH_DIR/handoff`.

An optional **R2f** covers a pre-script hard failure, for example a
non-40-character `STRAT_CREATOR_REF`. It expects status 1, no stub and no
validation. Cleanup finds no clone, so it skips release with
`release_rc=1`, as in `run-fullsend.sh:62-63`. There are no locks.

---

## 6. What is lost by not using Fullsend

- **The OpenShell sandbox.**
  - The process runs as `sandbox:sandbox`.
  - Landlock and the filesystem policy are absent: `/usr`, `/etc` and
    others read-only, read-write only for `/sandbox`, `/tmp` and
    `/dev/null` (`PR/.fullsend/shared/policy.yaml:10-18`).
  - The agent cannot reach host state. In our job, the trusted clone,
    `STRAT_STATE_DIR` and the lock record are on the same filesystem and
    under the same user as the agent. Isolation becomes environment hygiene
    only.
- **The network policy.**
  - The sandbox allows only `redhat.atlassian.net:443` and
    `api.media.atlassian.com:443`, for `python3*` binaries
    (`policy.yaml:20-38`), plus the pinned Vertex provider.
  - The job pod reaches every cluster service.
  - Under real Fullsend this policy would also **block the jira.local
    emulator**, so a Fullsend-on-emulator run would need its own policy.
- **The mint role and token.** `role: triage` and the minted tokens for the
  pre-script, sandbox and post-script stages are not reproduced
  (`run.go:1780,1976`). This harness never writes to GitHub, so the loss is
  mostly unobservable.
- **The OpenShell provider and profile.** The `vertex-ai` provider and the
  `fullsend-vertex-ai` profile, pinned by sha256, are not reproduced. How
  they deliver credentials is **unverified**. They are replaced by
  Breadboard's Model Relay environment.
- **Plugin upload, registration and scan.**
  - Fullsend registers the plugin in a synthetic `claude-plugins-official`
    marketplace with `enabledPlugins`.
  - It runs `scanRuntimeContent` on the agent and plugin content
    (`run.go:2181-2186`).
  - It runs a pre-agent context scan and a post-agent output scan, and
    verifies the security findings chain (`run.go:2307-2349,2871-2900`).
  - It installs its own security `hooks.json` through `--settings`.
  - We use only `--plugin-dir`.
- **`host_files`.** The `expand: true` escaping, the destination checks and
  the `/bin/` chmod are reimplemented, not reused. The credential lands on a
  shared pod filesystem rather than in a private sandbox `/tmp`.
- **The sandbox image.** The image is pinned by digest, with Claude Code
  `2.1.296`. On the latest-Claude image, the plugin's `SessionStart` hook
  refuses to start (`check_claude_runtime.py:9`). This is the reason for
  the plan's two lanes.
- **Other runner behaviour.**
  - Transcript extraction, `metrics.json`, OTel spans and status
    notifications.
  - `GITHUB_OUTPUT` relay of the pre-script outputs.
  - The 90%-of-budget timeout classification, and killing stray
    processes.
  - Feedback redaction and Unicode sanitising. These do not matter with
    `max_iterations: 1`.
  - The deny-list stripping of OIDC and provider keys. Only `JIRA_TOKEN`
    and `JIRA_USER_EMAIL` are mirrored.
  - The `SafeDownload` sanitisation, which is **unverified**.
  - Harness resolution and pinning from `config.yaml`, with
    `fullsend-config.py verify_consumer` checking the harness sha256
    against the remote URL. In our wrapper the local checkout at the
    reference stands in for it.
  - `fullsend-redact.py` on the CI streams and output tree. This is
    optional, but post-strategy and `prepare_publication` still run its
    `check` mode themselves.

---

## Surprises and open points

1. **A pre-script exit 78 makes `fullsend run` exit 0**, not 78
   (`run.go:1836-1848`). `run-workflow.sh` propagates 78.
2. **A nonzero agent exit does not fail a run that has a
   `validation_loop`.** When validation passes, the post-script runs and
   the run exits 0. `run-workflow.sh` makes claude's exit decisive.
3. **`prompt.md` is an agent definition** (`--agent strat-single`). The
   user prompt is the literal `Run the agent task`.
4. **Validation sees the downloaded copy as `TARGET_REPO_DIR`. The
   post-script sees the trusted checkout as `TARGET_REPO_DIR` and the copy
   as `REPO_DIR`.** On failure, the validator runs a second time with
   `TARGET_REPO_DIR` empty.
5. **`initiative-strategy` live validation is expected to fail** because
   nothing adds the `strat-creator-auto-created` label that check 11
   requires (**unverified**, see 5.1).
6. **Freshness pins `.claude/agents`, `.claude/skills`, `CLAUDE.md` and
   `AGENTS.md` in the repository.** Anything the wrapper puts there breaks
   validation. The agent definition, plugin and settings must live in a
   separate `CLAUDE_CONFIG_DIR`.
7. **Lock release has two different recipes.** `run-fullsend.sh` passes a
   second argument that `release-locks.sh` ignores. The README's minimal
   recipe does not check the clone's HEAD before calling release, while
   `run-fullsend.sh` does.
8. **Breadboard script jobs launch image scripts only under
   `var/benchmarks/`.** The plan's `scripts/run-strat.sh` path needs a
   repository-and-reference launch or a move.
