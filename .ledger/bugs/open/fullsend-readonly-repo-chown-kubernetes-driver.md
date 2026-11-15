# readonly_repo fails on OpenShell's Kubernetes driver: the .git chown assumes an identity the driver does not provide

Found 2026-11-08 in the behaviour-test T2 run (BT-B4), in two review
scenarios: `fix-authorization.feature` (only the registered review bot's
changes-requested review starts fix) and `fork-bash-routing.feature`. Both
failed with:

```
chown: changing ownership of '/sandbox/workspace/target-repo/.git/...': Operation not permitted
Error: read-only repo enforcement failed: exit code 1
```

## Cause

`fullsend run` step 8c, `internal/cli/run.go` (line 2527 at upstream
`1d00009b1`, the commit our checkout tracks), runs inside the sandbox:

```
find <repo> -path '*/.git' -prune -o -not -type l -exec chmod a-w {} + &&
  chown -R sandbox:sandbox <repo>/.git && chmod -R u+w <repo>/.git
```

The chown assumes the exec user can hand `.git` to the image's `sandbox`
user. Two facts on bb's stack rule that out:

- OpenShell 0.1.4's Kubernetes driver gives the sandbox a numeric workload
  identity (driver config, OpenShift SCC range, or the default 10001) and
  runs the agent container as that uid with `runAsNonRoot`,
  `capabilities.drop: [ALL]` and `allowPrivilegeEscalation: false`. The
  driver's boundary confirmation enforces this and fails the sandbox
  otherwise, and the supervisor overrides any policy `run_as_user` with the
  numeric identity. Read from a live sandbox pod's spec and confirmed from
  the driver source; by design (OpenShell#1959).
- In the sandbox images the stack serves, `sandbox` is uid 998 (verified in
  both the fullsend-code build the review harness pins and the
  fullsend-sandbox build).

In the failing runs, the `chmod a-w` on the working tree succeeded. It sits
before the chown in the `&&` chain, and `chmod` requires ownership, so the
exec user owns the working tree it extracted. `find` prunes `.git`, so the
chain says nothing about it; the green e2e rerun with the workaround shows
the extracted `.git` is writable to the exec user — the workaround's final
`chmod -R u+w` runs in the same chain, and the review scenarios pass.

A probe pod with the same security context reproduced it: `id` reports 10001,
`chown -R sandbox:sandbox` exits 1 with EPERM, and `chmod -R u+w` succeeds.
The Docker driver does not show the problem: there the exec identity is
resolved from the image's declared `USER` — commonly the image's own
`sandbox` user — so the chown is a permitted self-chown, not a root
privilege (OpenShell's boundary rejects uid 0). Every `readonly_repo: true`
harness fails on the Kubernetes driver as deployed (the numeric workload
identity never matches the image's `sandbox` user). Of the agents repo's
harnesses, `harness/review.yaml` sets it, as does the
`examples/link-check/harness/link-check.yaml` example.

## Local workaround

`deploy/fullsend/patches/0022-chown-the-readonly-repo-git-dir-only-as-root.patch`
is in the 05i build list. It runs the chown only when `id -u` is 0, because a
non-root exec user already owns what it extracted. The command moves into
`readonlyRepoCommand`, which has two tests: the non-root path, and the guard.

Verification:

- Old command as non-root: exits 1. New command: succeeds, and leaves the
  working tree read-only and `.git` writable.
- `go build ./...` and `go vet ./internal/cli/` pass.
- The new tests and the `TestForceRemoveAll*` tests pass.
- End to end: the 2026-11-08 T2 rerun with the patched binary (built 18:57)
  passed the full behaviour suite, including both previously-failing review
  scenarios.

The workaround does not fix one limitation. As non-root owner, the agent can
`chmod` the tree back, so on this driver read-only is advisory. (Under
OpenShell no driver execs as root — the sandbox boundary rejects uid 0 —
so the patch's root guard is belt-and-braces for exec environments outside
OpenShell.)

## Upstream

No duplicate was found on 2026-11-08. Searches: readonly_repo, chown sandbox,
"read-only repo enforcement", kubernetes driver non-root. Related issues:

- fullsend#9048 (ours; closed 2026-11-09, fixed image-side in #9195):
  another Kubernetes-driver/uid mismatch.
- fullsend#7927: another readonly_repo gap.

Checked against upstream OpenShell `v0.1.8-pre.4` on 2026-11-09: the
Kubernetes driver's numeric workload identity is unchanged (default 10001,
config/SCC resolution, `run_as_user` override), and OpenShell#5034 reaffirms
the design while asking only for account-name reconciliation. Not fixed by
upgrading. The VM driver moved the other way (OpenShell#5131: it now runs as
the image's `sandbox` account), and Docker/Podman already use image-declared
identity (#2331, #2509), so the exec identity's relationship to the image's
`sandbox` user differs per driver and cannot be assumed.

Filed 2026-11-09 as fullsend-ai/fullsend#9211, after two four-advisor
pre-filing review rounds (GLM, DeepSeek, Claude Code, Codex) and a live
re-check of the related issues (#9048 closed by #9195 that morning, #7927
still open). The draft text is gap-draft 28 in the personal-assistant
workspace's notes/fullsend/gap-drafts/.

### Draft issue (fullsend-ai/fullsend)

**Title:** `readonly_repo` harnesses fail on OpenShell's Kubernetes driver: the `.git` chown assumes an identity the driver does not provide

### What happens

With OpenShell 0.1.4 (the version pinned in
`.github/scripts/openshell-version.sh`) and its Kubernetes compute driver,
every harness with `readonly_repo: true` fails on that driver as deployed —
the numeric workload identity never matches the image's `sandbox` user —
before the agent starts. `review` is one of them. `fullsend run` makes the
target repo read-only (`internal/cli/run.go`, step 8c) with:

```
find <repo> -path '*/.git' -prune -o -not -type l -exec chmod a-w {} + &&
  chown -R sandbox:sandbox <repo>/.git && chmod -R u+w <repo>/.git
```

The chown fails with EPERM on `.git`, and the run stops:

```
chown: changing ownership of '/sandbox/workspace/target-repo/.git/HEAD': Operation not permitted
...
Error: read-only repo enforcement failed: exit code 1
```

The Kubernetes driver gives the sandbox a numeric workload identity — from
driver config, an OpenShift SCC uid range, or the default 10001 — and runs
the agent container as that uid with `runAsNonRoot: true`,
`capabilities.drop: [ALL]` and `allowPrivilegeEscalation: false`. This is by
design (OpenShell#1959): the driver's boundary confirmation enforces it and
the sandbox supervisor overrides any policy `run_as_user` with the numeric
identity. In the image the harness pins, the `sandbox` user is uid 998. A
process running as 10001 without CAP_CHOWN cannot change ownership to any
other uid:

```
$ id
uid=10001 gid=10001 groups=10001
$ getent passwd sandbox
sandbox:x:998:998::/sandbox:/bin/bash
$ mkdir -p /tmp/t/.git && touch /tmp/t/.git/HEAD
$ chown -R sandbox:sandbox /tmp/t/.git; echo $?
chown: changing ownership of '/tmp/t/.git': Operation not permitted
chown: changing ownership of '/tmp/t/.git/HEAD': Operation not permitted
1
```

This does not fail on the Docker driver. There the exec identity is resolved
from the image's declared `USER` — for these images the `sandbox` account —
so the recursive chown to itself is a permitted no-op, not a root privilege
(OpenShell's boundary rejects uid 0 outright). The failure is specific to
drivers whose exec identity is independent of the image's user: the
Kubernetes driver (on OpenShift, SCC uid ranges make the uid arbitrary per
namespace), and, on Docker/Podman, any image that declares no `USER` (which
gets a synthesized 1000:1000 identity).

### The identity model is per driver, and 0.1.8 does not change it

Checked against OpenShell `v0.1.8-pre.4`: the Kubernetes driver's numeric
workload identity is unchanged, and OpenShell#5034 reaffirms it as by design
while asking only that the account name resolve for display. The VM driver
moved the other way (OpenShell#5131: sandboxes now run as the image's
`sandbox` account), and Docker/Podman already use image-declared identity
(#2331, #2509). So a workload cannot assume its exec identity relates to the
image's `sandbox` user, and the chown cannot succeed on the Kubernetes
driver as written.

One possible direction on the Kubernetes side: configuring the driver's
`sandbox_uid` to match the image's `sandbox` user would make the chown a
no-op — at the cost of running every sandbox as a well-known uid baked into
public images, which is what #1959's numeric identity avoids. The alternative
we carry locally is guarding the chown so it runs only for a root exec user.

### What should happen

A `readonly_repo` harness runs on the Kubernetes driver too. Its working tree
is read-only to the agent, and `.git` stays writable to it — whether by an
identity match, a guarded chown, or another mechanism.

### How to reproduce

1. Deploy OpenShell 0.1.4 with the Kubernetes compute driver.
2. Run a harness with `readonly_repo: true` (for example `review`) against a
   pull request. The sandbox is created from the harness's pinned image
   (`review` pins `ghcr.io/fullsend-ai/fullsend-code@sha256:8c5953b8…`).
3. The run fails at step 8c with "Could not make repo read-only (exit 1):
   …" and "Error: read-only repo enforcement failed: exit code 1".

The chown can also be checked without OpenShell. Run the image as uid 10001
with all capabilities dropped, create a directory and a file as that uid,
then try `chown -R sandbox:sandbox` on them.

### Context

Found running Fullsend's behaviour suite against a Kubernetes-hosted stack.
The two review scenarios in `fix-authorization.feature` and
`fork-bash-routing.feature` fail this way. Here, the exec user already owns
the working tree it uploaded, so `chmod a-w` works and only the chown fails;
the end-to-end rerun with our workaround shows the extracted `.git` stays
writable too (its final `chmod -R u+w` runs in the same chain, and the
review scenarios pass).

One consequence goes beyond the failure. When the agent runs as the owner of
the tree, `chmod a-w` alone does not stop it from writing: the owner can
`chmod` the files back. So on this driver, read-only cannot rest on file
modes alone.

We carry a local workaround that runs the chown only when the exec user is
root; with it, our behaviour suite passes end to end on the Kubernetes
driver, including both previously-failing review scenarios.

Related: #9048 (since fixed image-side in #9195), the same Kubernetes
numeric-identity mismatch seen in the `fullsend-code` image — its triage
independently confirmed the uid-10001 seeding identity; #7927, another
`readonly_repo` gap; OpenShell#5034, which reaffirms the Kubernetes
driver's numeric identity as by design.

## Handoff notes for CC-20 (added 2026-11-09, after filing #9211)

Context beyond the draft and the review record, for whoever drives the
upstream fix. Not filed upstream; local knowledge only.

**Patch-0022 details relevant to a PR:**

- The root branch of the guard is unreachable under OpenShell on every
  driver: the sandbox boundary rejects a uid-0 workload identity outright
  (boundary_server.rs:348), and no driver execs as root. The guard exists
  to preserve behavior for exec environments outside OpenShell; if
  upstream would rather delete the chown entirely, that is a real option —
  the decision was left to them in the issue.
- The two tests have known, accepted weaknesses: the guard test
  (TestReadonlyRepoCommand_ChownsOnlyAsRoot) is a string match and never
  executes the root path; the non-root test skips when run as root (so a
  root CI container exercises neither path), and its `.git`-writability
  assertion is trivially satisfied (HEAD is created 0644 and never
  stripped, and `chmod -R u+w` is a no-op on it). If upstream wants
  stronger tests, creating `.git` files read-only first would make the
  final chmod meaningful.
- The patch's doc comment and prose header were reworded on 2026-11-09 to
  the identity-mismatch framing; the diff body (the guard and tests) is
  unchanged from what passed the e2e rerun.

**Verification how-tos:**

- Image uid check (the fact the draft attributes to the images):
  `docker run --rm --entrypoint grep fullsend-code-local:k3s ^sandbox /etc/passwd`
  — 998 in both fullsend-code-local:k3s and fullsend-sandbox-local:k3s,
  the CA-bearing local builds the stack serves for the harness pins.
- OpenShell v0.1.8-pre.4 source was checked in a scratch clone at
  /tmp/openshell-upstream-check on testbox (volatile; re-clone from
  github.com/NVIDIA/openshell if gone). Our pin's source is the durable
  checkout at checkouts/openshell (5a7728c30 = the 0.1.4 SHA pin).
- The green e2e rerun log is /tmp/breadboard-bt/behaviour-test.log on
  testbox (also volatile): full suite `ok ... 7462.788s`, both
  previously-failing review scenarios PASS.

**Filing mechanics and review record:**

- Filed via draft 28 in the personal-assistant workspace
  (notes/fullsend/gap-drafts/28-*.md, scripts/file_single_draft.py,
  filed-issues.json). The two-round four-advisor review record is
  /tmp/council-0022/ on the assistant machine (memo + 12 reports; volatile
  — copy into the ledger if it should survive reboots).

**Deliberately left un-filed:**

- A companion question to OpenShell about the identity semantics (their
  k8s driver overriding policy run_as_user with a numeric identity, per
  #1959/#5034) was considered and left as an owner decision, not an issue.
  The filed draft already frames the mismatch as fullsend's assumption;
  engaging OpenShell separately is optional and unchecked.

**Upstream responsiveness calibration:**

- #9048 (the sibling image-side bug) was triaged by the bot within ~2
  minutes of filing, with the diagnosis verified against the repo and a
  direction proposed; a human-authored PR (#9195) merged six days later.
  Its triage independently confirmed the uid-10001 seeding identity, which
  corroborates this issue's premise.
