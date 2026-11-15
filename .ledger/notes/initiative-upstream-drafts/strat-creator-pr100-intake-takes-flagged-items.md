# Upstream draft: strat-creator's intake takes items that rfe-creator passed but flagged for human review

- **Status:** raised in the PR #100 request-changes review (2026-11-06, `strat-creator-pr100-review.md`); not filed as a separate issue; the substance is in that
  review. Kept for reference.
- **Target:** `fullsend-ai/strat-creator`, about PR #100 (head `e4fca89`); the RFE half predates it.
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, finding P-14 (D2, M5, M8-rfe) in
  `var/demos/rhaistrat-initiative-tests/findings.md`.

---

## Title

strat-creator's intake takes items that rfe-creator passed but flagged for human review

## Body

### What happens

rfe-creator can set its rubric-pass label and its needs-attention label on
the same item: the review keeps its `submit` recommendation when it raises
a flag (classification misfile, weak alignment, a sizing note), and
`submit.py` adds both labels.

strat-creator's intake gates only on rubric-pass:

- **Initiatives (PR #100):** `config/initiative-settings.yaml` selects
  `initiative-autofix-rubric-pass` and excludes only
  `strat-creator-processing`. It excludes neither
  `initiative-needs-attention` nor items without
  `initiative-autofix-opt-in`; its comment says rubric-pass "already
  implies" opt-in, which rfe-creator doesn't enforce.
- **RFEs (before PR #100):** the same holds for
  `rfe-creator-autofix-rubric-pass` with `rfe-creator-needs-attention`.

So items a human was asked to look at are refined automatically.

### Reproduction

- Initiatives: Breadboard D2 (`markov-run-b2dc467c` suite), seeded labels:
  the needs-attention Initiative and the one without opt-in are both
  selected.
- RFEs: Breadboard M8-rfe (`markov-run-bbf8c15d`): rfe-creator main gave
  RHAIRFE-1 rubric-pass and needs-attention (a `right_sized` note), and
  strat-creator `pr-100` picked it up and cloned it.
