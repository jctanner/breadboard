# Upstream draft: PR #100: SME freshness checks read an Initiative's description, but its SME input lives in the strategy attachment

- **Status:** raised in the PR #100 request-changes review (2026-11-06, `strat-creator-pr100-review.md`); not filed as a separate issue; the substance is in that
  review. Kept for reference.
- **Target:** `fullsend-ai/strat-creator`, about PR #100 (head `e4fca89`).
- **Form:** problem-only. It describes what happens, not how to fix it.
- **Source:** Breadboard `rhaistrat-initiative-tests`, findings F2 and F2/M2 (D5s, D10, M3b); technical review Codex F2 / Claude M2 in
  `var/demos/rhaistrat-initiative-tests/findings.md`.

---

## Title

PR #100: SME freshness checks read an Initiative's description, but its SME input lives in the strategy attachment

## Body

### What happens

For a same-ticket type the Staff Engineer / SME Input section lives in the
newest `{key}-strategy.md` attachment, not in the description. The
freshness checks read the description (`jira_human()`).

1. **At create:** an Initiative whose attachment already holds SME input
   fails `record-create` with
   `freshness: create SME input differs from live Jira: RHAISTRAT-3`. The
   run fails (result `failed`, exit 1). In a batch, one such Initiative
   fails `record-create` for every ticket (`create deferral lacks
   independent change evidence`), including Initiatives with no SME input.
2. **During a run:** a newer same-name attachment with changed SME text,
   uploaded while the run is working, is invisible until push. The push then
   raises `ValueError: freshness: managed pipeline cannot edit SME input`
   rather than `StaleTicket`, so the ticket is not deferred: the whole run
   fails. Other Initiatives in the batch had already been pushed to Jira,
   but progress records no push.

A description edit in the same position is deferred cleanly for that one
ticket (#93), so the two input locations behave differently.

### Reproduction

- Create: Breadboard D5s (`markov-run-3350ad06`), stub agent.
- Mid-run: D10 (`markov-run-291eee64`), stub agent; M3b
  (`markov-run-45503b7e`), the real Workflow, where the ValueError appears
  in the push step agent's transcript.
