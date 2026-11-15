**Status:** posted as a request-changes review on `fullsend-ai/strat-creator#100`
2026-11-06 14:53 UTC (verified on GitHub 2026-11-07). Covers P-15/P-33, F2/M2,
M1, P-30, P-11, P-14 and P-9. P-34 (batch push one-failure) is deliberately
not in this review — it is not Initiative-specific — and remains unfiled.

We tested `e4fca89` end to end against Jira and GitHub emulators: rfe-creator main → this PR → epic-creator main and PR #40, with real Claude runs.

The `initiative-strategy` path works. Single and batch runs write the strategy attachment with its SME section, a review and one verdict, and never touch the Initiative's summary or description. The RFE → Feature path behaves the same as at the base commit, and RFE and Initiative batches running together on RHAISTRAT each touched only their own tickets.

Requesting changes for one blocker.

### Blocking

**1. A live Initiative run always fails validation.**

- `.fullsend/shared/validate_result.py` requires `compute_strat_labels("Reviewed", recommendation)` on every reviewed strategy, and that set always includes `strat-creator-auto-created`.
- Only the clone step writes that label, and Initiatives are never cloned. The strategy-create skill's same-ticket section says so: no clone, no provenance label. rfe-creator writes `initiative-auto-created` only on Initiatives it creates.

So an Initiative that comes from rfe-creator refines and reviews, then fails:

```text
FAIL: RHAISTRAT-2 is missing Jira label(s) strat-creator-auto-created
```

The run exits 1 and the post-script never runs, although the attachment, the review and the verdict label are already written. The unit tests don't run the live validator on an Initiative. Seeding `strat-creator-auto-created` by hand makes the same run pass.

The same label is behind a second problem: `lock_issues.py lock-strat` on an Initiative always looks for an RHAIRFE Cloners link and that label. It stops with "no Cloners link to RHAIRFE found" or "missing required label: strat-creator-auto-created", so it can never succeed on an Initiative.

### Should fix before rollout

**2. SME freshness reads the description, but an Initiative's SME input is in its `{key}-strategy.md` attachment.**

- **At create:** an Initiative whose attachment already holds SME input fails `record-create` with `freshness: create SME input differs from live Jira`. In a batch, that one Initiative fails `record-create` for every ticket (`create deferral lacks independent change evidence`), including Initiatives with no SME input.
- **During a run:** a newer attachment with changed SME text is invisible until push. The push then raises `ValueError: freshness: managed pipeline cannot edit SME input` rather than `StaleTicket`, so the ticket isn't deferred and the whole run fails. Other Initiatives in the batch are already pushed to Jira by then, but progress records no push for them.

A description edit in the same position is deferred cleanly for that one ticket (#93), so the two input locations behave differently.

**3. An RFE's STRAT lookup accepts an Initiative.**

`find_strat_for_rfe.py` doesn't check the issue type. Given an RHAIRFE with a Cloners link to an Initiative that carries `strat-creator-rubric-pass`, a single `rfe-strategy` run skips the RFE as already processed (exit 78), although the RFE has no Feature.

**4. A single `initiative-strategy` run accepts a Feature key.**

`prepare_run.py` single mode checks `RFE_KEY` only against `^RHAISTRAT-\d+$`, never the issue type. A RHAISTRAT Feature is accepted (exit 0), acquired with resume point `create`, and locked. A full run would write an Initiative strategy onto the Feature. Batch mode isn't affected, because its query filters on `issuetype = Initiative`.

### Smaller

**5. A rubric-passed Initiative gets its strategy re-created.**

For a same-ticket type, `resume_point()` returns `create` whenever `strat-creator-auto-refined` is missing. `strat-creator-rubric-pass` doesn't block acquisition. So a single run on a rubric-passed Initiative without `auto-refined` re-creates a strategy that review already approved. We found this by reading the code; we didn't run it.

**6. The Initiative intake ignores rfe-creator's flags.**

`config/initiative-settings.yaml` selects `initiative-autofix-rubric-pass` and excludes only `strat-creator-processing`. rfe-creator can set rubric-pass and `initiative-needs-attention` on the same item, so items a human was asked to look at are refined automatically. The intake also doesn't require `initiative-autofix-opt-in`. Its comment says rubric-pass implies opt-in, but rfe-creator doesn't enforce that. The RFE intake has the same needs-attention gap, but it predates this PR.

**7. Latent: a mixed key list resolves silently.**

`type_registry` `resolve()` given keys of two types returns `rfe-strategy` without an error. No caller passes a mixed list today (`prepare_run.py` takes the type from `STRAT_TYPE`), but the first one that does gets the wrong type silently.
