# Upstream draft: PR #100: an RFE's STRAT lookup accepts an Initiative linked by Cloners

- **Status:** raised in the PR #100 request-changes review (2026-11-06, `strat-creator-pr100-review.md`); not filed as a separate issue; the substance is in that
  review. Kept for reference.
- **Target:** `fullsend-ai/strat-creator`, about PR #100 (head `e4fca89`).
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, finding M1 (D9); technical review Claude M1 in
  `var/demos/rhaistrat-initiative-tests/findings.md`.

---

## Title

PR #100: an RFE's STRAT lookup accepts an Initiative linked by Cloners

## Body

### What happens

Initiatives now live in RHAISTRAT and carry strat-creator labels. The RFE
side's clone lookups don't check the issue type:

- `find_strat_for_rfe.py` returns a Cloners-linked RHAISTRAT Initiative as
  the RFE's STRAT;
- with that Initiative labelled `strat-creator-rubric-pass`, a single
  `rfe-strategy` run skips the RFE (exit 78, "already processed"), although
  the RFE has no Feature.

An RHAIRFE with a Cloners link to an Initiative would therefore be treated
as done by the scheduled RFE job. Whether such links exist in production
could not be checked from the test environment.

### Reproduction

Breadboard D9 (`markov-run-54640acf`, `markov-run-de8fe5b2`): an RHAIRFE
with a Cloners link to a rubric-passed RHAISTRAT Initiative.
