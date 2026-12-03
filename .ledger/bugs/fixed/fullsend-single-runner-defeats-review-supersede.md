# Bug: one agent runner defeats Fullsend's review supersede, so reviews (and fixes) run twice

Found by CC-144 on corsair (testbox.local), 2026-12-02, `demos/envguard` PR #3.

## Summary

The code agent opens its PR and then labels it `ready-for-review` four seconds
later. Fullsend routes both events to Review and relies on the Review job's
`concurrency` group (`fullsend-review-<repo>-<PR>`, `cancel-in-progress: true`)
to let the second supersede the first. The GitHub emulator implements that
(`workflow_scheduler.py`, `_supersede_for_concurrency`, applied when a job is
promoted). But Breadboard has a single agent runner (`fullsend-agent-runner`,
`replicas: 1`), and the second run's Route job cannot run until the first
review frees the runner. By then nothing is in flight to cancel, so a second
full review runs on the same diff.

## Evidence (Actions runs on demos/envguard)

| Run | Event | Route started | Stage | Window |
| --- | --- | --- | --- | --- |
| 203 | pull_request (opened) | 22:56:04 | Review | 22:56–23:04 |
| 204 | pull_request (labeled ready-for-review) | 23:04:18 | Review | 23:04–23:12 |
| 208 | pull_request_review (from 203's review) | 23:12:41 | Fix | 23:12–23:16 |
| 213 | pull_request_review (from 204's review) | 23:16:42 | Fix | 23:16–23:19 |

Both reviews requested changes, so two automatic fixes ran as well. The fix
for the first review waited about 8 minutes for the runner.

## Expected

As on GitHub with spare runner capacity: run 204's Route runs within seconds,
its Review is promoted and cancels run 203's in-flight review, and one review
(and one fix) completes.

## Options

- Run two or more agent runners (`deploy/k8s/23-github-actions-runner.yaml`;
  each replica needs a distinct runner name), so Route jobs never queue behind
  agent jobs.
- Upstream (problem-only issue, if wanted): the opened-then-labelled double
  trigger is harmless only when runner capacity is spare.

## Fix (CC-136, 2026-12-02)

The agent runner is now a StatefulSet with two replicas
(`deploy/k8s/23-github-actions-runner.yaml`). A StatefulSet so each runner
keeps a stable name: the emulator registers runners by name and the runner
never deregisters, so per-pod names would leave a stale offline runner on
every restart. Pod 0 registers as `fullsend-agent-runner` (re-using runner
#1), pod 1 as `fullsend-agent-runner-1` (#4).

Follow-on changes: the deploy scripts restart and wait on the StatefulSet;
`24-run-conformance-triage.sh` accepts `fullsend-agent-runner` or
`fullsend-agent-runner-N`; `25-reset-conformance.sh` clears the per-pod
profile hash cache on every runner pod (an exec on the workload reaches only
one); `scripts/bb` and the OpenShell tutorial exec into
`statefulset/github-actions-runner`. Onboarding finds its pod by label and
the egress policy selects by label, so neither changed; egress from the new
pod is blocked as before.

Capacity: corsair has 16 cores and 62 GiB, with about 5% CPU and 11% memory
in use; an extra runner and its sandbox add roughly 1-2 GiB at peak.

Verified: conformance run 224 passed, with Route and Triage on
`fullsend-agent-runner` and Harness dispatch on `fullsend-agent-runner-1`
at the same time.

Still to verify before closing: a code-agent PR (opened, then labelled
`ready-for-review`) should show the first review cancelled and one review
and one fix completed. Also check that cancelling a review mid-run tears
down its OpenShell sandbox.

## Status (2026-12-02)

Fixed on corsair by c73530310 (two agent runners, `github-actions-runner-0`
and `-1`, registered as `fullsend-agent-runner` and `fullsend-agent-runner-1`;
the egress policy selects both). Not yet observed end to end: the CC-144 final
take should show run 204's review superseding run 203's. Move to `fixed/` once
it does.

## Verified fixed (2026-12-03)

CC-144 final take, `demos/envguard` PR #3: review run 238 (`opened`) was
cancelled 3 s after starting when run 239 (`labeled ready-for-review`) routed
to Review on the second runner; one review completed, then one fix per review
round. No runner wait.
