# Plan: narrated demo — Breadboard as a local dev stack for Fullsend (CC-144)

Status: **closed**, 2026-12-03 (planned 2026-12-02), on corsair (`testbox.local`).
The finished takes are in `~/.cache/fullsend-demo-video/` and are not committed.
Nothing has been seeded, installed or recorded yet.

## Brief (agreed with jtanner, 2026-12-02)

- **Audience:** the Fullsend maintainers. Highly technical. Not a sales pitch:
  a demonstration of Breadboard as a comprehensive dev stack for Fullsend.
- **Takeaway:** Breadboard does it all, locally.
- **Length:** about 10 minutes. Log tailing and agent waits fast-forwarded at
  15× or more, with the real elapsed time shown on screen.
- **Story:** architecture → dashboard and services → a new `demos` org in the
  GitHub emulator → one **repo** onboarded (Fullsend onboards repos, not orgs)
  → triage → code → review → fix.
- **Themes to land:** it all runs on K3s; Model Relay handles every inference
  call, so no workload ever holds the real Google credential.
- **Narration:** Kokoro, offline. The script is drafted before recording;
  line timings are fitted after the video is cut.
- **Production:** 1080p throughout. Recorded as **clips per chapter**, spliced;
  problems found along the way are expected and get fixed between clips.

## Prerequisites

| Item | Owner | State |
| --- | --- | --- |
| `/system-status` lists Model Relay and the OpenShell gateway | CC-136 | Done, 36e67bf49; verified live (both Available) |
| Fullsend dashboard discovers repos instead of `GITHUB_REPOS` | CC-136 | Done, 561a21a3c (local); verified: lists `triage-target` and `relay-onboard-check` |
| Review → fix bot names (`FULLSEND_APP_SET=fullsend`, Code App `fullsend-coder`) | CC-136 | Done, 7cc24cd34 (local); PR #3 on `relay-onboard-check` now shows `fullsend-coder[bot]`. **A changes-requested → fix cycle hasn't run yet**; it gets confirmed in the rehearsal |
| Mint authorizes per repository, as upstream (PER_REPO_WIF_REPOS, ADRs 0044/0078) | CC-136/CC-139 | Done, 0d9e1c3ed (supersedes 4fba63c89's org allow-list). Dashboard onboarding enrols the repo; it takes effect in about a minute (49–75 s), visible in the Fullsend dashboard's "Mint enrolment" view and the Mint's `/v1/status`. Audit lines now say `"mode": "per-repo"`. Conformance run 183 passed |
| Demo repo is **public** | CC-144 | The Fullsend dashboard reads the emulator with a placeholder token and only sees public repos |
| After a code-stage run, conformance may report `fullsend-github-code` as stale | — | Not ours to fix; `25-reset-conformance.sh --yes` clears it. Leave `triage-target` alone |

## Outline (about 10:00 on screen, about 40 min real time)

| # | Chapter | Screen | Real time | On screen |
| --- | --- | --- | --- | --- |
| 0 | Cold open | 0:15 | — | Title card and the scenario |
| 1 | Architecture and K3s | 1:15 | — | `kubectl get nodes` and pods in `ai-pipeline` and `openshell-system`; three diagrams labelled as illustrations: the K3s topology (ingress-proxy with cert-manager TLS from the name-constrained CA; drawn from the live stack), the "at a glance" diagram from `docs/fullsend-integration.md`, and the credential boundary (drawn from the live stack) |
| 2 | Tour | 1:15 | — | `/system-status` (every row a live in-cluster check); the ticket browser; the GitHub emulator (`fullsend-ai/fullsend` and `agents`, the role Apps); `fullsend.testbox.local/#actions` and Running agents; the relay console |
| 3 | From nothing to an onboarded repo | 1:45 | about 3 min | Filmed in the GitHub emulator UI: Admin → create org `demos`; `/new` → `demos/envguard`, public, with a README; terminal card: `git push` of the prepared project. Then dashboard onboarding: it enrols the repo with the Mint (shown in the Fullsend dashboard's Mint enrolment view) and opens the onboarding PR (shim workflow and `.fullsend/`), which is merged. The roughly one-minute enrolment refresh is cut |
| 4 | Triage | 1:00 | about 3 min, 15× | Issue filed → `#actions`: the run, Route picks Triage, the job lands on `fullsend-agent-runner` → Mint exchange (role- and repo-scoped token) → Running agents shows the sandbox → triage comment and `ready-to-code` |
| 5 | Code | 1:00 | about 3 min, 15× | The write-capable `fullsend-github-code` profile, used only by code and fix; branch and PR from `fullsend-coder[bot]`; the diff |
| 6 | Review | 1:00 | about 8 min, 30× | Risk assessment and review; slow down on the review text |
| 7 | Fix | 1:00 | about 5 min + re-review, 15–30× | Whichever production path occurs: review requests changes and fix starts automatically, or a maintainer comments `/fs-fix <instruction>`. A fix commit, then the re-review |
| 8 | Model Relay, the credential boundary | 1:30 | — | **How one call is relayed** (sequence diagram `recording/relay-sequence.mmd`, labelled as an illustration): Messages request with a relay key → project, model grant, upstream account → rewritten for Vertex → relay key dropped, Google access token from the stored service account attached → streamed back, usage recorded. Pipeline jobs in Vertex mode: workload key exchanged at the relay for a token only the relay accepts. Then secret names; the shape of `gcp-credentials-relay` (an `external_account` credential pointing at the relay; no values); the repo's only secret is a relay key; the console's upstream account and per-project keys; this run's calls by role and cost |
| 9 | Recap | 0:15 | — | Slide |

## Production

- **Capture:** headless Playwright Chromium on corsair; never a desktop.
  Viewport 1280×720 CSS px at `deviceScaleFactor: 1.5` (1920×1080 pixels),
  CDP screencast `maxWidth: 1920`, JPEG quality about 90. Overlays (caption,
  terminal card, fast-forward badge) adapted from
  `var/demos/initiatives/recording/record.mjs`, driving corsair locally
  instead of over SSH.
- **Encode:** 1080p30, libx264 `-crf 18 -preset slow` (needs RPM Fusion
  `ffmpeg` in place of `ffmpeg-free`).
- **Clips:** one per chapter, starting from a known state. Setup chapters
  (0–2, 8, 9) need no model calls and can be approved first. Agent stages
  follow one repo, one issue and one PR. After a fix, only the failed stage is
  rerun. A splice list (clip, run, stack commit) is kept, and the cut never
  claims one continuous run where it wasn't one.
- **Rehearsal:** one per agent stage before the takes. Fix has never run on
  corsair.
- **Terminal shots:** real `kubectl` output in the terminal card, checked for
  token values before use (proposed; see open questions).
- **Narration:** Kokoro `bm_lewis` at 1.05, one WAV per line, about 2.3 words
  per second of scene; −16 LUFS.
- **Cost estimate:** $20–35 through the relay (relay project `demos`), allowing for stage retakes.
  Triage measured $0.62 (run 18).

## Breakpoints (stop for jtanner)

1. Outline and script draft accepted (this file).
2. Prep OK: create `demos` org and repo; install RPM Fusion ffmpeg and Kokoro;
   relay budget.
3. Setup clips (chapters 0–2) reviewed.
4. Each agent-stage rehearsal: results and any defects.
5. Review cut, then narration timing.

## Decisions (jtanner, 2026-12-02)

1. Repo: `demos/envguard` (public), a Python CLI that checks a `.env` file
   against a schema; bug: a quoted value containing `#` is cut off as a
   comment.
2. Mint exchange: terminal shots (no UI exists). The sandbox is also shown in
   the Fullsend dashboard's Running agents tab, and the "Mint agent token"
   step in the job log. The Mint's audit lines include a `token_prefix`
   field, which is redacted in every terminal shot.
3. A separate Model Relay project for the demo.
4. The plan file stays uncommitted for now.

5. The `demos` org and the `envguard` repo are created **on camera**, through
   the GitHub emulator UI (Admin → Organizations; `/new` with an owner
   dropdown). The code arrives with a real `git push`. CC-136 only adds
   `demos` to the Mint's allowed orgs and doesn't create the org.
6. Model Relay spend caps go on jtanner's relay backlog; this demo tracks
   spend per stage against a budget.

## Prep findings (2026-12-02)

- **The Mint refuses `demos` today.** `FULLSEND_ALLOWED_ORGS` in
  `deploy/k8s/24-fullsend-mint-dev.yaml` is `fullsend-dev,experiment,halfsend`;
  onboarding installs the Apps in a new org but can't edit this list. `demos`
  must be added and the Mint redeployed.
- **Model Relay has no spend caps**, only usage telemetry. Spend is tracked per
  stage against a budget instead.
- **Onboarding uses one relay key** (`fullsend-model-relay-key`, project
  `breadboard`). For a `demos` project, the repo's
  `FULLSEND_INFERENCE_GATEWAY_API_KEY` is replaced after onboarding, off camera.
- **RPM Fusion isn't enabled** on corsair. 126 GB is free under `/home`.

## Narration draft v0

Word budgets are about 2.3 words per second. `[N]` marks numbers to fill in
from the actual run. Captions say *what*; the narration says *why*.

**0 · Cold open (0:20, about 45 words)**
> This is Fullsend, running end to end on one machine. One issue goes through
> every agent role (triage, code, review and fix) against a GitHub that lives
> in the same cluster, with no github dot com, and no cloud credential in any
> agent, runner or job.

**1 · Architecture and K3s (1:15, about 170 words)**
> Everything here is one K3s node. Every test-box dot local name ends at a
> single ingress proxy, whose certificates cert-manager issues from an
> internal certificate authority that can only sign names inside that domain.
> The GitHub emulator implements the REST and GraphQL APIs, Git over HTTP,
> GitHub Apps and Actions, so Fullsend's own workflows run as they would on
> GitHub, with a small local patch set for the emulator's gaps. Events start Actions runs
> on in-cluster runners. To act, an agent first exchanges the job's OIDC
> assertion with Fullsend Mint for a short-lived installation token, scoped to
> one role and one repository. The agent itself runs inside an OpenShell
> sandbox, whose filesystem and network policy come from the role's provider
> profiles: triage can only read GitHub; only code and fix get the profile
> that can write. Model calls leave the sandbox for exactly one place, Model
> Relay, which we'll come back to.

**2 · Tour (1:30, about 200 words)**
> The Breadboard dashboard's status page checks each built-in service live,
> by its in-cluster address: the Jira, GitHub and GitLab emulators, Markov,
> Observatory, MLflow, Fullsend Mint, Model Relay and the OpenShell gateway.
> The ticket browser reads issues and pull requests across all three
> emulators. In the GitHub emulator, fullsend-ai slash fullsend holds
> Fullsend's dispatch chain, mirrored from an upstream commit, so the
> reusable workflows repositories call are the ones under test. Each Fullsend role is a real GitHub App
> here, with its own bot identity. The Fullsend dashboard is a read-only view
> of what that machinery is doing: Actions runs and their jobs, and the agent
> pods currently running. It discovers repositories by itself, so anything we
> onboard shows up without configuration. And the Model Relay console is where
> every inference call is metered.

**3 · From nothing to an onboarded repo (1:45, about 240 words)**
> We start from nothing. In the emulator's admin pages we create an
> organisation called demos, then a public repository in it, envguard: a
> small command-line tool that checks dot-env files against a schema. The
> code arrives the ordinary way, with git push over HTTPS to the emulator.
> Onboarding is per repository. The dashboard runs Fullsend's own setup
> command against the emulator. On real GitHub, an administrator installs the
> role Apps on the organisation once; here the emulator does that step.
> Onboarding also enrols this one repository with the Mint. As upstream,
> belonging to an organisation earns nothing; each repository is enrolled
> on its own. Then it opens a pull request that adds the per-repo shim
> workflow and the dot-fullsend configuration, pointed at the relay as its
> inference gateway. Once it's merged, the repo is live.

**4 · Triage (1:00 screen, about 140 words; longer while fast-forwarded)**
> A user reports that a quoted value containing a hash sign gets truncated.
> The issue event starts a single shim run. Every role is a job in it; Route
> decides which one applies, and the rest skip. The triage job lands on the
> in-cluster runner and exchanges its OIDC token with the Mint. The Mint
> checks that the repository is enrolled and that the request comes from
> Fullsend's own workflow, then issues a one-hour token for the triage role
> and this repository only. The agent then starts in a sandbox. [N] minutes later,
> shown here at fifteen times speed, the triage bot labels the issue and
> explains the cause: the parser treats any hash as the start of a comment,
> even inside quotes.

**4b · Inside one agent job (about 0:45 at 1×, inside chapter 4; filmed in the final take)**
> *(Diagram `recording/runner-openshell.mmd`)* Here's what the runner does
> with a job. The agent runner is an ordinary self-hosted Actions runner in
> the cluster, and its own network stops at the cluster's edge. It trades the
> job's O I D C token at the mint for the role's token, then asks the OpenShell
> gateway for a sandbox. The gateway creates a Kubernetes Sandbox object, and
> the agent-sandbox controller turns it into a pod.
> *(Job log, real lines)* The job log shows the same steps: providers for this
> role only, a run-scoped inference provider that holds the relay key and
> expires within a day, then the sandbox created, bootstrapped, scanned, and
> checked for GitHub access.
> *(Live sandbox card, during the fast-forward)* Inside that pod, the agent's
> container has no network of its own. Every connection goes through the
> OpenShell supervisor, which allows only what the role's profiles name.

Facts behind it (verified 2026-12-02): runner egress policy
`fullsend-runner-egress` (pod and service CIDRs only); `openshell-values.yaml`
`sandboxNamespace: ai-pipeline`; Sandbox `agents.x-k8s.io/v1beta1` with
containers `openshell-sandbox-bootstrap`, `workspace-init`, `agent`;
`openshell-sandbox-workloads` denies all workload egress (ingress from the
supervisor on 5500 only); triage job 594 log lines 117–163.

**5 · Code (1:00, about 140 words)**
> The ready-to-code label routes the next run to the code role. This is the
> first stage that can write, and only because its profile allows it: the code
> agent's token can push a branch and open a pull request in this one
> repository, and nothing else. The coder bot's pull request changes [N] files
> and adds a test for the quoted-hash case.

**6 · Review (1:00, about 140 words)**
> Opening the pull request triggers review. The review agent has its own App
> and identity, separate from the author's, so no agent approves its own
> work. It posts a risk assessment first, then the review. [Narrate the
> review's actual finding.]

**7 · Fix (1:00, about 140 words)**
> *(Automatic path)* The review requested changes on a bot-authored pull
> request, so Fullsend routes straight to the fix role, without a human. Fix
> runs are counted and capped, so a disagreement between review and fix
> can't loop forever.
> *(Maintainer path)* A maintainer asks for one more case with slash F S fix,
> and the instruction becomes the fix agent's task.
> The fix agent pushes a commit to the same branch, and review runs again:
> [approved / outcome].

**8 · Model Relay, the credential boundary (1:30, about 210 words)**
> *(Sequence diagram)* Here's what happens to each model call. The agent
> speaks the ordinary Anthropic Messages API to the relay, with a relay key.
> The relay maps that key to its project, checks that the model is granted,
> and picks the project's upstream account. It rewrites the request for
> Vertex, drops the relay key, and attaches a Google access token that it
> mints from the stored service account and refreshes as needed. The reply
> streams straight back, and the relay records its usage. Pipeline jobs that
> speak Vertex themselves get the same treatment: they trade a workload key
> with the relay for a short-lived token that only the relay accepts.
> Apart from the relay itself, nothing in this cluster holds a Google credential. The secret the
> pipeline jobs mount looks like Google application default credentials,
> but its token URL is the relay and its audience is a relay project; it is
> worthless anywhere else. This repository's only secret is a relay key. The
> real service-account key was pasted once into the relay console and lives
> only on the relay's own volume. Each consumer gets its own revocable key per
> project, and the upstream account behind a project can be swapped without
> touching any of them. Every call this run made is here, by role: [N]
> requests, [N] dollars.

**9 · Recap (0:15, about 35 words)**
> One K3s cluster: emulated GitHub, Jira and GitLab, real Fullsend workflows,
> scoped tokens, sandboxed agents, and one metered gateway for inference.
> Breadboard does it all, locally.
