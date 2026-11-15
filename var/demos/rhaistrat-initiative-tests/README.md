# rhaistrat-initiative-tests

Tests of strat-creator PR #100's `initiative-strategy` work type: strategies
written on RHAISTRAT Initiatives. They run beside the existing RFE → Feature
flow, between rfe-creator upstream and epic-creator downstream. Every test
runs as a markovd run, against the local Jira and GitHub emulators. No test
uses Fullsend or OpenShell.

- **Plan:** [`.ledger/plans/initiative-strategy-test-plan.md`](../../../.ledger/plans/initiative-strategy-test-plan.md)
- **Task:** [`.ledger/tasks/done/initiative-strategy-markov-flow-test.md`](../../../.ledger/tasks/done/initiative-strategy-markov-flow-test.md)
- **Final report:** [`report.md`](report.md): the answer, results, findings to act on, what was synthetic, spend.
- **Findings log:** [`findings.md`](findings.md), with every result and gap,
  newest last.

**Status:** done (2026-11-06). Phases 0 to 4 are complete; see
[`report.md`](report.md).
- **Breakpoints A to C:** preflight, relay, dashboard and images; the code
  under test on github.local; 15 deterministic scenarios passed twice
  (`markov-run-b2dc467c`).
- **Breakpoints D1 to D4:** model runs M1 to M8 (pristine lane; M1 and M2
  also on the compatibility lane). M1 to M7 pass; M8 stops at P-15 on the
  Initiative chain, as expected, and on a review verdict on the RFE chain.

## Running it

Run these from the Breadboard repository root, so `markovd-cli` picks up
`.markovd-cli-config.toml`.

```bash
CLI=./bin/markovd-cli
DIR=var/demos/rhaistrat-initiative-tests
WF=var-demos-rhaistrat-initiative-tests

# Publish this directory to the github.local mirror (one commit on the local
# branch initiative-tests, pushed to admin/breadboard; no github.com push),
# then sync and import it. Do this after every edit: jobs run scripts from the
# mirror at the run's own commit.
find $DIR -name __pycache__ -type d -prune -exec rm -rf {} +
$DIR/scripts/publish-to-github-local.sh
$CLI projects sync rhaistrat-initiative-tests --wait
$CLI projects import rhaistrat-initiative-tests $DIR --kind directory

# One scenario (RESETS THE JIRA EMULATOR), and its report.
$CLI runs create $WF --workflow run-scenario --var scenario=D3 --var strat_branch=pr-100 --wait
python3 $DIR/scripts/show-report.py <run-id> [--all]

# The whole Phase 2 suite: every scenario twice, about 37 minutes.
$CLI runs create $WF --workflow phase2 --wait

# A Phase 3 model scenario: rehearse with the stub (no model) first; a real
# run (model_agent=claude) needs spend approval. lane: pristine or compat.
$CLI runs create $WF --workflow run-model-scenario --var scenario=M1 --var lane=pristine \
  --var model_agent=stub --wait
# M6 and M7 start from the FX fixture snapshot; FX makes it from the M4 end state.
$CLI runs create $WF --workflow run-model-scenario --var scenario=FX --var model_agent=stub \
  --var start_from=<M4 snapshot> --var snapshot_after=m4-fixture --wait
$CLI runs create $WF --workflow run-model-scenario --var scenario=M7 --var model_agent=stub \
  --var start_from=<FX snapshot> --wait
```

Model scenarios: M1, M2, M3a, M3b, M4 (strat-creator), FX (fixture gate, no
model), M5 (rfe-creator), M6, M7 (epic-creator), M8 and M8-rfe (full chain).

One-off and setup workflows:

| Workflow | Phase | What it does | Extra flags |
| --- | --- | --- | --- |
| `preflight-emulator` | 0.3 | Resets Jira and probes every capability the tests need | |
| `setup-relay` | 0.4 | Relay project, its client and workload keys, one probe call; idempotent | `--secret-volume model-relay-admin:/etc/model-relay-admin` |
| `check-dashboard-jobs` | 0.5 | Regression dry-run job, plus a per-job relay-project job | the same |
| `import-sources` | 1.1–1.4 | Pushes the pinned refs and test patches (vars.yaml `sources`) to github.local; never force-pushes | |
| `check-sources` | 1.6 | Clones every branch inside a job, checks commits, runs unit tests (about 1 hour) | |
| `check-hook` | 0.7 | The rendezvous hook in a Workflow step agent | |

```mermaid
flowchart LR
    suite["phase2 (2 passes)"] --> scenario["run-scenario"]
    scenario --> reset["reset Jira"]
    reset --> job["dashboard job: scenario-job.sh"]
    job --> clone["clone strat-creator at strat_branch, uv sync"]
    clone --> module["scenarios/&lt;id&gt;.py: seed, run strat-creator's scripts or run-strat.sh"]
    module --> gate["report_gate: no FAIL, no XPASS"]
```

## Rules

- **Jira:** only the local emulator. `scripts/jiralib.py` and `run-strat.sh`
  refuse any other host. Real-service writers (`RESULTS_REPO_URL`,
  `ORG_PULSE_*`) stay unset; see `phase1/remote-urls.md`.
- **One run at a time:** every scenario resets the shared emulator, so runs
  must never overlap.
- **Results:** every result is a markovd run, recorded in `findings.md` by its
  run id. A pinned defect is an EXPECTED-FAIL. If a pinned defect stops
  failing, it shows as XPASS and fails the run, so the pin gets flipped.
- **Secrets:** key vars are listed under `secrets:` in `meta.yaml`, so markov
  masks them. markov logs every templated step param, step env included.
- **Readability:** every file opens with a header saying what it is for,
  where it sits in the flow, its inputs and outputs, and what it writes.
- **markov quirks** (findings P-28):
  - `shell_exec` runs only `command` and ignores `args`.
  - `set_fact` values are expressions, so quote literals as
    `"{{ 'x' }}"`, and they are typed.
  - Non-string env values need `| to_json`.
  - `for_each` takes a list var by name.
  - A step's own `env` replaces its step type's env.

## Layout

```text
rhaistrat-initiative-tests/
  meta.yaml, vars.yaml, rules.yaml   entrypoint and settings; vars.yaml holds the emulator, relay,
                                     github.local, sources table and phase2_scenarios
  step_types/                        jira_api, runner_script (jira.yaml); relay_script; github_script;
                                     dashboard_script, dashboard_job (dashboard.yaml); report_gate
  workflows/                         the workflows above, plus run-scenario (one scenario) and phase2 (suite)
  patches/                           test patches, one topic each (git format-patch), built into
                                     github.local branches by import-sources
  plugins/rendezvous-probe/          test plugin for the rendezvous hook check
  scripts/
    jiralib.py                       urllib Jira client; refuses non-emulator hosts
    preflight_emulator.py            Phase 0.3 probes
    setup_relay.py                   relay project, keys and probe
    import_sources.py                Phase 1 import
    run_dashboard_job.py             submit one dashboard script job and wait (dashboard_job)
    require_ok.py, suite_gate.py     gates
    show-report.py                   host-side: print a run's report
    scenario-job.sh                  Phase 2 job entry: clone strat-creator, uv sync, run one scenario
    scenarios/harness.py, run.py     scenario framework (Ctx: checks, pins, prepare, Jira, request audit)
    scenarios/strat_runs.py          run-strat.sh with the stub claude, batch/pause helpers, shared checks
    scenarios/<id>.py                one module per scenario: r1, r2, d2 to d11, m1 to m8, fx
    scenarios/model_runs.py          Phase 3 strat-creator runs with claude or the stub, batches, rendezvous
    scenarios/tools.py, epics.py     rfe-creator and epic-creator clones, venvs, headless claude, Epic checks
    relay-usage.py                   host-side: relay tokens and API-equivalent cost since a time
    run-strat.sh, strat_harness.py   the Fullsend-runner reproduction (phase0/runner-contract.md)
    stub-claude, fixture_producer.py the no-model agent: strat-creator's own helpers produce the result
    fullsend-check-output            verbatim from Fullsend v0.47.1
    clone-check.sh, hook-check.sh, rendezvous_hook.py, relay-job-check.sh, check_dashboard_jobs.py
                                     job scripts for the Phase 0 and 1 checks
    publish-to-github-local.sh       host-side: publish this directory to the github.local mirror
  findings.md                        running findings log
  report.md                          final report
  phase0/, phase1/                   inventories, runner contract, network endpoints
  reviews/                           Codex reviews of the plan, with their briefs and session logs
```
