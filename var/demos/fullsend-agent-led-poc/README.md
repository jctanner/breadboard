# Agent-led Fullsend strategy POC: CI fixtures

These files publish and drive the GitLab CI for the
[agent-led strategy POC](../../../.ledger/plans/fullsend-agent-led-strategy-poc.md).
Native Fullsend `strat-single` and `strat-batch` agents come from the
strat-creator fork branch `feat/fullsend-agent-led-strategy`, whose
`.fullsend/README.md` describes the agents themselves.

| File | Published as / use |
| --- | --- |
| `ci/gitlab-ci.yml` | `.gitlab-ci.yml` on `strat-pipeline` branch `feat/fullsend-agent-led-poc` |
| `ci/source.sh` | `ci-scripts/agent-led-source.sh`: clone the fork and pin `STRAT_CREATOR_SHA` |
| `ci/strategy.sh` | `ci-scripts/agent-led-strategy.sh`: install released Fullsend 0.43.0 (checksum-verified), prepare host state, route the harness through Model Relay, run the agent, always release locks |
| `ci/configure.py` | `ci-scripts/agent-led-configure.py`: rewrite the pinned harness's model route in the job's checkout (Model Relay provider and profile; no Google credential or Vertex env) |
| `ci/gateway.sh` | `ci-scripts/agent-led-gateway.sh`: job-owned Podman + OpenShell gateway and teardown |
| `ci/redact.py` | `ci-scripts/agent-led-redact.py`: live and artifact credential redaction |
| `provision.py` | Issue this POC's Model Relay key and store it as the masked `MODEL_RELAY_API_KEY` variable |
| `publish.py` | Create or update the branch, check shared variables by name, start a pipeline |
| `seed_rfe.py` | Seed one distinct, eligible RFE per scenario in local Jira |
| `test_ci.py` | Fixture checks, including that CI defines every host variable the harnesses reference |

## Usage

```sh
export GITLAB_ADMIN_USER=admin GITLAB_ADMIN_PASSWORD=admin   # emulator defaults
export GITLAB_CA_FILE=/path/to/local-ca.crt JIRA_CA_FILE=/path/to/local-ca.crt
export BREADBOARD_DOMAIN=local   # the stack's domain, e.g. testbox.local

uv run --with httpx python var/demos/fullsend-agent-led-poc/provision.py   # relay key → CI variable

uv run --with httpx python var/demos/fullsend-agent-led-poc/seed_rfe.py --scenario registry-serving-guard
uv run --with httpx python var/demos/fullsend-agent-led-poc/publish.py --publish      # branch + files only
uv run --with httpx python var/demos/fullsend-agent-led-poc/publish.py --rfe RHAIRFE-12
uv run --with httpx python var/demos/fullsend-agent-led-poc/publish.py --batch [--batch-size N --expected-keys "..."]
uv run --with pytest --with pyyaml --with httpx pytest var/demos/fullsend-agent-led-poc/test_ci.py
```

All model traffic goes through Model Relay. `provision.py` issues a key for
client `fullsend-agent-led-poc` in relay project `breadboard` (90 days,
catalog access; the project's routing selects the upstream account) and stores
it in the masked `MODEL_RELAY_API_KEY` variable, scoped to the jobs'
`fullsend-agent-led-poc` environment. It keeps a key that still works; pass
`--rotate` for a new one. No Google credential or Vertex project reaches CI.
In the job, `configure.py` replaces the pinned harness's Vertex provider,
profile and credential files with a `model-relay` provider whose
`ANTHROPIC_API_KEY` placeholder is that variable, and points Claude Code at
`https://relay-api.<domain>`.

`publish.py` never creates or changes project variables, and it fails if
`main` or `feat/fullsend-strategy-poc` moves. The CI reuses the shared
project variables (`JIRA_*`, `MODEL_RELAY_API_KEY`, `RESULTS_PUSH_TOKEN`,
`ORG_PULSE_API_TOKEN`) and publishes to the existing `strat-pipeline-data`
and strat-dashboard `main`. Published files follow `BREADBOARD_DOMAIN`. `--context-path` and `--allow-invalid-rfe` exist only to exercise
failure paths.

After a run, CI job artifacts hold:
- `fullsend-ci-artifacts/`: source pin, binary checksum, image pins, the host
  run record (`strat-state/`), `agent-result.json`, `exit-status.json`, and
  gateway and cleanup logs;
- `fullsend-run-output/`: Fullsend's per-iteration output, transcripts,
  validation feedback and OpenShell logs.

The ledger task `tasks/current/agent-led-strategy-single-ci.md` (later
`done/`) has the run evidence.
