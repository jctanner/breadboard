# epic-creator PR #40: the Initiative workload binds RHOAIENG, Initiatives live in RHAISTRAT (P-12)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** Typed Initiative intake refuses every RHAISTRAT Initiative. With a one-line test patch binding RHAISTRAT (github.local `test/initiative/pr-40/initiatives-in-rhaistrat`), intake, decomposition and submission work end to end.
- **Evidence (markovd runs):**
  - M7 `markov-run-2961732a` (unpatched: `Unknown or ambiguous tracker binding ('RHAISTRAT', 'Initiative')`; patched: 3 Epics parented on the Initiative)
- **Upstream:** not filed (user decision, 2026-11-05). Problem-only draft: `.ledger/notes/initiative-upstream-drafts/epic-creator-pr40-initiative-project.md`.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
