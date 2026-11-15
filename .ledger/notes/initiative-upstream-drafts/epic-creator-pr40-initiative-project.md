# Upstream draft: epic-creator PR #40 binds Initiatives to RHOAIENG

- **Status:** still unfiled as a separate issue (2026-11-07). The binding
  problem it describes is now covered in the posted request-changes review
  of PR #40 (`epic-creator-pr40-review.md`, 2026-11-06). Filing this as its
  own issue is optional; the user decides.
- **Target:** `fullsend-ai/epic-creator`, about PR #40 (head `424bffd`).
  Either as a new issue, or as a comment on PR #40, since the PR is still
  open. The user decides which.
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, findings P-12 and
  P-21 to P-23 in `var/demos/rhaistrat-initiative-tests/findings.md`.

---

## Title

PR #40: the `rhai-initiative` workload looks for Initiatives in RHOAIENG, but they live in RHAISTRAT

## Body

### What happens

`workloads/rhai-initiative.yaml` at PR #40's head (`424bffd`) binds the
Initiative workload to the RHOAIENG project:

```yaml
source:
  project: RHOAIENG
  issue_type: Initiative
  id_pattern: '^RHOAIENG-\d+$'
```

Since 2026-10-28 (AISDLC-461), rfe-creator creates and submits Initiatives
in RHAISTRAT. Its `types/initiative/type.yaml` binds `project: RHAISTRAT`,
and it notes that RHOAIENG was never live beyond test runs.
strat-creator PR #100's `initiative-strategy` type also reads Initiatives
from RHAISTRAT.

So the workload never matches an Initiative those two tools produce:
- `resolve_issue` finds no workload for the binding
  `("RHAISTRAT", "Initiative")`.
- An explicit `--workload rhai-initiative` with a `RHAISTRAT-NNNN` key fails
  `validate_identity` on both the project and the `id_pattern`.

The docs show the RHOAIENG binding too: `docs/workload-intake.md` (the
intake JQL and `fetch-one` example), `docs/workload-pipeline.md`,
`docs/workload-submission.md`, and ADR 0001's
`RHOAIENG-NNNN-strategy.md`.

### What follows from binding the workload to RHAISTRAT

We tried the binding change locally (`project: RHAISTRAT`,
`id_pattern: '^RHAISTRAT-\d+$'`, with the workload tests' Initiative
fixtures moved to RHAISTRAT keys). The suite then matches its baseline. Two
behaviors change, because both workloads now share one key pattern:

1. **`scripts/workload_submit.py --all` mixes the workloads.** It chooses
   decomposition files with
   `re.fullmatch(selected.id_pattern, <file key>)` alone. With both
   workloads on `^RHAISTRAT-\d+$`, an `--all` run for either workload
   selects the other's decompositions too. Every selected plan is
   preflighted before any Jira write, and `preflight` rejects the other
   workload's files on source project and issue type. So when one
   `artifacts/epic-tasks/` holds both Initiative and Feature decompositions,
   the whole `--all` run fails and submits nothing. That needs both
   workloads to have run in the same working directory: a run handles one
   workload, so this comes from a reused directory or a local run of both.
   Everywhere else a workload is chosen by project and issue type; this
   selection uses the key alone.
2. **An untyped Initiative strat-task can't be told apart by its key.**
   `tests/test_workload_intake.py::test_initiative_without_workload_identity_remains_invalid`
   relies on an Initiative key failing the legacy Feature `strat-task`
   schema. A `RHAISTRAT-NNNN` Initiative strat-task without the workload
   identity fields validates as a legacy Feature strat-task. Only
   `source_project` and `source_issue_type` distinguish them.

### Separately: four packaging tests fail at the PR head

`tests/test_fullsend_package.py` passes on `main` (`79b711d`, 50 passed). At
PR #40's head it has 4 failures, unchanged by the binding change:

- `test_sandbox_bootstrap_reuses_prepared_inputs`:
  `ModuleNotFoundError: No module named 'workload'`, from
  `scripts/fetch_components.py`.
- `test_project_compact_hook_activation[epic-creator-False-True]`,
  `[epic-creator-True-True]` and
  `test_project_hook_does_not_duplicate_plugin_hook`:
  `ModuleNotFoundError: No module named 'pipeline_workload'`, from
  `scripts/pipeline_state.py post-compact-hook`.

These tests copy a fixed list of scripts into a temporary checkout. The
modules PR #40 adds are not in that list.

### Reproduction

```bash
git checkout 424bffd
python3 -m pytest -q tests/test_fullsend_package.py      # 4 failed
grep -n "project\|id_pattern" workloads/rhai-initiative.yaml
grep -n "project:" ../rfe-creator/types/initiative/type.yaml   # RHAISTRAT
```
