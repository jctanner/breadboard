# PR8913 Unicode display hardening and dedicated reconciliation

Owner authorized both Unicode hardening and extracting reconciliation without
changing parser/OnEvent behavior. Start clean4d59d32e2.
- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4429487257
- https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4429487261

- [x] Reproduce bidi/invisible Unicode in console/CI/caches and secret splits.
- [x] Shared text/literal normalization strips unsafe Unicode before matching.
- [x] Dedicated reconciler owns bounds/lifecycle/alias/dedup; renderer only I/O.
- [x] Preserve raw/repeated parser events, accounting, redactor context and guards.
- [x] Runtime/CLI race, patch coverage, staged lint/vet, archived replay.
- [x] Read-only claude-opus-5-5 review and repair material findings.
- [x] Signed-off commit/push and exact fork/PR head readback.

No replies/thread resolution, scope splitting, merge, deploy or live Workflow
qualification. Root ledger changes remain separate from component commits.

Red evidence /tmp/fullsend-8913-unicode-red.log: bidi/invisible controls retained
in console/CI/cache, opaque credentials split by Unicode controls unmasked;
compatibility spelling bypassed literal matches. New callback/capture regression
also verifies3raw/repeated callbacks, byte-identical captured stream and metrics,
with1sanitized display transition. Normal ordinarycafé/CJK/Arabic preserved.

NormalizeProgressText uses shared security.UnicodeNormalizer before existing
terminal/CI cleanup; same helper normalizes CLI credential aliases. PlainASCII
withoutNUL/ESC skips the Unicode scanner (all its transformations require
nonASCII/NUL/ESC). Final secret matching/truncation/cloned ownership preserved.

progressReconciler now owns all task/run/status state and reconciliation,
returns(message,show), no Printer/CI dependency. Redactor supplied per event,
not retained in component. EventRenderer dispatches/prints. Typed snapshot
callbacks remain raw by design. Moved shared text/secret helpers to progress_text,
task format to task_progress_message; original task_progress detected as rename
to task_progress_reconciler. Existing state-inspection tests only change to
renderer.progress, behavioral assertions retained. Focused runtime/CLI tests
pass; race/coverage,lint/vet/links, replay and Opus5.5 review underway.

Initial full runtime race151.697s passed93.7%, CLI targeted race, lint/vet/links
and verified325event/55line archive replay passed. Initial Opus5.5 review
confirmed extraction parity/raw callback/capture/accounting/ownership and no
high/medium findings, but found a low security regression: NFKC can compose a
pattern-only token's last letter plus accent before the secret scanner sees
it, defeating fixed/ASCII-length patterns. Also noted nil-callback registered
Unicode literals need their original form matched before transformation.

Added red tests for synthetic github/AWS-shaped token+combining accent with
and without callback, and registered raw Unicode literal with nil callback;
all failed before fix. Pattern/registered scanning now belongs to BOTH raw
and normalized redaction passes; existing conflict suppression remains. Same
raw/normalized text reuses its pass result, empty scanner fields skip work;
final fallback still scans the chosen candidate before truncation/Clone.
Follow-up final race/review underway. Inherited literal substring limits and
transient NFKC expansion/formatting changes documented as limitations, not
claims of immutable raw text or all Unicode grapheme preservation.

A superseded pre-padding-optimization focused race run hit the default10m
limit specifically in TestProgressCacheOwnsNormalizedStrings; timeout was not
raised. Root cause was expensive raw regex processing of megabyte whitespace
padding. Current scanner checks exact registered literals against full input
before shortening outer padding for pattern scanning, preserving original
nonsecret text on no-match. The optimized focused race suite passed17.966s.
New tests protect registered padded literals (standalone field/nil callback)
and pattern tokens with combining accents/outer padding. No input truncation
before secret matching was introduced.

Final Opus5.5 review confirmed no high/medium findings, composition/nil-literal
fix and trim safety, snapshot hashes unchanged. Adopted its low test-gap/doc
wording improvements: prior prefix+secret+suffix case did not trigger trimming;
now test scan(secret) and renderer label(secret), plus clarify CLI-normalized
credential aliases rather than claim all raw registered variants are normalized.
Left its optional extra-scan micro-optimization out: bounded worst-case CPU
and transient NFKC expansion remain accepted limits; final fallback retained
for conservative protection. Post-review production code unchanged.

Final production-code runtime race193.430s passed93.6%; CLI targeted race
passed1.293s, post-review corrected test race1.149s, staged lint/vet/docslinks
and original archive replay325events/55lines pass. Combined full+postreview
executable changed-line approximation158/158=100%. Reconciler task/status/
identity/lifecycle functions100%; pattern scanner's new registered-padding
branch additionally covered by corrected postreview test. Final Opus5.5 found
no high/medium issues, confirmed composition fix/extraction/trim safety; its
low test-gap/doc items fixed without further production-code changes. Kept
optional final fallback scan despite low CPU note; input still bounded by
stream line cap. No new live model Workflow qualification claimed.

No PR description references to removed task_progress.go and replay count/
excerpt unchanged, so description replacement unnecessary. Final component
commit and exact fork/PR readback pending. No replies/thread resolution,
merge/deployment or root ledger commit authorized/performed in this task.

Signed-offc58eb771fdeb286a4cce4ea9f63d897ccab45070 committed/pushed normally;
exact fork ref and PR8913 head readback verified, component clean. Final
commit hooks pass. Receipts /tmp/fullsend-8913-unicode-{pr,remote}-readback.json.
PR remains open. No review replies/thread resolution, merge or deployment.
Root ledger changes left uncommitted with unrelated ongoing workspace work.
