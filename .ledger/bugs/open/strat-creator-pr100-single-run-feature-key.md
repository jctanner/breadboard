# strat-creator PR #100: single initiative-strategy run accepts a Feature key (P-30)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** A Feature passed as RFE_KEY is acquired and locked; a full run would write an Initiative strategy onto it.
- **Evidence (markovd runs):**
  - D7-run (pinned EXPECTED-FAIL) in the Phase 2 suite `markov-run-b2dc467c`
- **Upstream:** raised in the request-changes review on strat-creator PR #100 (2026-11-06; text in `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-review.md`); no separate issue filed. Problem-only draft: `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-single-run-feature-key.md`.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
