# strat-creator PR #100: SME freshness reads the description, not the Initiative's attachment (F2/M2)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** An Initiative with SME input in its attachment can't pass create, and stops the whole batch; a mid-run attachment edit fails the run with ValueError instead of deferring (StaleTicket).
- **Evidence (markovd runs):**
  - D5s `markov-run-3350ad06` (create, single and batch)
  - D10 `markov-run-291eee64` (mid-run, stub)
  - M3b `markov-run-45503b7e` (mid-run, real Workflow)
- **Upstream:** raised in the request-changes review on strat-creator PR #100 (2026-11-06; text in `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-review.md`); no separate issue filed. Problem-only draft: `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-attachment-sme-freshness.md`.
- **Related:** `strat-batch-freshness-failure-isolation.md`, the description-side case from before #93. On pr-100 a description edit defers only its ticket (D10b `markov-run-51b00894`, M3a `markov-run-7dedbf96`); the gap that remains is the one in this file.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
