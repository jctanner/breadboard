# Emulator and harness defects found and fixed by the initiative tests

Found and fixed during `rhaistrat-initiative-tests` (2026-11-04 to
2026-11-06); details in `var/demos/rhaistrat-initiative-tests/findings.md`.

- **Jira emulator** (`checkouts/jira-emulator`, pushed):
  - `d859011`: snapshots include attachments and restore in process (P-10,
    P-18); numeric key order in `ORDER BY key`; the
    `/issue/{key}/changelog` route; a request-body audit
    (`/api/admin/requests`).
  - `ccd64c7`: each write commits before its response is sent (P-31;
    FastAPI's request-scoped dependency teardown ran after the response).
  - Verified by the preflight (`markov-run-bd0d2c10`) and every later
    scenario.
- **GitHub emulator** (`checkouts/github-emulator`, pushed): `648b955`, a
  folder's README shows in the code browser.
- **Harness** (this directory): P-24 (relay key file mode), P-25 (key in
  step logs, masked and rotated), P-28 (markov behaviours), P-29 (pytest
  rootdir), P-32 (stale `tmp/strat-input.json`), all fixed and re-run.
- **Still open in the emulator seed, worked around in the scenarios:** no
  RHAI project, no `Outcome` issue type, no Target Version field, no
  Approved transition for Initiatives or RFEs.
