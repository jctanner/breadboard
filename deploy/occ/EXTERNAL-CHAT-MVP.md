# Breadboard external chat MVP

This is a local Breadboard patch against `upstream-revision`, not a forked
upstream deployment or an upstream-supported driver mode. It is off by default.

## Scope

One embedded OpenClaw main agent, one pinned revision, one non-streaming chat
route. OCC retains authentication, Agent authorization, auditing, and revision
selection. The bridge never holds a gateway credential. The private proxy
replaces identity headers after verifying a separate OCC-to-proxy key. It
derives the revision-specific backend Service from the exact pinned IDs and
admits only the chat POST. It does not route browser, file, tool, admin, or
native Slack traffic. No Gateway API or Envoy resources are required.

## Local qualification

1. Use `prepare-external-chat.sh PINNED_CHECKOUT NEW_BUILD_DIR` to materialize
   a fresh patched tree. Build the regular controller from the pinned
   checkout first. Copy only the patched
   `apps/controller/src/drivers/compute/kubernetes/index.ts` into a small
   image build context and build using `Dockerfile.external-chat-controller`
   with `OCC_CONTROLLER_BASE` set to the verified pinned controller image.
   The patch does not change HTTP route schemas.
2. Render the patched chart with `gatewayRouting.enabled=false`,
   `breadboardExternalChat.origin=https://occ-chat-proxy.openclaw-system.svc.cluster.local:8443`
   `breadboardExternalChat.secretName=occ-chat-client`, and the exact
   `breadboardExternalChat.namespaceId` and `breadboardExternalChat.agentId`.
   It must render
   no Gateway, HTTPRoute, EnvoyProxy, or SecurityPolicy.
3. Run `test-external-chat.mjs` in the patched controller image working
   directory, using its normal Node entrypoint. It exercises the real driver
   resolver and intercepts resource writes for one revision.
4. Run `go test ./...` from `src/occ-chat-proxy` and build its Containerfile.
   The tests use a simulated revision backend, not an OCC live workload.

## Live canary checklist

Do not overlay this manifest on the existing deployment as-is. For a live
test, identify an approved controller rollout and an exact fresh agent
revision. Generate an internal TLS certificate for the Service hostname
and a separate 32-byte random key encoded as lowercase hex. The server
Secret `occ-chat-server` contains `tls.crt`, `tls.key`, and `key`.
The chart mounts only `ca.crt` and the matching `key` from its separate
`occ-chat-client` Secret. Do not embed either key in manifests.

Render `external-chat-proxy.yaml` with the pinned proxy image digest,
OCC IDs and actual tenant namespace. Create ConfigMap
`occ-chat-proxy-revision` with `revision=blocked` before starting the proxy.
After OCC admits the canary revision, replace `blocked` in both the
NetworkPolicy selectors and ConfigMap. The proxy reads the projected pin
without restarting, so its source IP does not change during activation.
Trust the proxy's **observed source
IP /32** in OCC's Installation `gatewayTrustedProxyCidrs` for the canary.
The exact-peer NetworkPolicies are also required. Inspect any existing
additive gateway policies, including the original direct bridge policy,
when qualifying the negative access checks. The proxy is single replica.
If its source address changes or the agent activates a different revision,
chat fails closed until that new combination is reviewed and configured.
Do not widen the CIDR or fall back to the stable agent Service.

Roll the patched OCC API and worker with schema hooks disabled only for
the unchanged source revision and database schema. Reconcile a new
revision with the updated trust setting. Confirm that only the managed
revision Service is created and that it selects the intended ready pod.
Bind the bridge's OCC service key to exact-Agent `operate` and switch its
chat mode to `occ` only after the direct OCC chat smoke test passes.

Verify wrong key, wrong Agent, stale revision, an unauthorized pod, and a
spoofed identity before the positive browser mention. Check the logged
OCC chat authorization and completion, Model Relay usage, and exactly one
threaded reply after redelivery. Turn off the bridge transport before
rolling back the controller. Retire the canary revision before disabling
the transport so its revision Service is cleaned up.

## Testbox live result

Helm release `oce` revision 4 is using the patched controller. The proxy
at `10.42.0.224/32` is scoped to `cc178-slack-haiku-canary` and
`rev_8833f89d-650e-4da3-a941-021199b1899f`. The bridge reaches
`https://occ.testbox.local/agents/agt_ff0b008d-c704-4b55-a988-d2a2c9db2b1a/chat`
through Breadboard's existing ingress-proxy ClusterIP, with the key from
`ai-pipeline/occ-slack-canary-key`. Do not reapply the old direct-mode
bridge manifest on top of this configuration. The original Relay Pilot
is still Ready at revision `rev_e92d9dac-5f43-4121-87fa-e54bfbf085d5`.

Playwright mention in `#relay-pilot` at thread `1796689454.710916`
returned one threaded bot reply at `1796689457.681922` with nonce
`CC178_SLACK_59a77a7d4106`. OCC recorded admitted and completed events.
Model Relay logged successful Haiku 5.5 inference. Anonymous OCC chat
received 401 and the canary key could not access the original agent (404).
No Gateway API CRDs were installed. Redelivery deduplication was tested
with the SDK fixture, not by forcing a fresh redelivery on the live emulator.
