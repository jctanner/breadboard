# PR8913 sparse derived state and retained allocation fixes

Owner authorized fixing both new medium bot findings on34fc739f6.

- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4424622399
  Preserve producer state/optional lifecycle fields through reconciliation;
  derive display state after merging sparse metadata. Keep fallback for new rows.
- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4424622410
  Ensure bounded normalized strings own proportional backing allocations.

- [x] Red parser/renderer and padded allocation regressions.
- [x] Repair sparse queue/retry/skip and explicit clearing/new-attempt behavior.
- [x] Clone final text shared by task/status caches.
- [x] Race/coverage, CLI, staged lint/vet and archived stream replay.
- [x] Read-only claude-opus-5-5 review; fix material findings.
- [x] Signed-off commit/push and exact remote/PR head verification.

Broader status scope remains authorized. No review replies/thread resolution,
merge, deployment or new live workflow runs.

Reproduced all three sparse false transitions (queued→running, retrying→running,
skipped→failed). Retained-heap regression measured101,548,552 bytes before fix
for32 task and32 status rows carrying96 one-character fields padded by1MiB.
The sanitizer allocates its own large backing buffer; a comparison only with
the original input pointer would miss that allocation. Final clone breaks it.

Preserved AgentState and Skipped/SkippedSet, reconciled presence-aware lifecycle
metadata before derived display state and terminal guards. New attempts/fresh
queues clear prior execution data. Shared numeric merge helper preserves the
existing path for normalized events without producer-state metadata.

Read-only Opus5.5 review confirmed both primary fixes and found one real
quota-queue advancement defect already exposed by the new transition test:
old sparse retry may omit queuedAt. Repaired by permitting a fresh queue
without a prior queue timestamp, still bounded by known startedAt. Added wire
terminal parent/completed/skipped regressions. Reviewer did not edit files; its snapshot hashes matched at completion.
The guard correction and terminal-wire test additions were then validated.
Evidence /tmp/fullsend-8913-sparse-opus-review-20261030/; red logs
/tmp/fullsend-8913-{sparse,allocation}-red.log. Final race/lint pending.

Completed: full runtime race passed111.464s,93.4% package statements;
changed executable lines53/53 (100%), reconciliation/metadata merge/advancement/
text bounding functions100%. CLI iteration consumer race passed. Staged lint,
vet and commit hooks passed. Original verified archive replay unchanged:
325 events,55 display lines; no PR example replacement needed. No new live
Workflow capture or inference validation claimed.

Signed-off a812bfcea467ca14d0ae95c7bec0542991cfe68f pushed normally. Exact
remote ref and GitHub PR head verified, component clean. Receipt:
/tmp/fullsend-8913-sparse-pr-readback.json. PR remains open; no thread
resolution, review reply, merge or deployment performed. Root ledger changes
remain uncommitted alongside unrelated owner work.
