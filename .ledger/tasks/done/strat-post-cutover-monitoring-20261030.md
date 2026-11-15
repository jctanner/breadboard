# First two scheduled runs after permanent Workflow cutover

## Observed result

GET-only inspection on October 30 confirms two pipelines since permanent
cutover. Both are successful, with passing input checks, Python tests,
Workflow jobs and downstream dashboard builds. Schedule 4222905 still has
STRAT_EXECUTOR=fullsend; next occurrence is noon New York / 16:00 UTC.

| New York slot | Pipeline | Workflow job | Workflow duration | Dashboard pipeline |
| --- | --- | --- | --- | --- |
| Midnight October 30 | 3007006297 | 17597200434 | 8m07s | 3007032784, success |
| 6 AM October 30 | 3007972625 | 17603819449 | 7m45s | 3008008012, success |

Actual Workflow starts were 00:07:45 and 06:06:24 New York. Each completed
normally before the next scheduled slot.

## These were successful no-work runs

Both logs say discovery excluded 981 already-processed RFEs and found one
remaining candidate, RHAIRFE-1535. Preparation skipped it because its linked
RHAISTRAT-2405 already has rubric-pass. Run receipts contain no acquired keys
and no resume assignments. Fullsend explicitly reports Run skipped by
pre-script; the agent runtime never started. Source configuration still names
Opus 4.6/high, but that is configuration, not evidence of an inference call.
Agent-result/metrics receipts are absent as expected for this pre-script skip.
Workflow and release-lock exits are both zero; no locks were acquired.

Live Jira readback confirms the clone link and existing rubric-pass label.
The data repository remains at b78befbc4f366fb30ace9bd46ae5c00075ed3651,
unchanged from the previous completed processing batch. No replacement reports
or strategies were published. Both downstream dashboard rebuilds passed.

The elapsed minutes cover setup/bootstrap/discovery before the skip; they are
not inference time. These runs qualify idle/gated scheduling and idempotent
skipping, rather than adding two more nonempty processing batches. No measured
model-cost receipt exists; no inference agent was launched.

## Nonfatal compatibility warning

Both logs on Fullsend 0.47.1 warn about URL-resolved copies using reserved
vertex-ai provider and fullsend-vertex-ai profile names. Current jobs accept
the copies, while a future release is expected to reject them. This is already
tracked in [AISDLC-541](https://redhat.atlassian.net/browse/AISDLC-541),
created at the owner's request after this monitoring review. The earlier
[local record](strat-use-builtin-vertex-provider.md) is retired as transferred.
No provider/configuration migration was attempted during observation.

## Evidence

`var/run-data/20261030-strat-post-cutover-monitoring/`: **50 files plus
manifest**, hashes verified and configured credential scan zero. Contains
pipeline/job/bridge/status and filtered control receipts, both native ZIPs and
their member indexes, all available CI/dashboard logs and native source/run/
exit receipts, live Jira snapshots and data-repository confirmation.
`verification.json` records the no-work checks and capture limits.

No model run, retry, cancellation, schedule change, Jira mutation or source
change was performed. This is read-only monitoring of already completed jobs.

Ledger-scoped git diff --check passes. The whole-repository check also ran and
reported whitespace in unrelated Fullsend patch files under deploy/fullsend/;
those files were not modified as part of this monitoring task.
