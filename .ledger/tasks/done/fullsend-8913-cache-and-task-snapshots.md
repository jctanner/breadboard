# PR8913 cache retention and sparse task progress

Owner authorized fixing Wayne's two medium findings on0540ac169.
- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4428976660
- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4428976670

- [x] Reproduce >1024-row snapshot floods and sparse task metadata loss.
- [x] Separate bounded task control/visibility from agent row admission.
- [x] Retire superseded/terminal agent rows without resetting live guards.
- [x] Presence-aware task tool/summary merge and explicit empty handling.
- [x] Runtime/CLI race, coverage, staged lint/vet, archive replay.
- [x] Read-only claude-opus-5-5 review and repair material findings.
- [x] Signed-off commit/push and remote/PR head verification.

Keep owner-authorized broad event scope. No comments/replies/thread resolution,
merge, deployment or live Workflow runs. Root ledger commit remains separate.

Red evidence /tmp/fullsend-8913-cache-red.log: 1000+500 agents over20 unchanged
SDK-like array snapshots printed30000agentlines, not1500. Sparse task progress
also erased retained Bash/Running tests context. SDK0.3.314 definitions verify
last_tool_name and summary optional and mcp_task summary emitted once/change.

Replaced clear-all with bounded admission. Up to1024 task controls retain run
watermarks, hidden/terminal state and sanitized parent display independently.
New run retires old task rows; first late ID promotion keeps anonymous state.
Terminal parent retires agent rows and blocks every later agent snapshot, so
cleanup cannot reflood final agents. Up to1024 agent rows/task; new-agent
admission stops at shared16384 display-row threshold. Parent mirrors can add
at most1024 more entries. Overflow does not evict tracked rows or controls;
new task IDs beyond1024 are ignored for this renderer's lifetime. Retirement
frees agent capacity; existing rows always remain updateable.

Optional task strings decode with presence flags; null/malformed absent,
explicit empty clears. Summary survives sparse counters and pause/resume;
non-running display hides it, terminal/newrun clears it. Terminal result
summary remains excluded. Old identity regression adjusted7to5 active rows
because2superseded rows are now intentionally retired, output count unchanged.
Targeted tests pass. Full runtime/CLI race, lint/vet, replay and Opus review
running. Evidence /tmp/fullsend-8913-cache-*.log.

Full runtime race144.665s passed93.6%, changed executable-line approximation
72/72=100%; changed cache/string helpers100% by go tool cover. CLI focused
redaction/consumer race, lint/vet/links and original archive replay325events/
55displaylines pass. Opus5.5 read-only review found no material defects,
confirmed both human findings fixed; review hashes unchanged. Adopted low
cost/doc improvements: terminal retirement skips scanning when agents==0,
repeat100terminal records regression, clarify identities held for renderer
lifetime and wrap prose. Also standardized new helper doc comments. Final
focused race/lint covers these small post-review refinements, not a second
full runtime suite claim. Larger bounded memory ceiling (~70MiB worst-case
row fields) accepted to support concurrent producer-size snapshots; parent
row mirrors intentionally retained alongside authoritative control cache.
Review /tmp/fullsend-8913-cache-opus-review-20261030/.

Final focused race30.583s passed after scan guard/doc/comment refinements;
final staged lint/vet/links and commit hooks passed. No second full-suite
claim after this tiny post-review refinement. Replay remains325events/55lines,
so the PR example does not need replacement. Raw capture/accounting untouched.

Signed-off4d59d32e2237000eae2abd030f902dc105972e6e pushed normally to origin
feature branch. Exact fork ref and PR8913 head readback verified, component
clean. PR remains open; no comments/replies/thread resolution/merge/deploy.
Receipts /tmp/fullsend-8913-cache-{pr,remote}-readback.json. Root ledger
changes remain uncommitted alongside unrelated ongoing work.
