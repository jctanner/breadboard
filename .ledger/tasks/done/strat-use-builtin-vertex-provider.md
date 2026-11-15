# Task: Migrate strategy CI to Fullsend's built-in Vertex provider

## Transferred to Jira, October 30

Owner requested a Jira issue instead of a Breadboard ledger task. The active
work is now tracked in **[AISDLC-541](https://redhat.atlassian.net/browse/AISDLC-541)**,
Migrate strat-pipeline to Fullsend's built-in Vertex provider, assigned to
James Tanner, initially New. The issue contains the two real GitLab job links,
warning context and acceptance criteria for preserving authentication,
credential renewal, model/region and Workflow protections.

The local task is closed as transferred, not as implemented. Maintain scope,
ownership and progress in Jira. The original local record below is retained
for evidence and historical context. No provider/configuration fix or model
diagnostic was performed during issue creation.

## Original local task

## Goal

Remove the reserved provider-profile warning while preserving functional Vertex
inference and credential refresh with the existing Breadboard credentials.

## Context

Job 4017 logged at 2026-10-07T04:00:24Z:

> provider profile "fullsend-vertex-ai" will be rejected in a future release:
> the id is reserved for the copy built into fullsend. Your copy is still used
> for now. Remove it from openshell.profiles and declare the bare provider name
> "vertex-ai" instead

The strategy harness already declares `providers: [vertex-ai]` but also imports
`.fullsend/profiles/fullsend-vertex-ai.yaml` through `openshell.profiles`.
The custom profile defines Google OAuth refresh-token credentials and refresh
material. Fullsend's embedded profile supplies endpoints/binaries; its credential
setup may be provided elsewhere in the runtime. Equivalence has not yet been
verified. The pinned Fullsend bdedebeaf still accepts our custom copy.

## Approach

1. Read component instructions and compare custom profile with the built-in
   provider's complete credential/bootstrap/refresh path at the pinned revision.
2. Verify existing Breadboard Vertex credentials remain supported, including
   token renewal during long runs. Document any required version or setup change.
3. Remove the reserved profile import from all affected harnesses and fixtures;
   retain the bare `vertex-ai` provider. Remove the copied profile if unused.
4. Update tests/provenance, push component changes, update immutable caller pins,
   and publish future CI configuration without replaying processed issues.
5. Use a bounded diagnostic to verify inference, refresh behavior, warning
   absence, credential masking and cleanup. Record limits of the refresh proof.

## Acceptance criteria

- [ ] Built-in credential/bootstrap/refresh compatibility established with evidence.
- [ ] No reserved `fullsend-vertex-ai` profile import remains in affected callers.
- [ ] Vertex remains the provider; existing credentials and exact Opus 4.6 pin retained.
- [ ] Fullsend security hooks and workflow gates remain enabled.
- [ ] Required component tests and `git diff --check` pass.
- [ ] Source/pins published and diagnostic evidence recorded; warning absent.
- [ ] Plan and ledger updated with findings and remaining limitations.

## Files likely involved

- `checkouts.fullsend_prototype/jctanner.strat-creator/.fullsend/harness/*.yaml`
- `checkouts.fullsend_prototype/jctanner.strat-creator/.fullsend/profiles/fullsend-vertex-ai.yaml`
- Strat-creator entrypoint tests and CI provenance documentation
- `checkouts.fullsend_prototype/jctanner.fullsend/internal/cli/run.go`
- Fullsend embedded Vertex provider/profile and credential refresh implementation
- `var/demos/fullsend-entrypoint-poc/` caller pins and diagnostic fixtures

## Constraints

Preserve the user's overriding Vertex requirement and existing Breadboard
credential path. Do not switch provider, silently change models, expose secrets,
reset service data or replay processed RFEs. Coordinate deployment with active
CI runs. This task records future work; no migration or diagnostic is performed
when creating it.

## Status

Transferred to Jira AISDLC-541. Implementation remains open there.

## October 30 real GitLab recurrence

The same warnings also occur outside the older prototype: real scheduled
Workflow jobs 17597200434 and 17603819449, Fullsend 0.47.1, upstream
strat-creator main 987a2005, report both reserved vertex-ai provider and
fullsend-vertex-ai profile definitions. Both jobs succeeded as no-work skips;
the warning is nonfatal on that version. Future migration must assess the
current real GitLab service-account path as well as the historical Breadboard
refresh-token profile. This observation does not establish built-in inference
or refresh compatibility and authorizes no paid diagnostic by itself.

Logs/native receipts: var/run-data/20261030-strat-post-cutover-monitoring/.
[Monitoring record](../done/strat-post-cutover-monitoring-20261030.md).
