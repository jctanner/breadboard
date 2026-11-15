# Upstream draft: Partial batch push success is omitted from progress, forcing successful tickets through refinement again

- **Status:** revised 2026-11-07 after the four-way review (GLM, DeepSeek,
  Claude opus-5-5, Codex astra; synthesis in `synthesis.md`, same
  directory). All eight convergent edits applied. **Filed as
  `fullsend-ai/strat-creator#108`** on 2026-11-07.
- **Target:** `fullsend-ai/strat-creator`, the batch Workflow (PR #100 head
  `e4fca89`; not specific to Initiatives).
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, finding P-34 (M3a,
  M3b) in `var/demos/rhaistrat-initiative-tests/findings.md`; four-way
  review 2026-11-07.

---

## Title

Partial batch push success is omitted from progress, forcing successful tickets through refinement again

## Body

### What happens

In a live batch run, `scripts/push_refined_strategies.py` pushes each
refined strategy in turn. If one push fails for a reason that is not an
input-change deferral, the script continues, pushes the rest, and exits
nonzero (`scripts/push_refined_strategies.py:121-128`, the exit at
`:146`). The Workflow's push step runs `mark push` only when the script
exits 0 (`workflows/strat-pipeline.js:261-269`), so the run records no
push coverage for any ticket — including every ticket the call did push,
before or after the failing one.

The run failing on an unrelated push error is the documented intent
(`.fullsend/README.md`, "Input changes during a batch": unrelated write,
ownership, link and shared-input errors still stop the run). The defect
within that contract is narrower:

- the script keeps writing to Jira after the error that will fail the
  run — neither "stop the run" nor "isolate the ticket";
- the successful writes are recorded nowhere in progress, breaking the
  per-strategy push-coverage model the Workflow itself documents
  (`workflows/strat-pipeline.js:250-253`: "A refined strategy is reviewed
  only once a recorded push covers it").

The writes are journalled (the side-effect journal under
`tmp/strat-effects/`, retained by failure capture), but no later step
consumes that journal to rebuild coverage.

### What should happen

A ticket whose strategy was pushed to the tracker is not re-refined from
scratch on the next run: the record of writes that already happened is
kept, per strategy, consistent with the coverage model the Workflow
documents.

### Consequence

The divergence is not permanent. A later prepared run re-discovers these
tickets (`strat-creator-auto-refined` is not a skip label), re-refines
and re-pushes them, and then records the push. Nothing is lost or posted
twice, and an unrecorded push is never trusted for reuse
(`.fullsend/shared/prepare_run.py:169-180` requires recorded coverage
plus a freshness proof for the `review` resume point).

But recovery is never cheap or targeted: without recorded coverage the
resume point falls through to `refine`, so every pushed-but-unrecorded
ticket — including the ones already live in Jira — pays for a full
re-refinement (a fresh model pass) before review proceeds. Until then,
Jira shows the new strategy text and `strat-creator-auto-refined` with no
verdict, while the run reports `failed`.

An exception raised while adding the refined label (`add_labels`, which
catches only `StaleTicket`/`HumanGateChanged`) ends the loop mid-batch
with the same result.

### Reproduction

1. Run a live batch with two or more strategies refined and recorded in
   progress.
2. Make `push_strategy.py` fail for one of them for a reason that is not
   `StaleTicket` or `HumanGateChanged` — for example a Jira 4xx/5xx on
   its update, or (as observed) an SME-input edit that raises
   `ValueError: freshness: managed pipeline cannot edit SME input`.
3. Observe: the script prints `Pushed N/M … (… 1 failed)` and exits 1;
   the other tickets carry the new strategy and
   `strat-creator-auto-refined` in Jira; `tmp/strat-progress.json` has no
   push coverage for them; the result lists `push: … not recorded`.
4. Run the batch again: those tickets resolve to resume point `refine`,
   not `review`, and are refined and pushed again.

### Context

- Observed end to end twice against a Jira emulator with real runs. One
  trigger was the attachment-SME-freshness `ValueError` reported
  separately in the PR #100 review; that error is one trigger of this
  path, not the defect itself.
- Not specific to any work type: the push loop and the coverage rule are
  type-agnostic.
- Recording partial success safely would require the script's per-key
  outcomes rather than `mark push`'s current inference from local
  artifacts (`strat_pipeline_state.py:483-494`), which cannot distinguish
  a pushed ticket from a failed one after the fact.
