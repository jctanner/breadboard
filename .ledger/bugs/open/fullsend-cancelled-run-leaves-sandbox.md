# Bug: a cancelled Fullsend run leaves its OpenShell sandbox running

Found by CC-144 on corsair (testbox.local), 2026-12-02.

## Summary

Cancelling a Fullsend agent run in the GitHub emulator skips the job's
teardown, so the OpenShell sandbox it created keeps running. Nothing reclaims
it afterwards.

## Reproduction

1. `demos/envguard` PR #3: a review requested changes, so Fullsend started an
   automatic fix (Actions run 221, `pull_request_review`, 2026-12-02 23:29 UTC).
2. `POST /repos/demos/envguard/actions/runs/221/cancel` (HTTP 202); the run
   concluded `cancelled`.
3. Two hours later, Sandbox `ai-pipeline/default--fs-fix-79e14bf09510`
   (`agents.x-k8s.io`, created 23:31:06) and its pod were still `Running`.

## Expected

The sandbox is deleted when its job ends, however it ends (the emulator runs
`if: always()` / post steps on cancellation as GitHub does), or the gateway
expires sandboxes whose run is gone.

## Actual

The sandbox survived until CC-144 deleted it by hand
(`kubectl delete sandbox -n ai-pipeline default--fs-fix-79e14bf09510`).

## Impact

Leaked sandbox pods hold node resources and a run-scoped inference provider
(bounded at 24 h). Not yet known whether the gap is in the emulator's
cancellation handling (post steps not run) or in Fullsend's teardown.
