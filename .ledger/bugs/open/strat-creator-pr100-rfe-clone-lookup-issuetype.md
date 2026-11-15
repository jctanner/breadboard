# strat-creator PR #100: an RFE's STRAT lookup accepts a Cloners-linked Initiative (M1)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** A rubric-passed Initiative linked to an RFE makes the RFE job skip that RFE as already processed.
- **Evidence (markovd runs):**
  - D9 `markov-run-54640acf`, `markov-run-de8fe5b2`
- **Upstream:** raised in the request-changes review on strat-creator PR #100 (2026-11-06; text in `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-review.md`); no separate issue filed. Problem-only draft: `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-rfe-clone-lookup-issuetype.md`.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
