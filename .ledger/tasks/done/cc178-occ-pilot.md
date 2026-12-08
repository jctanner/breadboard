# CC-178: OpenClaw Enterprise pilot on testbox

## Goal

Deploy a pinned OCC control plane and verify a governed embedded OpenClaw
agent with Model Relay as its only inference route.

## Status

Private pilot deployed and verified on testbox. Helm release `oce` revision 1
is deployed in `openclaw-system`. Both images were built from the approved pin.

- Source pin: `5735ad62a6e02b2140ac816d10a763d0e11f5630`.
- Opt-in testbox chart overlay: `deploy/occ/values-testbox.yaml`.
- K3s v1.35.5+k3s1, one node, 16 CPUs and 62.7 GiB allocatable.
  Default local-path storage is ext4 on /data. No Gateway API installed.
- Chart render with synthetic digest and TEST-NET inputs produced two
  Deployments, one initialization Job, and no Gateway API objects. This
  validates templates only, not startup or tenant routing.
- GHCR returned manifest unknown for the full commit and sha-prefixed tag
  on both images. latest and stable have matching pairs, but for different
  source revisions. Built the controller from the exact checkout instead.
  Its imported manifest digest is
  `sha256:34e5a222af6d1ae9892bd16d12a0efd225f278ccbfd1109e8b3787c5b053353d`.
- Pinned upstream Kubernetes Compute grants embedded workloads broad HTTPS
  egress. Ordinary Kubernetes NetworkPolicies are additive. A relay-only
  allow policy does not remove the upstream broad allow. User clarified
  that Model Relay is for inference only. Configure one Messages endpoint
  and no direct provider fallback. Do not claim broad egress is blocked.
- Leave CC-172, shared dashboard rollout, and Fullsend OpenShell unchanged.
  No push or PR without approval.

## Scope and handoff

The console now uses the testbox LAN ingress on
`https://occ.dashboard.testbox.local/console/` (192.168.1.145:443).
The existing CA permits descendants of dashboard.testbox.local.
The proxy leaf certificate was reissued with the additional name;
the root CA did not change. The original loopback URL is no longer
the configured sign-in origin. No dashboard deployment, external
publication, or CC-172 work was changed.

The model key expires after seven days. Rotate or reprovision it
before extending the pilot. Only the dedicated pilot tenant namespace
was given runtime RoleBindings. OCC's automatically created default
tenant was left unused, without runtime RoleBindings.

## Live verification

- Both PostgreSQL roles authenticated independently using hostname-verified
  TLS 1.3. The database server reported TLS active for both sessions.
- The Helm render passed live server dry-run for the primary namespace and
  client dry-run for Roles in the separately rendered Secret namespace.
- The pinned controller returned `installation-startup-ready` for the
  pilot configuration with a synthetic runtime digest in the offline check.
- The dedicated seven-day Messages credential was stored in
  `openclaw-system/occ-pilot-relay`. A direct Relay smoke request returned
  HTTP 200 and nonce `cc178-relay-6541a35cde78` from Claude Sonnet 4.6.
  This is a Relay check, not a response from an OCC-managed agent.
- Loopback HTTPS certificate hostname validation passed. The proxy returned
  the expected HTTP 502 before an OCC upstream was attached.

- The runtime with Breadboard public CA has manifest digest
  `sha256:8738c1d26e4baaf07256fcf5baae246532ca339fa1104db4d953e9edd46205b6`.
  The live gateway ran that digest with no restarts and a bound 10 GiB PVC.
- Helm initialization, migration and bootstrap completed. Both
  control-plane Deployments are Ready. The private console returned HTTP
  200 with hostname-verified TLS. Playwright signed in with the local
  administrator and reached the Agents page.
- Agent `cc178-relay-pilot` in Kubernetes namespace
  `oce-5a5c69cac4262c2` activated revision
  `rev_544f5581-f06d-4f93-b37b-aa454ebb9310`. Its gateway denied an
  unauthenticated request with HTTP 401, then returned nonce
  `CC178_OCC_8f72e6a3ee59396e` to the authenticated request.
- Relay recorded HTTP 200 requests for Claude Sonnet 4.6 under
  `cc178-occ-pilot` during the agent turn, including request
  `8ed31276-abcf-4142-86cf-2a584a69c384`. There is no direct provider
  fallback in the pilot Configuration.
- OCC denied audit reads without the exact permission, then the Playwright
  administrator session read successful deployment and activation events
  after a direct `read_audit` grant on just this Agent. Activation event:
  `aud_da50e0df-b301-4944-a565-bb1bb0cee3a7`.

- LAN handoff: Helm release `oce` revision 2 changed the auth origin without
  re-running schema hooks. The proxy ran the locally built
  `localhost/ingress-proxy:cc178-lan` image. OCC, Dashboard, and Model Relay
  HTTPS returned HTTP 200 at the testbox LAN address with the existing CA.

## Slack follow-up

- Socket Mode is the primary transport, based on the user-provided CC-180
  handoff. Hooksink is not in this path.
- Deployed the pinned Slack emulator at
  `https://slack.dashboard.testbox.local/` and the single-replica bridge.
  The proxy leaf reissue used the existing CA. The bridge established an
  emulator Socket Mode session and received a Playwright browser mention
  in the private `relay-pilot` channel.
- Agent reply blocked. The active Haiku revision
  `rev_e92d9dac-5f43-4121-87fa-e54bfbf085d5` uses trusted-proxy gateway
  authentication. Direct requests from the bridge returned HTTP 401 with
  or without the gateway password. OCC HTTP chat returned 503
  DEPENDENCY_UNAVAILABLE with private routing disabled. No agent reply
  was produced. Do not bypass the trusted-proxy boundary.

## Sibling hostname cutover

- Canonical origins are now `https://occ.testbox.local` and
  `https://slack.testbox.local`. Helm release `oce` revision 3 changed
  the console origin without migration hooks. Slack's public URL and
  the bridge's Web API URL were updated; the socket reconnected.
- The existing root certificate was reissued with two additive DNS
  constraints and the same signing key. No root Secret was deleted.
  The shared proxy leaf remains unchanged for existing services; a
  separate `occ-slack-sibling-tls` SNI leaf serves only the two new names.
- Verified all issued certificates against the updated public CA.
  Verified that the old CA still accepts the existing proxy names,
  including both dashboard-prefixed TLS aliases. New names need the
  updated CA on client machines.
- The hostname change does not fix the separate OCC private routing
  prerequisite for Slack-to-agent replies.

## External chat MVP

- OCC Helm revision 4 and the private ClusterIP chat proxy were deployed
  with Gateway API routing disabled. No Gateway API CRDs were installed.
- The bridge uses an exact-agent service key for the separate Haiku
  canary. The previous Relay Pilot remained Ready and was not redeployed.
- A Playwright mention in `#relay-pilot` produced exactly one reply in the
  same thread. OCC audited admission and completion, and Model Relay
  logged successful Haiku 5.5 requests. See the external-chat runbook for
  revision, thread, and verification details.
- The proxy is pinned to one revision and trusted by its observed /32.
  A proxy reschedule or Agent redeploy requires requalification before
  chat will work again. Live redelivery was not forced.
