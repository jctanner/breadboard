# Upstream draft: PR #100: a single run re-creates the strategy of a rubric-passed Initiative that lacks auto-refined

- **Status:** raised in the PR #100 request-changes review (2026-11-06, `strat-creator-pr100-review.md`); not filed as a separate issue; the substance is in that
  review. Kept for reference.
- **Target:** `fullsend-ai/strat-creator`, about PR #100 (head `e4fca89`).
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, finding P-11 (Phase 2) in
  `var/demos/rhaistrat-initiative-tests/findings.md`.

---

## Title

PR #100: a single run re-creates the strategy of a rubric-passed Initiative that lacks auto-refined

## Body

### What happens

For a same-ticket type, `resume_point()` returns `create` whenever
`strat-creator-auto-refined` is missing, whatever the other labels.
Acquisition then decides: `processing`, `needs-attention` and
`human-sign-off` block it, but `strat-creator-rubric-pass` is a gate label,
not a blocking one.

So a single run on an Initiative that already carries
`strat-creator-rubric-pass` but not `auto-refined` is acquired and its
strategy re-created, although review had already approved it.

### Reproduction

Found by code reading in Phase 0 and corrected after the plan review (P-11 in
findings.md); not run as its own scenario.
