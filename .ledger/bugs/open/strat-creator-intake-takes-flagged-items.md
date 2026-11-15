# strat-creator intake takes items rfe-creator passed but flagged needs-attention (P-14)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** Initiatives (PR #100) and RFEs (pre-existing) carrying both rubric-pass and needs-attention are refined automatically; the Initiative gate also ignores the opt-in label.
- **Evidence (markovd runs):**
  - D2 in the Phase 2 suite `markov-run-b2dc467c` (seeded labels)
  - M8-rfe `markov-run-bbf8c15d` (RFE with both labels from rfe-creator, picked up and cloned)
- **Upstream:** raised in the request-changes review on strat-creator PR #100 (2026-11-06; text in `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-review.md`); no separate issue filed. Problem-only draft: `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-intake-takes-flagged-items.md`.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
