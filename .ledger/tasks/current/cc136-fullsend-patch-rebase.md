# Task: CC-136 — rebase the Fullsend patch set onto current upstream

## Goal

As part of CC-136 (corsair/testbox maintenance), jtanner chose to bring
`checkouts/fullsend-ai/fullsend` and `checkouts/fullsend-ai/agents` up to
upstream `origin/main` and carry Breadboard's patch set forward instead of
pinning the old checkout. The method is the one in
[fullsend-v052-patch-rebase](../done/fullsend-v052-patch-rebase.md) (or
wherever that record now lives).

## Starting point (2026-12-01)

| checkout | was | now | behind |
| --- | --- | --- | --- |
| fullsend | `1d00009b1` (2026-11-07, v0.54.0+296) | `ce4e8f4a1` (2026-12-01) | 1,371 commits |
| agents | `e41be7b4` | `2ffecbe5` (2026-12-01) | 313 commits |

Against the new `main`, only 3 of the 12 05i build patches still applied
(0008, 0012, 0016). Most failures were upstream merges of the
jtanner-filed fixes (see
[fullsend-upstream-pr-status-20261106](../../notes/fullsend-upstream-pr-status-20261106.md)).

## Method

Both `main` branches were fast-forwarded (no local commits). The previous
patch branches were renamed `breadboard/patches-v054-pre-cc136` (kept, not
deleted). A new `breadboard/patches` was built from `origin/main` in each
checkout, one commit per surviving patch. The patch files were regenerated
from those commits, keeping their headers and updating them where the shape
changed. Verification:

- The 05i build list, applied to a clean `origin/main` archive with
  `git apply --unidiff-zero` in order, is identical to the build-tip tree.
  It is also identical with the `github.local` → `github.testbox.local`
  substitution, since no surviving build patch names `github.local`.
- The behaviour-run order (build, then mirror 0003, then 0018 and 0020) is
  identical to the branch tip. Mirror 0003 alone applies to clean
  `origin/main` with plain `git apply`, as the seed does.
- Agents 0004 on clean `origin/main` is identical to the agents branch tree.
  `make check-bundle` passes.
- `GOTOOLCHAIN=auto go build -buildvcs=false -trimpath ./cmd/fullsend` (the 05i
  command) builds from the patched archive. `go vet ./...` is clean.
  The full `internal/fetch`, `internal/scaffold`, `internal/cli` and
  `pkg/behaviourtest/...` test suites pass.
- OpenShell pin: fullsend `origin/main` still pins `OPENSHELL_VERSION=0.1.4`,
  which matches `checkouts/openshell` HEAD (detached at `v0.1.4`).

## Rebase report — fullsend

| patch | layer | outcome | evidence / notes |
| --- | --- | --- | --- |
| 0002 | — | still retired | unchanged, kept for the record |
| 0003 | mirror | reworked (context) | install-fullsend-cli now clones into `SOURCE_DIR`; same host substitution |
| **0004** | mirror | **dropped — upstream** | fullsend#9049 (`061b8228e`): skips local Podman/gateway setup when `OPENSHELL_GATEWAY_ENDPOINT` is set, same variable |
| 0005 | build | **reworked: fetch allowlist half only** | run.go half merged as fullsend#9056 (#9038): `newConfiguredHostGitHubClient`, `agentsRepoHostURLPrefix`, `withAgentsRepoHostAllowed`. `DefaultPolicy` still names only github.com's hosts, so the `defaultAllowedDomains` half stays; header rewritten |
| 0006 | build | applied (3-way, on reworked 0005) | no upstream private-forge exemption (`FULLSEND_ALLOW_PRIVATE_FORGE` absent) |
| **0007** | build | **dropped — upstream** | fullsend#9052 (`195f4fd9a`): `forge.ParseRawContentURLOnHost` |
| **0008** | build | **dropped — upstream** | fullsend#8955 (`8ef5d3d95`): `agentTokenEnvVars` sets GH_/GITHUB_ENTERPRISE_TOKEN unconditionally (#8952). 0008 still applied textually and would have duplicated it |
| **0011** | build | **dropped — upstream** | fullsend#9050 (`2e6b78bfe`): `github setup`/`set` use `newGitHubLiveClient` |
| 0012 | build | applied clean | — |
| **0013** | build | **dropped — upstream** | fullsend#9053 (`572224282`): default allowlist includes the configured host |
| **0014** | build | **dropped — upstream** | fullsend#9051 (`4f41322dd`): `githubAPIBaseURLFromEnv` for token scope; reconcile/eval use `newGitHubLiveClient` |
| 0015 | build | **reworked** | dispatch `--route` client fixed upstream (#9056). New `cutAgentsRepoURLPrefix` matches github.com's prefix plus upstream's host prefix in the offline cache scan and the route label. lint now builds its client like run (`newConfiguredHostGitHubClient`, `withAgentsRepoHostAllowed`, `useAgentsRepoHostFetch`). Tests rewritten; header rewritten |
| **0016** | build | **dropped — upstream design** | upstream (2026-11-17, `c1fc4148d`/`f0405f2b9`/`c2d251aa8`) `bindGitHubForgeHost` adds rest + `/api/graphql` endpoints for the configured server to every profile issuing `GH_TOKEN`, embedded ones included, and `githubForgeSandboxEnvLines` exports `GH_HOST` and `GH_ENTERPRISE_TOKEN="${GH_TOKEN}"` in the sandbox. That is the same effect 0016 hard-coded |
| **0017** | test | **dropped — upstream** | reverse-applies cleanly; fullsend#9732 (`6f5405d53`) |
| 0018 | test | **reworked** | upstream added `ENVIRONMENT=github-emulator` (#9732), which provisions its own Apps and mint. `external` (Breadboard's pre-seeded stack and mint) is kept beside it in env/select/slotpool; tests merged |
| **0019** | test | **dropped — upstream** | reverse-applies cleanly; `BEHAVIOUR_FEATURES` in #9732 |
| 0020 | test | applied clean | — |
| **0021** | build | **dropped — upstream** | `7914db9b5` "accept the configured GitHub server as the OIDC host" (stricter: https and port must match) |
| 0022 | build | reworked (context) | upstream renamed `h.ReadonlyRepo` to `h.RepoReadonly()`; still needed (unconditional chown remains upstream) |

## Rebase report — agents

| patch | outcome | evidence / notes |
| --- | --- | --- |
| **0001** | **dropped — upstream** | agents#1871 (#1865): triage accepts issue URLs on the configured host |
| **0002** | **dropped — upstream design** | fullsend now writes `GH_HOST` and `GH_ENTERPRISE_TOKEN="${GH_TOKEN}"` into the sandbox .env, so the provider credential and `env.sandbox` GH_HOST are redundant |
| **0003** | **dropped — upstream design** | `bindGitHubForgeHost` adds the configured server to `fullsend-github-code` (it issues `GH_TOKEN`) |
| 0004 | reworked | new pinned digests: fullsend-code `0548bcd8…`, fullsend-sandbox `bbad1fb3…`. All seven harnesses point at the local CA-bearing images; 05i still reads the base digest from the unpatched checkout |
| **0005** | **dropped — upstream** | agents#1873 (#1866): `github-host.lib.sh`; no hard-coded host remains in the ops libraries |
| **0006** | **dropped — upstream** | retro/prioritize ops use `_github_url_path` from `github-host.lib.sh`; none of 0006's removed lines remain |

## Breadboard files changed (uncommitted, for the CC-136 main thread to commit)

- `deploy/fullsend/patches/`: regenerated 0003, 0005, 0006, 0012, 0015,
  0018, 0020, 0022 and `agents/0004`. Deleted the dropped files (fullsend 0004,
  0007, 0008, 0011, 0013, 0014, 0016, 0017, 0019, 0021; agents 0001, 0002, 0003,
  0005, 0006); git history keeps them, as with 0009/0010.
- `deploy/scripts/05i-build-fullsend.sh`: build list (0005, 0006, 0012, 0015,
  0022) and comment block.
- `deploy/fullsend/behaviour/run.sh`: `BT_PATCHES` (0018, 0020) and comments.
- `deploy/fullsend/seed/seed-upstream-fullsend.py`: `MIRROR_PATCHES` (0003).
- `deploy/fullsend/seed/seed-upstream-agents.py`: `MIRROR_PATCHES` (0004).
- `scripts/bb`: patch-layer description.

## Risks / needs runtime confirmation

- **The 0016 and agents 0002/0003 drops change how the sandbox reaches the
  emulator.** Upstream's generic GitHub-server binding replaces the
  hard-coded profile endpoints and provider credential. The code paths match
  one for one (same endpoints, `/api/graphql`, placeholder-only token), but
  only a Fullsend conformance or behaviour run on the redeployed stack proves
  it. The binding requires `GITHUB_SERVER_URL` to be an https origin. If the
  run fails, the old series is on `breadboard/patches-v054-pre-cc136` and in
  git history. **Proven 2026-12-02:** conformance run 1 on corsair passed,
  with all 10 sandbox assertions green (`var/conformance/run-1`).
- The 1,371-commit jump brings new upstream behaviour (Forgejo,
  configured-host clients, OIDC host strictness, new sandbox images). Expect
  the 05i image build and seeders to surface drift that unit tests cannot.
- Upstream's `withAgentsRepoHostAllowed` only extends the policy when
  `GITHUB_API_URL` is the API of `GITHUB_SERVER_URL`
  (`<server>/api/v3`). The emulator workflows must set both consistently.

## Status

Current. The rebase and file regeneration are done and verified offline;
runtime confirmation is pending the redeploy.

## Notes

- Checkout branches: fullsend `breadboard/patches` = 8 commits on
  `ce4e8f4a1`; agents `breadboard/patches` = 1 commit on `2ffecbe5`. Both
  `main` branches are at `origin/main`. The scratch worktrees under the
  session scratchpad are disposable.
