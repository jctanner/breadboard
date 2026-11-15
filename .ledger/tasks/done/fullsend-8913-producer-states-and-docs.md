# PR8913 producer-state mapping and runtime documentation placement

Owner requested addressing new review comments. Start at clean a4c647466 on
fix/8908-claude-workflow-progress; PR remains open at that exact head.
Review snapshot: /tmp/fullsend-pr8913-reviews-20261030/.

- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4424034375
  Agent schema only has start/progress/done/error. Derive queue/skip/retry
  from queuedAt/startedAt, attempt/lastAttemptReason, and skipped metadata.
- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4421708915
  Move the Claude-specific progress section to docs/runtimes/claude.md.

Read-only inspection of installed 2.1.312 bundle confirms the four-value
agent enum, one-based attempts, queued/no-start timestamps, skipped error
flag, and stalled/throttled/user-retry reasons. Evidence slices:
/tmp/fullsend-8913-schema-state-evidence-20261030.txt.
The producer emits intermediate error records before retry attempts; task
terminal guards must remain strict while agents can advance to a demonstrably
newer attempt. All new wire fixtures must match the actual four-state enum.

- [x] Reproduce wrong queue/skip state and missing retries.
- [x] Implement producer-derived agent states and attempt metadata display,
  stable fingerprints and monotonic guards; replace schema-invalid fixtures.
- [x] Move runtime docs and update links.
- [x] Runtime/CLI race, coverage, staged lint/vet/links, archived replay.
- [x] Read-only claude-opus-5-5 review; repair material findings.
- [x] Signed-off commit/push, exact remote/PR head readback.

Broader scope remains authorized. No review replies, labels, merges, live
Workflow inference or deployment. Existing commit/push/review permissions apply.

Validation (2026-10-30): full runtime `go test -race -coverprofile=... ./internal/runtime -count=1` passed, 93.4% statements; changed state mapper 100%, merge/render 100%, advancement helper80%. Focused Workflow race tests and CLI TestIterationEventHandler race tests passed. Staged make lint passed (gofmt/vet/markdown links). Verified original archive replay:325 normalized events,55 display lines, now includes supplied attempt1 metadata. No new live312qualification.

First read-only claude-opus-5-5 review found no high/medium issues, identified low stale quota-wait regression and higher-attempt queue guard inconsistency plus docs example mismatch. Addressed all three; added late-running/late-queue quota-wait regressions and higher-attempt queue test. Final read-only review pending. One expected timestamp fixture was corrected after first review snapshot; first manifest mismatch reflects that agent edit, not reviewer mutation.
Evidence: /tmp/fullsend-8913-state-final-race.log, -final-focused.log, -cli.log, -replay.log, -final-lint.log; review snapshots /tmp/fullsend-8913-state{-final,}-review-20261030/ (initial exact path: /tmp/fullsend-8913-state-claude-review-20261030/).

Final Opus5.5 review completed read-only, staged/worktree hashes unchanged; no high/medium findings. Identified failed-quota-wait stale-snapshot variant plus prose wrap. Extended the queue watermark guard to every stored row with queue timestamp but no execution timestamp (including failed waits), and added old-running/old-error-after-wait-failure regression. Fixed wrapping. These small final corrections are verified by tests; no third model review claimed. Final race/lint logs: /tmp/fullsend-8913-state-commit-{race,lint,focused}.log. Earlier final snapshot executable changed-line coverage98/100=98%; per-function advancement80%, mapper/merge/render100%.

Signed-off commit34fc739f604c338fa36d842074e2957043be24fa pushed normally to origin/fix/8908-claude-workflow-progress and verified via git ls-remote. Component clean. Final full runtime race suite passed93.4%, focused final state tests passed, staged lint and commit hooks passed. PR description/head API verification pending.

PR API readback verified exact34fc739f6 head and refreshed replay excerpt with supplied attempt numbers; title preserved. Receipt /tmp/fullsend-pr8913-state-description-20261030/readback.json. All requested review work complete; upstream PR remains open. No review replies, thread resolution, merge or deployment. No root-ledger commit in this task.
