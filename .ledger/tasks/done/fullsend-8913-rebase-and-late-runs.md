# PR8913 upstream rebase and late-run ordering

Owner authorized rebasing feature branch onto upstream/main, repairing Wayne's
run-order finding and pushing rewritten history with force-with-lease.
Starting head51095294f55443033a94c9c0f9534209c08718f1, clean component.
Backup ref backup/8913-before-rebase-20261030-51095294f.

- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4426477333
- https://github.com/fullsend-ai/fullsend/pull/8913#issuecomment-6526707652

- [x] Fetch/rebase preserving all previous fixes and DCO trailers.
- [x] Reproduce late unseen run terminal/progress hijack, verify SDK ordering.
- [x] Bounded raw ordering metadata with credential-safe cache retention.
- [x] Race/coverage, CLI redaction/consumer, staged lint/vet/archive replay.
- [x] Read-only claude-opus-5-5 review and repair findings.
- [x] Signed-off fix, explicit expected-head force-with-lease, verify PR head.

No review replies/thread resolution, merge or deployment. Broader event scope
retained. Root ledger changes remain separate from ignored component repo.

Fetched upstream/main25811c9a8; conflict-free rebase of all6 commits.
Range-diff marks every prior patch identical; new pre-fix head a1bb032ef.
Rebased repo config now selects gateway review inference; no config edits.
Published SDK0.3.314 tarball sdk.d.ts verified run ordering at lines3814,
6314,6350,6379,6425; cached /tmp/fullsend-8913-sdk-0.3.314-sdk.d.ts.

Red tests reproduced late unseen terminal/progress/updated/agent-run hijack.
Ordering map now holds bounded redaction-safe raw order plus hash, retains
named watermark across anonymous restart, rejects stale frames before any
cache mutation. UTF16 comparator matches JS rather than Go UTF8 lexical order.
Unsafe/over1024-byte/modified IDs remain hashed only and require explicit
starts to replace a named generation. Same-hash/run-less updates still work.
First late ID promotion keeps hidden/terminal state; fresh named generation
has independent visibility. Earlier intended-new fixtures old/new were
lexically reversed and corrected to r1/r2. Late old starts also rejected,
including equal named watermark after anonymous restart; same active ID may
still explicitly reset its current generation for backward compatibility.

Full runtime final race116.249s passed,93.6% package coverage; targeted CLI
redaction/feedback/consumer race passed. Focused final run-order race test
passes including wire hidden anonymous restart -> old equal start -> r3
promotion; staged lint/vet/markdown links passed. Original verified archive
replay unchanged325 events/55 display lines. Source/header/workflow config
unchanged beyond upstream rebase and scoped display fixes.

First Opus5.5 review found the equal-old-start watermark medium in its older
snapshot; already repaired with explicit zero-hash equality guard, added wire
privacy regression. Final read-only review pending. Accepted limits remain
unorderable/over1KiB/credential-modified IDs requiring authoritative explicit
starts, and loss of history after bounded cache eviction. No raw unsafe ID
retained for ordering, only hash and empty order marker. No full CLI suite
claim or new live Workflow qualification.

Final Opus5.5 review: no material findings, snapshot/worktree hashes unchanged.
Then adopted its optional cheap hash-only hardening: retain the previous named
hash with ordering watermark and reject that exact prior name after anonymous
restart even if its text is too long/redacted to compare. Added regressions
for hidden anonymous generations following unsafe named IDs. Final focused
run-order/identity/visibility race tests passed after this hardening, staged
lint/vet/links and commit hooks passed. Full runtime race before hash-only
hardening passed93.6%; final changed executable-line approximation52/52=100%.
Runtime lifetime beyond bounded cache eviction remains outside guarantees;
unknown unorderable explicit starts remain authoritative (accepted limit).

Signed-off0540ac16975336ad754dce44f66c017726d50d55 created atop six identical
rebased patches on upstream/main25811c9a8. Force-with-lease explicitly required
origin branch still equal51095294f55443033a94c9c0f9534209c08718f1; push succeeded.
Exact PR head and origin fork ref both readback-verified, component clean.
PR remains open; gateway configuration inherited through rebase. No automated
review success claimed, review replies, thread resolution, merge or deployment.
Receipts /tmp/fullsend-8913-run-order-{pr,remote}-readback.json; final model
review /tmp/fullsend-8913-run-order-final-review-20261030/; final focused logs
/tmp/fullsend-8913-run-order-hardening{,-lint}.log. Root ledger not committed.
