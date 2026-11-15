# strat-creator batch: one ticket's push failure fails the whole push step (P-34)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** Batch isolation gap beside #93: Jira is left ahead of progress for the other tickets.
- **Evidence (markovd runs):**
  - M3a first run `markov-run-178a332a`
  - M3b `markov-run-45503b7e`
- **Upstream:** filed 2026-11-07 as fullsend-ai/strat-creator#108, after a four-way review (GLM, DeepSeek, Claude opus-5-5, Codex astra) and a revision applying its convergent edits. Review and revised draft: `.ledger/reviews/2026-11-07-p34-verification/`.
- **Related:** `strat-batch-freshness-failure-isolation.md`, the description-side case from before #93. On pr-100 a description edit defers only its ticket (D10b `markov-run-51b00894`, M3a `markov-run-7dedbf96`); the gap that remains is the one in this file.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
