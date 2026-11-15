# strat-creator PR #100: live Initiative runs fail validation on strat-creator-auto-created (P-15, P-33)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** Blocks the Initiative chain: every Initiative from rfe-creator fails validation after its strategy is written.
- **Evidence (markovd runs):**
  - R1 `markov-run-27698321` (stub, pinned EXPECTED-FAIL)
  - M8 `markov-run-6251b466` (real agents, on an Initiative from rfe-creator)
  - P-33: D6 `markov-run-e95c9103` (`lock_issues.py lock-strat` never succeeds on an Initiative)
- **Upstream:** raised in the request-changes review on strat-creator PR #100 (2026-11-06; text in `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-review.md`); no separate issue filed. Problem-only draft: `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-initiative-validation-auto-created.md`.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
