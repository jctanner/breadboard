# Phase 1.5: network endpoints the test paths reach

Read-only research (2026-11-05) over the pinned worktrees in
`checkouts.tmp/fullsend-ai/worktrees/`. The paths covered are strat-creator
PR #100's prepare, run and post scripts, rfe-creator's `/rfe-auto-fix`
and `submit.py --type initiative`, and epic-creator PR #40's fetch,
decompose and submit. `strat-creator-pr-100-base` has the same URL set as
`pr-100`. Every Jira call in all three repos goes through `JIRA_SERVER`, and
none of the repos has a default real Jira server.

## Must be set this way for every run

| Rule | Why (file:line in the repo) |
| --- | --- |
| `JIRA_SERVER=https://jira.local`, emulator credentials, CA in `SSL_CERT_FILE` | All Jira reads and writes (strat `scripts/jira_utils.py:173-178`; rfe `scripts/jira_utils.py:91-96`; epic `scripts/jira_utils.py:124-131`, https only, system trust store only) |
| No Atlassian MCP server except the emulator's | strat `strategy-create/SKILL.md:88` tries MCP first; rfe `rfe-review/prompts/fetch-agent.md:12` falls back to `cloudId=https://redhat.atlassian.net` when `JIRA_*` is missing. The dashboard's job default `ATLASSIAN_MCP_URL` is the Jira emulator's MCP service (`jira-emulator.ai-pipeline.svc.cluster.local:8081`), so it is safe |
| `RESULTS_REPO_URL` unset, or gitlab.local | strat `post-strategy.sh:219-245` clones, commits and pushes run results. `STRAT_DRY_RUN` does **not** stop it |
| `ORG_PULSE_URL` and `ORG_PULSE_API_TOKEN` unset | strat `post-strategy.sh:270-271`, POST with TLS verification off; RFE-strategy runs only |
| The emulator never redirects to `*.atlassian.net` | strat `jira_utils.py:65-82` forwards credentials on such a redirect |

## Public reads (allowed; job pods have egress)

| Read | Where | Can be made local by |
| --- | --- | --- |
| `git fetch` of `github.com/fullsend-ai/strat-creator.git` at `STRAT_CREATOR_REF` | strat `.fullsend/shared/pre-strategy.sh:33,46` | `STRAT_CREATOR_REPO` (a github.local URL) |
| architecture-context (`api.github.com/.../contents/architecture`, sparse clone) | strat `scripts/fetch-architecture-context.sh:41,63`; rfe the same `:12,21`; epic the same `:12,21` | strat: `STRAT_ARCHITECTURE_CONTEXT_PATH` (needs `architecture/<ver>/PLATFORM.md`). rfe: optional, no local mode. epic: mandatory; `EPIC_SKIP_BOOTSTRAP=1` plus a provided `.context/` |
| `github.com/fullsend-ai/assess-rfe` at `d8391ae…` | rfe `scripts/bootstrap.sh:246,284` (required for an Initiative run, `:366-371`) | `ASSESS_RFE_REPO` and `ASSESS_RFE_REF`, or a pre-seeded `.context/assess-rfe` |
| Skill re-calls of fetch-architecture-context | strat `strategy-refine`/`strategy-review` skills | `RFE_SKIP_BOOTSTRAP=1` (the sandbox env sets it) |

## Not reached by the test paths

`batch-report.sh` and `generate-dashboard.py` (gitlab.com), `.fullsend/ci/*`,
the fullsend inference gateway (`.fullsend/config.yaml`), the OpenShell
egress policy (`.fullsend/shared/policy.yaml:28-37`, which allows only
`redhat.atlassian.net` and would block jira.local in a sandbox), the
`clone_results_repo.py` scripts in rfe-creator and epic-creator (no
callers), and CDN script tags in generated HTML. No WebFetch or WebSearch
was found in the skills, and no `git push` in rfe-creator or epic-creator.
