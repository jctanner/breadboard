# epic-creator PR #40: tests/test_fullsend_package.py has 4 failures (P-23)

- **Found:** 2026-11-04 to 2026-11-06, `rhaistrat-initiative-tests` (var/demos/rhaistrat-initiative-tests/findings.md).
- **Impact:** The fixtures copy a fixed script list that lacks the new workload.py and pipeline_workload.py; all 50 pass on main 79b711d.
- **Evidence (markovd runs):**
  - Phase 1 unit runs (findings P-23)
- **Upstream:** not filed (user decision, 2026-11-05).
- **Status:** open. Pinned as an expected failure where a scenario exercises it, so a fix shows as XPASS.
