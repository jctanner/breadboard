# CC-178 follow-on: Maintain Slack and OCC as Breadboard components

## Goal

Make the Slack emulator a standard standalone component and make OCC an
explicit profile maintained by Breadboard rather than an unrepeatable testbox
pilot. Preserve Model Relay as inference only. Do not add Envoy or disturb the
CC-172 checkout or current testbox workloads.

## Acceptance criteria

- [x] Slack uses its exact source pin plus versioned patches. Normal deploy and
      explicit host rebuild are wired without requiring OCC.
- [x] OCC builds, checks and installs through explicit host entry points.
      The controller, routing adapters and bridge are built as a versioned
      integration with immutable OCC image references.
- [x] Existing exact-agent chat and workspace routes can be inspected and
      repinned from the observed active revision without editing live IDs by
      hand. Pod source trust and TLS are never expanded by reconciliation.
- [ ] Pass install and end-to-end qualification on a clean K3s cluster,
      including provisioning the initial assistant and repeatable site overlays.
- [ ] Remove the procedure that requires a trust change and new runtime revision
      after replacing a chat proxy pod.

## Evidence and remaining work

The offline chart gate verifies the base profile and both bridge routes without
Gateway API or Envoy. The new image build imported the patched OCC controller,
the proxy, the workspace adapter and the Slack bridge using the local pinned
base. The read-only route command matched the live testbox assistant, its exact
chat Service, trusted proxy /32 and workspace volume. Neither release was
changed.

For the remaining trust work, qualify forwarding from a loopback transport
inside each governed gateway pod, while the private shim remains the TLS and
authorization boundary. The network policy and transport key must restrict
access to that forwarder. Never trust the whole pod network merely to survive
a proxy restart. Validate during proxy replacement as well as agent rollout.
Once the clean-cluster test passes, adopt testbox with reviewed site values and
an explicit Helm upgrade, not by copying runtime settings back into defaults.

The standard Slack release image was built from a clean pin plus patches and
imported. Its own isolated Chromium fixture passed channel/thread scrolling
and mobile navigation. The Slack manifest passed server-side dry run, the
combined site smoke verified both live UIs and workspace/QE reads, and the
live deployments kept their prior image references. Only the default
testbox K3s context was available for this pass.
