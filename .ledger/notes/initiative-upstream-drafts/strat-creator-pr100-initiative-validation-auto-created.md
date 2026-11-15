# Upstream draft: PR #100: a live initiative-strategy run fails validation on `strat-creator-auto-created`, which the same-ticket path never writes

- **Status:** raised in the PR #100 request-changes review (2026-11-06, `strat-creator-pr100-review.md`); not filed as a separate issue; the substance is in that
  review. Kept for reference.
- **Target:** `fullsend-ai/strat-creator`, about PR #100 (head `e4fca89`).
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, findings P-15 and P-33 (R1, M8) in
  `var/demos/rhaistrat-initiative-tests/findings.md`.

---

## Title

PR #100: a live initiative-strategy run fails validation on `strat-creator-auto-created`, which the same-ticket path never writes

## Body

### What happens

A managed `STRAT_TYPE=initiative-strategy` run on an Initiative that came
from rfe-creator refines and reviews the strategy, then fails validation:

```text
FAIL: RHAISTRAT-2 is missing Jira label(s) strat-creator-auto-created
```

The run exits 1 and the post-script does not run, although the strategy
attachment, the review and the verdict label were already written.

- `.fullsend/shared/validate_result.py` requires
  `compute_strat_labels("Reviewed", recommendation)` on every reviewed
  strategy, whatever its type, and `compute_strat_labels` always includes
  `strat-creator-auto-created`.
- The strategy-create skill's same-ticket section says there is no clone
  and no provenance label, and the clone step is the only writer of
  `strat-creator-auto-created`.
- rfe-creator writes `initiative-auto-created` only on Initiatives it
  creates, never the strat-creator label.

So no Initiative reaching strat-creator through the documented chain can
pass validation. The unit tests don't run the live validator on an
Initiative.

The same label is also required by the derived-lock guard:
`lock_issues.py lock-strat` on an Initiative always looks for an RHAIRFE
Cloners link and stops with "no Cloners link to RHAIRFE found" or "missing
required label: strat-creator-auto-created". It never succeeds on an
Initiative.

### Reproduction

- Emulator: an opted-in Initiative under an Outcome, run through
  rfe-creator `/rfe-auto-fix --type initiative` and `submit.py`, then a
  strat-creator `strat-single` run at `e4fca89` (Breadboard M8,
  `markov-run-6251b466`).
- The same failure with a stub agent on a freshly seeded Initiative (R1,
  `markov-run-27698321`). Seeding `strat-creator-auto-created` by hand makes
  the same run pass validation.
