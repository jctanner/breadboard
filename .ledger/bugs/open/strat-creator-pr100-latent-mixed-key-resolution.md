# strat-creator PR #100: registry resolves mixed keys to rfe-strategy silently (P-9, latent)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** Latent: no production caller hands resolve() a mixed list today.
- **Evidence (markovd runs):**
  - Code reading (findings P-9, corrected)
- **Upstream:** raised in the request-changes review on strat-creator PR #100 (2026-11-06; text in `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-review.md`); no separate issue filed. Problem-only draft: `.ledger/notes/initiative-upstream-drafts/strat-creator-pr100-latent-mixed-key-resolution.md`.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
