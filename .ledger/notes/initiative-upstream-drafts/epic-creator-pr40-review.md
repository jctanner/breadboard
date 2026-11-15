**Status:** posted as a request-changes review on `fullsend-ai/epic-creator#40`
2026-11-06 16:26 UTC (verified on GitHub 2026-11-07). Covers P-12 (the
RHOAIENG/RHAISTRAT binding) and P-23 (the four `test_fullsend_package.py`
failures). The separate binding issue
(`epic-creator-pr40-initiative-project.md`) remains unfiled; its substance
is in this review.

We tested `424bffd` end to end against Jira and GitHub emulators, with real Claude runs. Strategies came from strat-creator PR #100 (`e4fca89`), and Initiatives from rfe-creator main.

The Feature workload (`rhaistrat-strategy`) works. It selected exactly the approved Features, read each strategy from its description, and both decompositions scored 14/14. Submission wrote Epics in RHAI parented on each Feature, with Blocks links among them and real components. It wrote nothing to the Initiative.

Once its binding was changed to RHAISTRAT, the Initiative workload worked too. It read PR #100's strategy attachment, decomposed it 14/14 into 3 Epics parented on the Initiative itself, and wrote nothing to the Features. Without that change it can't take any Initiative those tools produce, so I'm requesting changes.

### Blocking

**1. The `rhai-initiative` workload looks for Initiatives in RHOAIENG, but they live in RHAISTRAT.**

`workloads/rhai-initiative.yaml` binds:

```yaml
source:
  project: RHOAIENG
  issue_type: Initiative
  id_pattern: '^RHOAIENG-\d+$'
```

Since 2026-10-28 (AISDLC-461), rfe-creator creates and submits Initiatives in RHAISTRAT. Its `types/initiative/type.yaml` binds `project: RHAISTRAT`, and it notes that RHOAIENG was never live beyond test runs. strat-creator PR #100's `initiative-strategy` type also reads Initiatives from RHAISTRAT, and writes their strategy there as a `{key}-strategy.md` attachment.

So the workload never matches an Initiative those tools produce:

- `resolve_issue` finds no workload for `("RHAISTRAT", "Initiative")`. Intake skips the Initiative with `Unknown or ambiguous tracker binding ('RHAISTRAT', 'Initiative')`.
- An explicit `--workload rhai-initiative` with a `RHAISTRAT-NNNN` key fails `validate_identity` on both the project and the `id_pattern`.

The docs show the RHOAIENG binding too: `docs/workload-intake.md` (the intake JQL and the `fetch-one` example), `docs/workload-pipeline.md`, `docs/workload-submission.md`, and ADR 0001's `RHOAIENG-NNNN-strategy.md`.

### What binding it to RHAISTRAT changes

We tried `project: RHAISTRAT` and `id_pattern: '^RHAISTRAT-\d+$'`, with the workload tests' Initiative fixtures moved to RHAISTRAT keys. The suite then matches its baseline, but the two workloads now share one key pattern. Two places rely on the key alone:

**2. `scripts/workload_submit.py --all` mixes the workloads.**

It chooses decomposition files with `re.fullmatch(selected.id_pattern, <file key>)` alone. With both workloads on `^RHAISTRAT-\d+$`, an `--all` run for either workload selects the other's decompositions too. Every selected plan is preflighted before any Jira write, and `preflight` rejects the other workload's files on source project and issue type. So when one `artifacts/epic-tasks/` holds both Initiative and Feature decompositions, the whole `--all` run fails and submits nothing.

That needs both workloads to have run in the same working directory, from a reused directory or a local run of both. Everywhere else a workload is chosen by project and issue type; this selection uses the key alone.

**3. An untyped Initiative strat-task can't be told apart by its key.**

`tests/test_workload_intake.py::test_initiative_without_workload_identity_remains_invalid` relies on an Initiative key failing the legacy Feature `strat-task` schema. A `RHAISTRAT-NNNN` Initiative strat-task without the workload identity fields validates as a legacy Feature strat-task. Only `source_project` and `source_issue_type` distinguish them.

### Should fix

**4. Four packaging tests fail at the PR head.**

`tests/test_fullsend_package.py` passes on `main` (`79b711d`, 50 passed). At `424bffd` it has 4 failures, unchanged by the binding change:

- `test_sandbox_bootstrap_reuses_prepared_inputs`: `ModuleNotFoundError: No module named 'workload'`, from `scripts/fetch_components.py`.
- `test_project_compact_hook_activation[epic-creator-False-True]`, `[epic-creator-True-True]` and `test_project_hook_does_not_duplicate_plugin_hook`: `ModuleNotFoundError: No module named 'pipeline_workload'`, from `scripts/pipeline_state.py post-compact-hook`.

These tests copy a fixed list of scripts into a temporary checkout, and the modules this PR adds aren't in that list.

### Note

strat-creator PR #100's Initiative attachment has no frontmatter `type`. Typed submission accepted it because the type check here applies only when `type` is present. That works today, but the two PRs don't agree on the field. If the check is meant to guard Initiative strategies, it doesn't see them.

### Reproduction

```bash
git checkout 424bffd
python3 -m pytest -q tests/test_fullsend_package.py      # 4 failed
grep -n "project\|id_pattern" workloads/rhai-initiative.yaml
grep -n "project:" ../rfe-creator/types/initiative/type.yaml   # RHAISTRAT
```
