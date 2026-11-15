# Claude Code 2.1.318 made an unpinned claude-opus-5-5 call (P-27)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** One `claude -p` with every model variable pinned to Haiku also called claude-opus-5-5. Not seen in the Phase 3 model runs; relay accounting for the compatibility lane must count such calls.
- **Evidence (markovd runs):**
  - check-dashboard-jobs relay probe (findings P-27)
- **Upstream:** will not be filed (user decision, 2026-11-07): ignore unless
  it shows up again; if it recurs, gather the transcript first, then file on
  anthropics/claude-code.
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
