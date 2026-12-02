# CC-136: corsair (testbox) maintenance — sync, origins, `*.testbox.local`, redeploy

Date: 2026-12-01 → 2026-12-02. Host: corsair (`testbox`, 192.168.1.145).
Agent: Claude Opus 5.5, launched by the Command Center at jtanner's request.

## Outcome

Corsair now runs a **fresh** Breadboard stack on `BREADBOARD_DOMAIN=testbox.local`
with a new NameConstraints-critical internal CA, built entirely from local
source (`BREADBOARD_IMAGE_SOURCE=local`) of the synced checkouts, including
Fullsend at current upstream `main` with a rebased patch set. All public
service names pass a verified-TLS smoke test against the new CA. Nothing was
pushed upstream.

Still open: relay upstream accounts (jtanner), then relay projects/tokens and
dependent secrets (agent), Workflow Dojo deploy, re-entry of non-generated
credential secrets, a Fullsend runtime conformance run, and client steps.

## Decisions (jtanner, 2026-12-01)

| question | decision |
| --- | --- |
| Domain switch / CA migration | **Fresh cluster** (not in-place CA migration) |
| Restore data into the fresh stack | **None — start clean** (backups kept) |
| Hand-entered secrets | **Delete namespace entirely**; re-enter afterwards |
| Export old CA private key for rollback | **No** |
| Image source | **All local source builds** |
| Fullsend | **Rebase the patch set onto latest upstream now** |
| Relay | jtanner sets up upstream accounts; agent then makes projects/tokens/k8s secrets |

Why a migration was unavoidable: corsair still ran the original
**unconstrained** root (no NameConstraints, 174 days old) on the default
`local` domain. Current `check_ca_compatibility.py` refuses that CA for any
domain, including `local`, so any redeploy from current code needed the
documented CA migration or a fresh install.

## 1. Breadboard rebase

- Before: `main` 9 ahead / 67 behind `origin/main` (1ec15cee5). None of the 9
  local commits were upstream (not even patch-equivalent).
- Rebased all 9 (CC-20 ledger updates, BT-B4, CC-15 initiatives harness +
  dashboard job-overrides, review-finding bugfiles, #9211 patch 0022, vertex
  retirement). Conflicts in `.ledger/PLAN.md`, `deploy/pipeline-agent/Dockerfile`,
  `deploy/scripts/05b-build-agent.sh` resolved by keeping both sides (upstream
  TLS/Node hardening + local `CLAUDE_CODE_VERSION`/`AGENT_IMAGE_TAG`).
- Old tip kept: branch `backup/main-pre-cc136-20261201` (c729e5259).
- Branch `initiative-tests` (51 automated publish commits) left untouched.
- Untracked files (`.ledger/reviews/`, SESSION_*.sh, seed-model-relay.py,
  pr7 follow-up note) preserved.
- New local commits on top (not pushed):
  - `deploy: point clone inventory at moved component repositories`
  - `make: pass BREADBOARD_IMAGE_SOURCE through sudo to deploy-all` (bug:
    `BREADBOARD_IMAGE_SOURCE=local make host-deploy-all` silently deployed pins)
  - `demos(fullsend-claude-workflow): follow BREADBOARD_DOMAIN instead of *.local`
  - `fullsend: rebase the patch set onto current upstream main (CC-136)`
  - `deploy: define SCRIPT_DIR in 28-deploy-hooksink.sh` (bug: deploy-all
    stopped at hooksink with `SCRIPT_DIR: unbound variable`)
  - this note.
- GitHub SSH from corsair was denied at first; jtanner added corsair's key to
  GitHub during the session, and all remotes now use `git@`.

## 2. Component repositories

Inventory source: `deploy/scripts/00-clone-component-repos.sh` and
`deploy/dependencies.json`. Every new location was confirmed with
`git ls-remote` (same HEAD as the redirecting old path) before rewriting.

| repo | old origin | new origin | branch | ahead/behind before → after | local work kept |
| --- | --- | --- | --- | --- | --- |
| github-emulator | jctanner/github-emulator | **fullsend-ai/github-emulator** | main | 0/221 → 0/0 | stash@{0} (2026-10-26 rebase stash) |
| gitlab-emulator | jctanner/gitlab-emulator | unchanged | main | 0/1 → 0/0 | 3 uncommitted UI edits (web.css, base.html, repo_job_detail.html) |
| jira-emulator | jctanner/jira-emulator | unchanged | main | 1/10 → 1/0 | docs commit rebased (6dc2948); `backup/main-pre-cc136-20261201` |
| markov | vokramd/markov | unchanged (already moved) | main | 0/78 → 0/0 | — |
| markovd | vokramd/markovd | unchanged (`.git` suffix normalised) | main | 0/5 → 0/0 | branches feat/cli-run-start-times, feat/run-scheduling |
| observatory | opendatahub-io/observatory | **jctanner/observatory** | main | 0/1 → 0/0 | branch feature/chat-knowledgebase (1 commit) |
| model-relay | jctanner/model-relay | unchanged | main | 0/24 → 0/0 | branch feat/vertex-upstream-accounts |
| hooksink | — (missing) | jctanner/hooksink (cloned) | main | new | — |
| fullsend-ai/fullsend | https fullsend-ai/fullsend | git@ fullsend-ai/fullsend | main | 0/1371 → 0/0 | all pr-*/verify-*/cc20-* branches; old series on `breadboard/patches-v054-pre-cc136` |
| fullsend-ai/agents | https fullsend-ai/agents | git@ fullsend-ai/agents | main | 0/313 → 0/0 | pr-*/verify-* branches; `breadboard/patches-v054-pre-cc136` |
| org-pulse-core | jctanner-red-hat-data-services fork | unchanged; **added `upstream`** red-hat-data-services | feature/configurable-github-api-url | 1 commit rebased onto upstream v2.0.102 | `backup/feature-configurable-github-api-url-pre-cc136-20261201` |
| rhai-org-pulse | jctanner-red-hat-data-services fork (+upstream) | unchanged | feature/configurable-forge-hosts | 2 commits rebased onto upstream v1.0.687 | `backup/feature-configurable-forge-hosts-pre-cc136-20261201`; owners.js conflict took upstream (org-explorer view removed) |
| workflow-dojo | jctanner/claude-workflow-dojo | **jctanner/dojo** (renamed) | main | 0/33 → 0/0 | — |
| openshell | NVIDIA/openshell | **ai-openshell/openshell** | detached v0.1.4 (pinned) | local main ff'd; HEAD stays v0.1.4 | — |
| agent-eval-harness | opendatahub-io/agent-eval-harness | **fullsend-ai/agent-eval-harness** | main | 0/105 → 0/0 | — |
| context-inspector | jctanner/context-inspector | unchanged | main | 0/0 | — |

Fork feature branches are now ahead/behind their fork remotes (rebased
locally, not pushed). Runtime references to old URLs remain and still work via
GitHub redirects: `src/dashboard/k8s_orchestrator.py`, `src/dashboard/webapp.py`,
`scripts/run_eval.sh`, `var/demos/end-to-end/vars.yaml` (agent-eval-harness),
`var/demos/hallucination-detection/vars.yaml` (observatory).

### Release / "latest" per component

Breadboard pins CalVer GHCR images in `deploy/release-images.json`, but
jtanner chose local source builds, so every service runs from the synced
checkout `main` (newer than releases where commits follow a tag):

| component | newest release | deployed |
| --- | --- | --- |
| model-relay | 2026.12.01 (+4 commits on main) | source build of main 4e08ac6 |
| github-emulator | 2026.11.21, now `ghcr.io/fullsend-ai/github-emulator-k3s` (+4) | source build of main 5071162 |
| gitlab / jira / hooksink | 2026.11.15 / 2026.11.15.1 / 2026.11.15 (= main) | source build |
| dashboard, fullsend-dashboard, proxy | breadboard 2026.11.15 (lacks local job-overrides) | source build of local main |
| markov | v0.2.2 (SemVer) | source build of main 718f611 |
| markovd, observatory, org-pulse, dojo | no CalVer releases | source build |
| fullsend / agents | — | upstream main ce4e8f4a1 / 2ffecbe5 + rebased patches |
| OpenShell | 0.1.4 (pinned by Fullsend) | v0.1.4 |

The pins in `release-images.json` were **not** bumped; the github-emulator pin
should move to the fullsend-ai GHCR namespace when it is next updated.

## 3. Fullsend patch rebase

Full report: [cc136-fullsend-patch-rebase](../tasks/current/cc136-fullsend-patch-rebase.md).
Against upstream main, 9 of 12 build patches no longer applied. Upstream
merged/replaced most (fullsend#9049–9056, #8955, #9732, agents#1871, #1873;
GH_HOST/GH_ENTERPRISE_TOKEN profile design replaces 0016 and agents 0002/0003).
Kept: build 0005 (allowlist half), 0006, 0012, 0015, 0022; mirror 0003;
behaviour 0018, 0020; agents 0004. Verified offline (tree comparison, go
build/vet, touched test suites, agents `make check-bundle`). **A runtime
conformance/behaviour run on the new stack is still required**, especially for
the dropped sandbox-to-emulator patches.

## 4. Backups

| what | where |
| --- | --- |
| Live relay `/data` (before any change) | `backups/cc136-20261201/model-relay/pvc-hostpath-live.tar.gz` (0600) |
| **Cold backup of every PVC** (all workloads scaled to 0) | `/data/backups/cc136-20261201/cold/*.tar.zst` (root, 0700; `SHA256SUMS`, `SIZES`; all pass `zstd -t`) |
| Partial live `backup.sh` run (stopped; superseded) | `backups/2026-12-01_231054/` |
| Old CA public cert | `backups/cc136-20261201/old-internal-ca-public.crt` (SHA-256 `90:44:B2:66:…:92:7C`) |
| New CA public cert | `backups/cc136-20261201/testbox-internal-ca.crt` (SHA-256 `67:FD:ED:AD:74:DE:B9:51:69:A8:6E:4B:26:23:10:8C:C1:5A:82:13:0C:F3:AF:F3:31:CA:A6:97:C5:F3:39:B7`, expires 2036-11-29) |
| Old `.markovd-cli-config.toml` | `backups/cc136-20261201/markovd-cli-config.toml.bak` (0600) |

Cold archive sizes: pipeline-artifacts 6.2G (92G raw), gitlab 2.2G, github
1.2G, others < 200M. No Secret (including the old CA key) was exported.

Note: `openssl x509 -fingerprint -sha256` combined with `-ext …` prints a
different value on this host; use the plain form or `-outform DER | sha256sum`.

## 5. Wipe and redeploy

1. Suspended CronJobs; scaled every Deployment/StatefulSet in `ai-pipeline`,
   `gitlab-runner`, `openshell-system` to 0; cold backup.
2. `helm uninstall openshell`; `kubectl delete namespace ai-pipeline
   gitlab-runner openshell-system` (PVs reclaim `Delete`; storage dir emptied).
   `openshell-sandboxes` (empty, unreferenced) and `agent-sandbox-system` kept.
3. `make host-deploy-all BREADBOARD_DOMAIN=testbox.local
   BREADBOARD_IMAGE_SOURCE=local BREADBOARD_UPDATE_HOSTS=1 FORCE_REBUILD=1`
   → log `logs/cc136-deploy-all-20261201.log`. All builds and deploys succeeded
   up to `28-deploy-hooksink.sh` (SCRIPT_DIR bug, fixed and committed).
4. Resumed the remaining deploy-all steps verbatim (hooksink, GitLab runner,
   OpenShell, ingress proxy, mint, Actions runner, Fullsend seed, waits,
   validations) → `logs/cc136-deploy-resume-20261202.log`, exit 0.
   test-cluster, test-certificates and test-application all PASSED; Fullsend
   seed reported `seeded`.

Corsair `/etc/hosts` gained the managed `# Breadboard services` line
(127.0.0.1 → `*.local` and `*.testbox.local` names). The pre-existing
`192.168.1.145 testbox dashboard.local …` line was left as is.
`.markovd-cli-config.toml` now points at `https://markovd.testbox.local`
(its token predates the new markovd and needs renewing).

## 6. Smoke test (2026-12-02, verified TLS against the new CA via 192.168.1.145)

| check | result |
| --- | --- |
| 22 workloads Running; 12 Certificates Ready | pass |
| dashboard, fullsend, github, gitlab, jira, markovd, observatory, mlflow, orgpulse, hooksink → `/` | 200, cert verifies |
| relay `/` 307, relay-api `/` 404, hooksink-admin `/` 307 | cert verifies (expected redirects/404) |
| `github.local` on the new proxy | TLS verify fails (expected: `.local` no longer in SANs) |
| GitHub REST repo, `git ls-remote` over HTTPS, `/ui/` | 200 / HEAD 977fd74 / 200 |
| Jira serverInfo, `/myself` (admin) | ok / 200 |
| GitLab `/api/v4/version`; runner registered | 17.11.0 emulator / yes |
| Relay `/healthz`; admin API with key / without | 200 / 200 / 401 |
| Relay inference `/v1/models` without key | 401 (authenticated inference waits on upstream setup) |
| markovd `/healthz`, observatory `/health`, mlflow `/health`, org-pulse `/api/healthz`, hooksink `/healthz`, hooksink-admin `/admin/` | 200 |
| OpenShell gateway | Running |
| `mint.testbox.local` | not routed by the public proxy (by design; in-cluster only, as before) |
| `dojo.testbox.local` | 502 until Workflow Dojo is deployed |

## 7. Client steps (p15, rhlaptop, browsers) — for jtanner

Get and check the new CA (from a machine that can reach corsair):

```bash
scp testbox:workspace/github/jctanner.redhat/breadboard/backups/cc136-20261201/testbox-internal-ca.crt .
#  rhlaptop:  scp -J tailvm testbox:workspace/github/jctanner.redhat/breadboard/backups/cc136-20261201/testbox-internal-ca.crt .
openssl x509 -in testbox-internal-ca.crt -outform DER | sha256sum
#  must be 67fdedad74deb95169a86e4b2623108cc15a82130cf3aff331caa697c5f339b7
```

Name resolution (machines on the corsair LAN), one line in `/etc/hosts`:

```text
192.168.1.145 dashboard.testbox.local fullsend.testbox.local github.testbox.local gitlab.testbox.local jira.testbox.local markovd.testbox.local observatory.testbox.local mlflow.testbox.local orgpulse.testbox.local relay.testbox.local relay-api.testbox.local hooksink.testbox.local hooksink-admin.testbox.local
```

Use `/etc/hosts`, not unicast DNS: `.local` names go to mDNS first on Linux
(nss-mdns) and macOS, and only the hosts file reliably wins. Remove the old
`*.local` → corsair entries once nothing needs them.

Tailnet machines (verified by jtanner 2026-12-02): use corsair's tailnet
address instead; the host proxy answers there with the same certificates:

```text
100.127.174.106 dashboard.testbox.local fullsend.testbox.local github.testbox.local gitlab.testbox.local jira.testbox.local markovd.testbox.local mlflow.testbox.local observatory.testbox.local orgpulse.testbox.local relay.testbox.local relay-api.testbox.local hooksink.testbox.local hooksink-admin.testbox.local
```

Fallback for a machine that can reach corsair only through `tailvm`: no hosts entry needed; use a
SOCKS tunnel with remote DNS, so names resolve on corsair (its hosts file maps
them to 127.0.0.1, where the ingress listens):

```bash
ssh -J tailvm -N -D 1080 testbox
# browser: SOCKS5 proxy 127.0.0.1:1080 with "proxy DNS when using SOCKS v5"
# curl:    curl --cacert testbox-internal-ca.crt --socks5-hostname 127.0.0.1:1080 https://dashboard.testbox.local/
```

Trust the new CA:

```bash
# Fedora / RHEL (system, curl, Chrome on Fedora via p11-kit)
sudo cp testbox-internal-ca.crt /etc/pki/ca-trust/source/anchors/breadboard-testbox-ca.crt
sudo update-ca-trust
# macOS
sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain testbox-internal-ca.crt
# Firefox (own store): Settings → Privacy & Security → Certificates → View
#   Certificates → Authorities → Import → trust for websites
#   (or set security.enterprise_roots.enabled=true to use the system store)
```

Remove the **old corsair** root (CN "AI Pipeline Internal CA", SHA-256
`90:44:B2:66:95:98:01:FD:7C:E3:C0:78:91:D0:BB:D5:50:3B:0D:16:8F:D0:B2:79:97:41:02:4E:E2:30:92:7C`).
Other Breadboard hosts (e.g. w530) use the same CN, so match by fingerprint,
not name:

```bash
# Fedora: find the anchor file whose fingerprint matches, then remove it
for f in /etc/pki/ca-trust/source/anchors/*; do
  printf '%s ' "$f"; openssl x509 -in "$f" -noout -fingerprint -sha256 2>/dev/null || echo
done | grep -i '90:44:B2:66'
sudo rm <that file> && sudo update-ca-trust
# macOS: Keychain Access → System → "AI Pipeline Internal CA" → check SHA-256 → delete
# Firefox: Authorities → "AI Pipeline Internal CA" → View → check SHA-256 → Delete or Distrust
```

## 8. Open items

1. **Relay wiring — done 2026-12-02.** jtanner added the Vertex upstream
   `gcp-strat-creator-evals` (GCP project `central-sdlc-ai-eng`, region
   `global`). The agent created relay project `breadboard` (default upstream
   `gcp-strat-creator-evals`; the built-in `vertex-shim-local` stays on the
   mock `default` profile) and one client key per consumer, values never printed:
   - `gcp-credentials-relay`: exchange-only workload key, client
     `breadboard-cluster`, plus `credentials.json` (`external_account`, token
     URL `model-relay:8082`, audience names `breadboard`). Dashboard
     `PIPELINE_MODEL_RELAY_PROJECT` is now `breadboard` (manifest + live).
     Verified: token exchange, Vertex catalog, `rawPredict` on Haiku 4.5.
     Real dashboard job verified 2026-12-02: raw-prompt job
     `prompt-all-claude-sonnet-5-5-1202-161101-ffd10b` (Claude Code, Vertex
     mode, `claude-sonnet-5-5`) succeeded; relay telemetry shows its
     `breadboard-cluster` Vertex requests on `gcp-strat-creator-evals`, HTTP 200.
   - `fullsend-model-relay-key`: MaaS key, client `fullsend-agents`, issued by
     `deploy/fullsend/seed/seed-model-relay.py`'s project/key functions only
     (no repository was changed). Verified: Messages call on Sonnet 4.6.
   - `workflow-dojo-relay`: issued, then revoked when dojo was removed (item 2).
   The account's model list was the relay's built-in Vertex default
   (Opus 4.6, Sonnet 4.6, Haiku 4.5; never saved). The agent added
   `claude-opus-5-5` and `claude-sonnet-5-5` on jtanner's request; both
   answered through the `breadboard` project. `seed-model-relay.py`'s default
   `claude-opus-5-5` therefore works.
2. **Workflow Dojo — removed from Breadboard 2026-12-02** (jtanner: it is a
   standalone project now). Deleted its Deployment, Service, Secrets and PVC
   `workflow-dojo-state` (approved), revoked its relay key, and removed its
   manifest, scripts, Make targets, proxy route/certificate name, clone entry
   and docs. `dojo.local` stays in the CA's name constraints only because
   `check_ca_compatibility.py` requires an exact match with existing CAs.
   `checkouts/workflow-dojo` is left on disk (ignored).
3. **Credential secrets not created by the deploy** — jtanner:
   `gcp-credentials` (`deploy/scripts/11-create-gcp-credentials-secret.sh`
   from ADC; still used directly against Google by the Actions runner for
   repos on the Vertex route, the job template and the direct-token smoke),
   `fullsend-strategy-jira`. `gcp-credentials-google-adc` is an unmounted
   copy and can be skipped. `observatory-secrets` was recreated with manifest
   defaults; re-enter `OBSERVATORY_API_KEY` if it had a real value.
   **Observatory moved to Model Relay (2026-12-02, jtanner's request).** Relay
   project `observatory` (default upstream `gcp-strat-creator-evals`); key in
   Secret `observatory-relay` via new `deploy/scripts/observatory-relay-key.py`
   / `make host-observatory-relay-key`; the manifest sets
   `ANTHROPIC_BASE_URL` to the relay and drops the Google mount, the Vertex
   project and `GOOGLE_APPLICATION_CREDENTIALS`; chat model default now
   `claude-sonnet-5-5`. Chat first failed: the relay accepted only
   `anthropic-version: 2023-06-01`, and Observatory's SDK 2.16 sends
   `2026-10-21`. Fixed in `checkouts/model-relay` on local branch
   `fix/forward-client-anthropic-version` (7e977e4, 6add178, a31e438),
   fast-forward merged to model-relay `main` and pushed 2026-12-02: Messages clients' versions are forwarded as sent, and on Vertex
   upstreams also put in the body, mapping `2023-06-01` to
   `vertex-2023-10-16` (Vertex answers "Invalid API version" otherwise and
   rejects a body/header mismatch). Relay `/data` backed up before each of
   the three redeploys: `backups/cc136-20261202-relay-pre-version-fix/`.
   Verified live: Messages 2023-06-01 and 2026-10-21 (plain and streaming),
   Vertex interface (Opus 5.5), Observatory chat end to end.
4. **Fullsend runtime conformance — passed 2026-12-02.**
   `24-run-conformance-triage.sh` (dummy runtime, no model): run 1 on
   `fullsend-dev/triage-target` concluded success on `fullsend-agent-runner`;
   the triage label/comment was written by `fullsend-triage[bot]` with a mint
   token scoped to the repository; all 10 sandbox assertions in
   `behaviour-results.json` passed, including the forge binding that replaced
   the dropped sandbox patches. Evidence: `var/conformance/run-1`, log
   `logs/cc136-conformance-20261202.log`.
   **Model-backed run — passed 2026-12-02:** run 4 with `runtime: claude`,
   `FULLSEND_MODEL=gateway/claude-opus-5-5`, through relay project `breadboard`
   (Fullsend's inference gateway route, api-key auth). The agent really
   triaged: labels `documentation`, `triaged`, a substantive comment by
   `fullsend-triage[bot]`, cost $0.35. Evidence `var/conformance/run-4`.
   Afterwards `triage-target` went back to `runtime: dummy`; the repo secret
   `FULLSEND_INFERENCE_GATEWAY_API_KEY` and the `inference.gateway` block stay.
   `FULLSEND_MODEL` must stay unset for dummy runs: with a `gateway/` model the
   dummy runtime refuses to start (run 9 failed that way), and run 11 passed
   10/10 once it was deleted. To repeat the model run, set `runtime: claude`
   and the `FULLSEND_MODEL` variable again. `seed-model-relay.py`'s shim
   check rejects this repo falsely: its shim uses `secrets: inherit`, which
   does pass the key.
5. **Corsair recipe demo** (`var/demos/fullsend-claude-workflow`): files kept
   and now domain-aware, but its GitLab project/branch/CI variables, results
   repo, Jira fixtures and relay credential were wiped. It needs re-seeding
   before it can run. Its four `test_invalid_configuration_fails_before_writes`
   cases fail before and after this work (pre-existing).
6. `.markovd-cli-config.toml` token renewal for the new markovd.
7. Release pins not bumped (github-emulator → fullsend-ai namespace, model-relay
   2026.12.01); runtime old-URL references listed in §2.
8. Delete `backups/2026-12-01_231054/` (partial) and, once testbox.local is
   accepted, decide retention for `/data/backups/cc136-20261201/`.

## 9. All agentic traffic through Model Relay — phase 1 (2026-12-02)

jtanner: "i want all agentic traffic in breadboard to pass through model-relay".
Plan: phase 1 default paths, phase 2 Markov `agent_job` workflows and the
arch-context benchmark, phase 3 manual paths (migrate or delete, per
jtanner), phase 4 retire `gcp-credentials`.

Phase 1, done and verified on corsair:

- **Relay clients** — `deploy/scripts/relay-clients.py` (`seed`/`assign`/`status`,
  run by `deploy-all.sh` after the relay; `make host-relay-clients`,
  `host-relay-assign UPSTREAM=…`, `host-relay-status`) replaces
  `observatory-relay-key.py`. Projects `breadboard` and `observatory` are
  created with explicit routing and no upstream; keys/Secrets
  (`gcp-credentials-relay`, `fullsend-model-relay-key`, `observatory-relay`)
  are issued at once. Verified on throwaway projects: refused ("No upstream
  route") before assign, same key answers after assign; idempotent re-run.
  Relay already supported this (explicit routing keeps the key epoch).
- **OpenShell dashboard jobs** — relay env, relay credential + workload key
  copied into the sandbox (key path rewritten), policy drops Google egress
  and allows relay 8082; dashboard mounts `gcp-credentials-relay`. Three
  pre-existing breakages found under it: `googleapis-common-protos` missing
  (added), OpenShell 0.1.4 enum values for enforcement/access (fixed), and
  the 0.1.4 gateway refusing `driver_config` ("a gateway administrator must
  enable allow_driver_config") — **open, jtanner's decision** (security
  setting on the gateway Fullsend shares). No OpenShell job ran end to end.
- **Onboarding** — `fullsend github setup --inference-gateway-url
  https://relay-api.<domain> --inference-gateway-auth api-key`, then the relay
  key as `FULLSEND_INFERENCE_GATEWAY_API_KEY` (sealed, via API; `pynacl`
  added) and `FULLSEND_MODEL=gateway/claude-opus-5-5`; refuses to onboard
  without the relay. Two pre-existing breakages fixed: `/user` preflight
  (installation tokens get 403 on the updated emulator; now checks the repo)
  and `--skip-app-setup` (removed upstream in a502c0ae4). Verified:
  onboarded `fullsend-dev/relay-onboard-check`, merged PR #1, real triage run
  18 on Opus 5.5 through the relay ($0.62).
- **Actions runner** — no Vertex env, no `gcp-credentials` mount. Default
  dummy conformance still passes 10/10 (run 23).
- **OpenCode** — `scripts/lib/opencode_relay.sh` sets the
  `google-vertex-anthropic` provider `baseURL` to the relay; relay commit
  b0f0f68 (branch `fix/vertex-default-version-alias`, local) accepts
  `<model>@default`. Verified with a debug pod from the job spec (Sonnet 4.6
  answered via the relay). The OpenCode CLI wrapper's *skill* invocation
  still makes no main model call (only title-generation calls) — a separate,
  pre-existing harness issue, not routing. Its wrappers have no raw-prompt
  mode.
- Test fixtures added to the GitHub emulator: `fullsend-dev/relay-smoke-skills`
  (one `pong` skill) and `fullsend-dev/relay-onboard-check`.

Follow-ups the same day (jtanner: "Yes to all"):

- **Relay `@default` fix merged** to model-relay `main` (b0f0f68, pushed).
- **OpenShell jobs work end to end through the relay** (job
  `bb-os-b4f5d7cea4`, Claude Code answered on Sonnet 5.5). Needed:
  `allowDriverConfig: true` with resource admission kept on
  (`deploy/k8s/openshell-values.yaml`) and the five pipeline PVCs labelled
  attachable for workspace `breadboard` (`14-pipeline-storage.yaml`);
  SDK 0.1.4 `exec(name, ..., workspace=)`; policy `read_write` for the PVC
  mounts under the read-only `/app`; `allowed_ips` 10.43.0.0/16 because
  wildcard hosts resolve to public addresses only; and real binary paths in
  the network allowlist (Claude Code's native `claude.exe`, `/usr/local/bin/node`,
  `python3.13`).
- **OpenCode skill jobs work through the relay** (job
  `pong-all-claude-opus-5-5-1202-180428-06f5a2`). Cause: the CLI wrapper
  passed SKILL.md, front matter and all, as the message; `opencode run` read
  the leading `---` as an option and failed silently into a log nobody saw.
  Front matter is stripped, the message follows `--`, and real OpenCode
  errors are now shown.

Phase 2 (2026-12-02): the `agent_job` step type in
`var/markov-workflows/{rfe-to-strategy,rfe-pipeline-with-gates,batch-rfe-to-strategy,batch-rfe-pipeline}.yaml`
and `var/benchmarks/arch-context/arch-context-benchmark.yaml` now sets the
relay env (overriding `pipeline-secrets`' Google project) and mounts
`gcp-credentials-relay`; the ignored `.markovd-cli-config.toml` default secret
volume is `gcp-credentials-relay` too. Verified with markovd-cli: a throwaway
workflow carrying rfe-to-strategy's unchanged `agent_job` step type (uploaded
with `workflows create --file`, deleted afterwards) ran run
`markov-run-2bd1ea2d`; its pod mounted only the relay Secret and Claude Code
answered on Sonnet 5.5 through the relay. Pre-existing, unrelated:
`rfe-pipeline-with-gates.yaml` and `batch-rfe-pipeline.yaml` fail current
`markov validate` (they pass `epic_key`/`epic_title`/`epic_type`/`strat_key`
to `epic-breakdown`, which does not declare them) before and after this change.

Phase 3 (2026-12-02, jtanner approved the suggestions):

- **Deleted** (direct Vertex, superseded by dashboard jobs and conformance):
  smoke scripts 19/20/21, `deploy/k8s/25-fullsend-direct-token-smoke.yaml`,
  `deploy/fullsend/policies/github-emulator-readonly.yaml`,
  `scripts/run-openshell-vertex-claude.sh`, `deploy/claude-agent/`,
  `deploy/docs/CLAUDE-AGENTS-ON-K3S.md`, and the vagrant `claude.vertex`
  wrapper. Docs and the mint script comment updated;
  `fullsend-mint-dev-credentials` now has no consumer in this repository.
- **Job template** `30-pipeline-job-template.yaml` → relay env and
  `gcp-credentials-relay` at `/home/pipelineagent/.config/gcloud` (server
  dry-run accepted; it runs `bug-fetch`, no model call).
- **Host `main.py`** applies `PIPELINE_MODEL_RELAY_URL`/`_PROJECT` in the
  cluster and requires a relay route; `.env.template` now configures the
  relay Messages API (`ANTHROPIC_BASE_URL=https://relay-api.<domain>`, a relay
  key, `CLAUDE_CODE_USE_VERTEX=0`, `NODE_EXTRA_CA_CERTS`). **jtanner's own
  `.env` on corsair still has the Vertex settings and must be updated before
  host-side `python main.py` phases run again.**
- `06-create-secrets.sh` no longer copies the host's model settings into
  `pipeline-secrets`: cluster pods always use the relay's Vertex interface
  (`CLAUDE_CODE_USE_VERTEX=1`, project `breadboard`). Not re-run yet; the live
  Secret still holds the old Google project, which every consumer overrides.
- `tests/test_bb_cli.py` expected dropped patch 0016 (stale since the patch
  rebase); now checks 0022. Full suite: 281 passed, 6 skipped.
- **Open:** the GitLab CI demos (`fullsend-agent-led-poc`,
  `fullsend-entrypoint-poc`, `strat-pipeline-replication`) run a released
  Fullsend 0.43 harness that mounts a Google credential from CI variables;
  moving them needs per-demo harness/inference changes and a re-seed to
  verify. Observatory's host batch scripts (`extract-claims.py`,
  `verify-claims.py`, in the Observatory repo) also remain direct Vertex.

No settings file (2026-12-02, jtanner: "the point is to use the jira emulator
in the cluster, not real jira. all those local settings seem irrelevant when
the cluster services can be auto-integrated"):

- `src/cli/cluster_env.py`: host-side `main.py` configures itself from the
  cluster the kubeconfig selects — domain from the dashboard Deployment,
  relay Messages API `https://relay-api.<domain>` with the new
  `breadboard-host` key (Secret `breadboard-host-relay-key`, from
  `relay-clients.py`), Jira emulator `https://jira.<domain>` with the
  `pipeline-secrets` credentials, and the stack CA (`~/.cache/breadboard`).
  In pods it only applies `PIPELINE_MODEL_RELAY_*`. Verified on corsair: relay
  call, Jira `/myself` (admin) and Claude Code `-p` all worked; `main.py
  --help` runs with `.env` moved aside.
- `06-create-secrets.sh` reads no `.env`: Jira is the emulator with its
  built-in `admin`/default token, and the model settings are the relay route.
  Re-run on corsair: `pipeline-secrets` no longer holds the Google project;
  markovd secrets kept.
- Phase 4 done with it: removed `host-push-vertex-env`,
  `host-push-gcp-creds`, `vagrant-push-gcp-creds`,
  `11-create-gcp-credentials-secret.sh`, `deploy/docs/SETUP-GCP-CREDENTIALS.md`,
  `docs/vertex-claude-runtime.md` and `.env.template`; nothing creates
  `gcp-credentials` any more. CLAUDE.md, README.md, deploy/README.md and
  deploy/FILELIST.md updated. Older `deploy/docs/*` design docs still mention
  `gcp-credentials` (historical, flagged as possibly superseded in CLAUDE.md).
- jtanner's own `.env` on corsair is now unused; nothing reads it (the
  vendored doc skills load one only if present).

GitLab CI demos and Observatory (2026-12-02, jtanner: "fix the code in the
gitlab ci demos" and "fix observatory to have a way to obtain the inference
url"):

- **Demos, code only** (their GitLab/Jira data was wiped; none re-seeded or
  run): each now passes a relay key (relay project `breadboard`, a per-demo
  client, 90-day MaaS key) as masked CI variable `MODEL_RELAY_API_KEY`
  instead of a Google credential, and its model calls go to the relay's
  Messages API at `https://relay-api.<BREADBOARD_DOMAIN>`.
  - `fullsend-agent-led-poc`: new `ci/configure.py` rewrites the pinned
    strat-creator harness (Fullsend 0.43.0, which reads provider/profile
    files) to a relay provider/profile; new `provision.py` issues the key.
    8 tests pass; `fullsend agent list` resolves both agents on the rewritten
    harness with the released 0.43.0 binary.
  - `fullsend-entrypoint-poc`: new `strategy-ci/relay-harness.py` rewrites
    every harness in the pinned checkout (relay env, CA, policy host,
    `claude.exe` binary); `strategy-ci/publish.py` issues/keeps the key and
    deletes the retired Vertex variables. 6 tests pass. Open: whether the
    pinned Fullsend/OpenShell accept a harness with no providers.
  - `strat-pipeline-replication`: new `patches/0008-model-relay.py` (applied
    after 0007) switches the replica's CI to the relay;
    `bootstrap_credentials.py` issues the key, sets `MODEL_RELAY_URL`
    (in-cluster relay) and deletes the GCP variables. 18 tests pass.
  - `fullsend-claude-workflow/provision.py` now issues its key in `breadboard`
    (it used `vertex-shim-local`, which only reaches the simulator). Its 4
    pre-existing `test_invalid_configuration_fails_before_writes` failures
    are unchanged.
- **Observatory** (checkout branch `feat/claims-scripts-gateway`, 136edbf,
  not pushed): `extract-claims.py`/`verify-claims.py` use the Messages API at
  `ANTHROPIC_BASE_URL` (with `ANTHROPIC_API_KEY`) when set, else Vertex, which
  already honours `ANTHROPIC_VERTEX_BASE_URL`; verify-claims' Claude Code
  follows. Both answered via the relay; 393 Observatory tests pass.

Cleanups (2026-12-02, jtanner: "do #3 and #6"):

- Observatory `feat/claims-scripts-gateway` fast-forward merged to its `main`
  (136edbf, pushed); branch deleted locally and remotely.
- Deleted local branches `backup/main-pre-cc136-20261201` and
  `backup/main-pre-key-scrub-20261202` (never pushed), expired the reflog and
  pruned, so the scrubbed relay keys are gone from this clone. Deleted the
  partial `backups/2026-12-01_231054/` (5.7 GB).
- Removed `fullsend-mint-dev-credentials`: `18-deploy-fullsend-mint-dev.sh`
  no longer mints the per-role PATs or writes the Secret (no consumer;
  minting a PAT never created the bot users — the emulator 404s unknown
  logins); live Secret deleted. Conformance run 88 passed afterwards with the
  mint scoping the triage token as before.
- Release pins: `github-emulator:k3s` → `ghcr.io/fullsend-ai/github-emulator-k3s:2026.11.21`,
  `model-relay:latest` → `2026.12.01` (pins file and manifests). All other pins
  were already the newest release. Published-image deploys still lack today's
  work: no relay release has the anthropic-version/`@default` fixes and no
  Breadboard release has the relay routing.
- `deploy/fullsend/seed/seed-model-relay.py` (jtanner's untracked file, fixed
  in place, not committed): its shim check accepts `secrets: inherit`.
- Found: `24-run-conformance-triage.sh`'s profile precondition reported
  `fullsend-github-code` stale once a code-stage run had imported it, because
  upstream Fullsend now adds the configured GitHub server's endpoints to the
  installed profile (the binding that replaced the dropped sandbox patches).
  `25-reset-conformance.sh --yes` cleared it; the precondition itself still
  needs to allow that binding.
- Backup retention (jtanner): keep indefinitely —
  `/data/backups/cc136-20261201/` (cold copies, 9.9 GB),
  `backups/cc136-20261201/` and `backups/cc136-20261202-relay-pre-version-fix/`.

Review → fix bot names (2026-12-02, jtanner: "lets do it"):

- Problem: Fullsend starts a fix after "changes requested" only when the
  reviewer is `<org>-review[bot]`, `fullsend-ai-review[bot]` or
  `<FULLSEND_APP_SET>-review[bot]` (`reusable-dispatch.yml:686-694`), and
  treats a bot PR as fixable only from `app/<FULLSEND_APP_SET>-coder`
  (`check-fix-eligibility.sh:71`). The emulator's Apps are `fullsend-<role>`
  and the app set defaulted to `fullsend-ai`, so neither matched.
- Fix: app set `fullsend` for this stack — `emulator.APP_SET`, set as repo
  variable `FULLSEND_APP_SET` by `seed-triage-auto-code-off.py`, and passed
  by onboarding as `--app-set` (`FULLSEND_ONBOARD_APP_SET` in the dashboard
  manifest) — and the Code App slug `fullsend-code` → `fullsend-coder`
  (`18-deploy-fullsend-mint-dev.sh`). The mint maps roles to Apps by ID, so
  triage is untouched.
- Corsair: the emulator binds an App's bot by user ID and has no rename API,
  so the existing `fullsend-code[bot]` (user 4) was renamed to
  `fullsend-coder[bot]` in its SQLite DB after an online backup
  (`/data/github_emulator.db.pre-coder-rename-20261202.bak` in the emulator
  PVC); 18 re-run (slug), `FULLSEND_APP_SET=fullsend` on triage-target and
  relay-onboard-check, dashboard rebuilt. Verified: apps `fullsend-review` and
  `fullsend-coder` and their bots exist, `fullsend-code` is gone; conformance
  run 139 passed 10/10 with triage still `fullsend-triage[bot]`. Not yet
  exercised: an actual review → changes-requested → fix run.
- Mint: `demos` added to `FULLSEND_ALLOWED_ORGS` (24-fullsend-mint-dev.yaml;
  `mint-pool.py` keeps other entries), mint redeployed with
  `18-deploy-fullsend-mint-dev.sh`, live value
  `fullsend-dev,experiment,halfsend,demos`; dummy conformance run 142 passed
  10/10. The `demos` org did not exist in the emulator yet; dashboard
  onboarding of a `demos/<repo>` installs the Fullsend Apps on it.

Mint per-repo enrolment, as upstream (2026-12-02, jtanner picked option 1):

- Upstream Fullsend's mint authorizes only repositories enrolled in
  `PER_REPO_WIF_REPOS` (`*` = public mode); per-org `ALLOWED_ORGS` was removed
  (ADR 0044; `mintcore.AuthorizeToken`, ADR 0078), and `fullsend mint enroll
  <owner/repo>` updates the list without redeploying. The dev mint still
  admitted whole organisations via `FULLSEND_ALLOWED_ORGS`.
- Now: `deploy/fullsend-mint-dev/server.py` admits enrolled repositories only,
  read per request from ConfigMap `fullsend-mint-enrollment`
  (`per-repo-wif-repos`, mounted, optional) — kept out of the manifest so a
  redeploy never drops an enrolment; `FULLSEND_ALLOWED_ORGS` (incl. the
  `demos` entry added earlier today) is gone. `deploy/fullsend/seed/mint-enroll.py`
  (`enroll`/`unenroll`/`list`, refuses a bare org) is the operator's
  `mint enroll`; `18-deploy-fullsend-mint-dev.sh` enrols the conformance
  target; `make bt-seed` enrols the pool slots (`mint-pool.py slots`);
  dashboard onboarding enrols each onboarded repository (existing
  pipeline-dashboard ConfigMap RBAC). The Fullsend dashboard has a
  "Mint enrolment" view from the mint's `/v1/status`.
- Verified on corsair: unenrolling relay-onboard-check took effect in 75 s
  with no restart and its run was refused at authorization ("not enrolled");
  re-enrolled (49 s); conformance run 183 passed with the triage token minted
  `per-repo`; onboarding `fullsend-dev/relay-smoke-skills` enrolled it
  automatically (mint and Fullsend dashboard list it). That onboarding left
  scaffold PR #1 open on the test repo.
