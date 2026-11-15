# Upstream draft: PR #100: the type registry silently resolves a mixed list of keys to rfe-strategy

- **Status:** raised in the PR #100 request-changes review (2026-11-06, `strat-creator-pr100-review.md`); not filed as a separate issue; the substance is in that
  review. Kept for reference.
- **Target:** `fullsend-ai/strat-creator`, about PR #100 (head `e4fca89`).
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, finding P-9 (corrected: latent) in
  `var/demos/rhaistrat-initiative-tests/findings.md`.

---

## Title

PR #100: the type registry silently resolves a mixed list of keys to rfe-strategy

## Body

### What happens

`type_registry` `resolve()` given ids of two types returns `rfe-strategy`
without an error. No production path hands it a mixed list today:
`prepare_run.py` takes the type from `STRAT_TYPE`, and the per-call
scripts carry "for now: one type" comments. So this is latent, but the
first caller that resolves a mixed batch gets the wrong type silently.

### Reproduction

Found by code reading (P-9 in findings.md, corrected to latent): the path
through `scripts/type_registry.py resolve` with ids of two types.
