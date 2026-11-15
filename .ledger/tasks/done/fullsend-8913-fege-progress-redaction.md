# PR8913 fege progress-redaction ordering

Owner requested follow-up on https://github.com/fullsend-ai/fullsend/pull/8913#discussion_r4424819009.
Start clean a812bfcea. Caller literal redaction precedes cleanup, which can
reconstruct opaque credentials by stripping ANSI or normalizing whitespace.

- [x] Reproduce exposed secrets in console, CI notices and retained caches.
- [x] Redact raw and normalized complete text before bounding/cloning.
- [x] Runtime race/coverage, CLI path, lint/vet and archive replay.
- [x] Read-only claude-opus-5-5 review; fix material findings.
- [x] Signed-off commit/push and exact remote/PR head verification.

No review replies/thread resolution, merge or deployment. Prior commit/push
and independent Claude review authorization persists; broader scope retained.

Confirmed five failing variants before fix: ANSI CSI/OSC splitting, whitespace
normalization, encoded newlines, and long reconstructed credentials leaking
truncated prefixes. Literal secrets containing raw tabs remained protected,
so that test guards retaining the initial raw pass. Post-fix tests check console,
GitHub Actions stderr notices, retained task metadata and status attribution.

Shared helper accepts optional caller redactor, runs it before and after
normalization, then fallback scanner, rune-bound truncation and strings.Clone.
Callback contract documents display-safe replacement markers matching actual
CLI redactSecretLiterals. No raw capture/usage accounting changes.
Focused regressions and CLI consumer race passed; full runtime race, staged
lint/vet, archived replay and Opus5.5 review are running. Evidence prefix
/tmp/fullsend-8913-fege-; independent review snapshot
/tmp/fullsend-8913-fege-opus-review-20261030/.

Initial Opus5.5 review found no material primary-fix defects but two low gaps:
overlapping literals can be partially masked before cleanup, and a split secret
whose own literal changes under cleanup needs a normalized alias. Addressed
both rather than defer: normalized-original candidate independent of raw
redaction; conflicting redacted candidates suppress the whole field. CLI
progress-only redactor includes original+normalized credential aliases in one
longest-first pass across runner/provider/runtime sources. Shared exported
NormalizeProgressText avoids text/literal cleanup drift. Existing nonprogress
redactSecretLiterals uses nil normalizer and keeps previous behavior.

Expanded tests pass including normalized short/empty variants, split tabs/CI
markers, nested literals and provider/registered secrets. Full runtime race,
CLI redaction+consumer race/coverage, lint/vet and final Opus review running.
No new live model workflow run; final independent review is read-only.

Final validation: runtime full race109.359s,93.4% statements; focused CLI
redaction/feedback/consumer race passed (whole CLI coverage1.7% is from focused
selection, not a full-suite claim). Changed executable-line approximation:
41/44=93.18%; runtime helper/normalizer100%, CLI normalized-literal helper95.5%.
Lint/vet and commit hooks passed. Verified original archive replay unchanged:
325 events,55 lines. Final read-only claude-opus-5-5 review: no material
findings; staged/worktree snapshots unchanged. Informational arbitrary partial
secret disclosure and benign overmasking are inherent literal-matching limits,
not claimed solved. Evidence /tmp/fullsend-8913-fege-final-*.log and
/tmp/fullsend-8913-fege-final-opus-review-20261030/.

Signed-off51095294f55443033a94c9c0f9534209c08718f1 pushed normally;
exact origin ref and PR8913 head verified, component clean. PR remains open.
Receipt /tmp/fullsend-8913-fege-pr-readback.json. No review replies/thread
resolution, merge or deployment. Root ledger changes left uncommitted.
