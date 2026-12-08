# ADR-0015: Maintain OCC as an explicit Breadboard profile

## Status

Accepted. Initial entry points are implemented. Clean-cluster acceptance and
proxy-replacement recovery are tracked in
[CC-178](../tasks/current/cc178-permanent-occ-slack.md).

## Context

The testbox pilot proved OCC-governed Slack chat, Model Relay inference,
persistent memory, and console workspace editing. The pinned upstream driver
has no supported private workspace transport on Kubernetes with Gateway API
disabled. Testbox consequently carries local controller patches, exact-agent
routing services, and a bridge. Some pilots used direct configuration edits
and pod source IPs that a fresh deployment cannot reconstruct.

## Decision

Slack runs as a normal, standalone Breadboard service. OCC, PostgreSQL,
embedded agents and their private transport are an explicit supported
profile. Breadboard owns three source patches and the adapters, linked
to one exact upstream OCC source pin. Pin changes must pass the offline
chart and resolver gates and the clean-cluster workflow before adoption.
Infrastructure, channel credentials, Model Relay keys and workspace
credentials remain separate.

## Consequences

The standard stack does not need Envoy or Gateway API, and it can run without
OCC. Breadboard is responsible for our private transport and for qualifying
every pin bump. Existing exact routes can be repinned from OCC's selected
revision, but a replaced proxy pod still needs a new trusted /32 and runtime
revision.

The next transport design should avoid trusting the caller's pod IP at
OpenClaw. A candidate is an authenticated narrow forwarder that shares the
gateway pod network namespace and calls OpenClaw over loopback. Keep the
forwarder endpoint off LAN ingress, bind it to the governed revision, and
qualify negative access before using it on testbox. Do not treat this proposed
shape as a deployed capability. An upstream supported private transport hook
would let Breadboard retire the controller patch layer.
