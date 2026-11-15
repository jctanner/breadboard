# Final report: strat-creator PR #100 Initiative support

- **Question:** does PR #100's `initiative-strategy` work type work, and does
  it leave the RFE → Feature path alone?
- **Code under test:** strat-creator PR #100 at `e4fca89` (base `15b93ac`),
  between rfe-creator main `a1b246e` and epic-creator main `79b711d` / PR
  #40 `424bffd`.
- **Where:** markovd runs of this directory against the Jira and GitHub
  emulators, with model calls through the relay project
  `rhaistrat-initiative-tests`. No Fullsend or OpenShell.
- **Dates:** 2026-11-04 to 2026-11-06. Every run id and detail is in
  [`findings.md`](findings.md).

## Answer

**Initiative support works, with one blocking defect, and it does not
interfere with Features.**

- **It works:** single and batch Initiative runs produce a real strategy
  attachment with its SME section, a review and one verdict, and never
  change the Initiative's summary or description (M1, M3a, M4). PR #40's
  Initiative workload, once bound to RHAISTRAT, decomposes that strategy
  into Epics parented on the Initiative (M7).
- **It doesn't interfere:** the RFE path at `pr-100` behaves as at
  `pr-100-base` on both Claude Code versions (M2). An RFE batch and an
  Initiative batch run together on the shared project each touch only their
  own tickets (D8, M4). Two production-style jobs, one per type with its own
  JQL, never select each other's tickets (M4, M6, M7).
- **Blocking:** **P-15.** An Initiative that reaches strat-creator through
  the real chain (from rfe-creator) fails validation on
  `strat-creator-auto-created`, a label nothing writes on the same-ticket
  path (R1, M8). The tests seeded the label to test everything past it.
- **Not blocking, but should be fixed before rollout:** F2/M2 (SME input in
  the attachment breaks freshness, and stops a whole batch), M1 (an RFE's
  STRAT lookup accepts an Initiative), P-30 (a single run accepts a Feature
  key), P-11, P-14 and P-34. Downstream, P-12: epic-creator PR #40 binds
  Initiatives to RHOAIENG.

## Results

| Phase | Result |
| --- | --- |
| 0: inventories, emulator preflight, relay, images | Done. Emulator gaps fixed upstream in the emulators (snapshots, key order, changelog, audit, commit timing) |
| 1: code on github.local, clone and hook checks | Done |
| 2: 15 deterministic scenarios, no model | All pass, twice (`markov-run-b2dc467c`), with the defects pinned as expected failures |
| 3: model runs, M1 to M8 | M1 to M7 pass (M3a on its rerun). M8: the Initiative chain stops at P-15 as expected; the RFE chain stopped on review verdicts (see below) |

**Phase 3, pristine lane (Claude Code 2.1.296, unmodified pr-100):**

| Run | Result |
| --- | --- |
| M1 one Initiative | Pass. Real strategy, SME section, one verdict, description and summary byte-identical |
| M2 one RFE, head vs base | Pass. Same structure at `pr-100` and `pr-100-base` |
| M3a Initiative batch, description edit mid-run | Pass on rerun: only the edited ticket deferred (#93). First run hit P-34 |
| M3b Initiative batch, attachment edit mid-run | Expected failure F2/M2, confirmed with the real Workflow |
| M4 RFE batch and Initiative batch together | Pass. Each acquired only its own tickets; 34 writes, all on own tickets |
| FX fixture gate (no model) | Pass. 2 approved Features, 1 approved Initiative, stand-in sign-off |
| M5 rfe-creator then strat-creator intake | Pass. Both opted-in Initiatives passed; only labels written; intake selects exactly them |
| M6 epic-creator main | Pass. 2 Features into 4 and 6 Epics, real review (14/14) and components; no Initiative touched |
| M7 epic-creator PR #40 | Pass. Features as main; the Initiative into 3 Epics parented on itself (patched branch); P-12 confirmed unpatched |
| M8 full chain from a fresh seed | Initiative: rfe-creator pass, strat-creator stops at P-15. RFE: the first seed was turned down by rfe-creator (no business case); the rerun passed rfe-creator, and strat-creator's review said revise 5/8 |

The compatibility lane (Claude Code 2.1.318, the version pin removed) ran
M1 and M2 with the same results; there was no lane difference.

## Findings to act on

Each has a ledger bug in `.ledger/bugs/open/` and, for the upstream ones, a
draft in `.ledger/notes/initiative-upstream-drafts/`. Two request-changes
reviews were posted 2026-11-06 from those drafts (verified on GitHub
2026-11-07): `fullsend-ai/strat-creator#100` (P-15/P-33, F2/M2, M1, P-30,
P-11, P-14, P-9) and `fullsend-ai/epic-creator#40` (P-12, P-23). P-34 was
filed 2026-11-07 as `fullsend-ai/strat-creator#108` after a four-way
pre-filing review (`.ledger/reviews/2026-11-07-p34-verification/`). Still
unfiled: P-27 (user decision: ignore unless it recurs).

| Id | Where | What |
| --- | --- | --- |
| P-15 (+P-33) | strat-creator PR #100 | Live Initiative runs fail validation on `strat-creator-auto-created`; the derived-lock guard never succeeds on an Initiative |
| F2/M2 | strat-creator PR #100 | SME freshness reads the description, not the Initiative's attachment: create fails (batch-wide), mid-run edits raise ValueError, not StaleTicket |
| M1 | strat-creator PR #100 | An RFE's STRAT lookup accepts a Cloners-linked Initiative and skips the RFE |
| P-30 | strat-creator PR #100 | A single `initiative-strategy` run accepts a Feature key |
| P-11 | strat-creator PR #100 | A single run re-creates a rubric-passed Initiative without auto-refined |
| P-14 | strat-creator (Initiatives: PR #100; RFEs: earlier) | Intake takes items rfe-creator passed but flagged needs-attention; the Initiative gate ignores opt-in |
| P-34 | strat-creator batch Workflow | One ticket's push failure fails the whole push step; Jira ends up ahead of progress |
| P-9 | strat-creator PR #100 | Latent: the registry resolves a mixed key list to rfe-strategy silently |
| P-12 | epic-creator PR #40 | The Initiative workload binds RHOAIENG; Initiatives live in RHAISTRAT |
| P-23 | epic-creator PR #40 | 4 failures in `tests/test_fullsend_package.py` |
| P-27 | Claude Code 2.1.318 | One unpinned `claude-opus-5-5` call in a Haiku-pinned probe |

## What was synthetic

- **Human sign-off:** a seeded account, `signoff-reviewer`, added
  `strat-creator-human-sign-off`. Nobody read the strategies.
- **Target Version:** `customfield_10855` as a string holding `rhoai-3.6`
  (real Jira: a version picker).
- **Emulator seed:** project RHAI, an `Outcome` issue type and the RHAI
  components were added by the scenarios; the emulator has no Approved
  transition, so rfe-creator's `--auto-approve` only warned.
- **`strat-creator-auto-created`:** seeded on Initiatives in M1 to M4 to get
  past P-15.
- **epic-creator PR #40:** the Initiative runs use the github.local test
  branch `test/initiative/pr-40/initiatives-in-rhaistrat` (one-line binding
  change, P-12).

## Not tested

- Fullsend, `fullsend run`, OpenShell, the sandbox and network policy.
- rfe-creator splits, the Approved transition, and P-14 with a real
  needs-attention Initiative (no model run produced one).
- An unbroken M8 RFE chain to Epics: strat-creator's review said revise.
  That half is covered by M6 and M7 on Features approved in M4.
- The Initiative eval dataset and a scheduled Initiative job.

## Spend

API-equivalent cost on the relay project, claude-opus-4-6:

| Chunk | Approved | Spent |
| --- | --- | --- |
| M1, M2 (both lanes) | about $35, cap $50 | $39.97 |
| M3a, M3b, M4 | about $85, cap $110 | $53.93 |
| M5 to M7 | about $40, cap $60 | $28.79 |
| M8 (two runs) | about $35, cap $50 | $24.02 |
| **Total** | | **$146.71** |

(The findings log's running total, $146.88, includes the Phase 0 relay
probes.)
