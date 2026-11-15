# Upstream draft: PR #100: a single initiative-strategy run accepts a Feature key

- **Status:** raised in the PR #100 request-changes review (2026-11-06, `strat-creator-pr100-review.md`); not filed as a separate issue; the substance is in that
  review. Kept for reference.
- **Target:** `fullsend-ai/strat-creator`, about PR #100 (head `e4fca89`).
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, finding P-30 (D7-run) in
  `var/demos/rhaistrat-initiative-tests/findings.md`.

---

## Title

PR #100: a single initiative-strategy run accepts a Feature key

## Body

### What happens

`prepare_run.py` single mode checks `RFE_KEY` only against the type's key
pattern (`^RHAISTRAT-\d+$`), never the issue type. A RHAISTRAT **Feature**
passed to a single `initiative-strategy` run is accepted: exit 0, acquired,
resume point `create`, and a lock write (`strat-creator-processing` and an
owner label). A full run would write an Initiative strategy onto a Feature.

Batch mode is not affected, because its discovery query filters on
`issuetype = Initiative`.

### Reproduction

Breadboard D7-run (pinned EXPECTED-FAIL), stub agent.
