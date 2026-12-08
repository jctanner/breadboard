# OpenClaw Control Plane in Breadboard

OCC is an explicit Breadboard profile, not part of general `deploy-all`.
Slack can run independently. The support scope is embedded OpenClaw agents
using Model Relay for inference, private chat, and the four workspace files.
This profile does not install Envoy, Gateway API, or native gateway admin UI.

## Release workflow

1. Check out the exact revision in `upstream-revision`. The chart, upstream
   controller and OpenClaw runtime must come from the same pin. Build the
   upstream controller and runtime following the pinned project's instructions.
   Use its controller image label `org.opencontainers.image.revision` and keep
   the source checkout unchanged.
2. Run `make host-check-occ OCC_CHECKOUT=/path/to/checkout`. This applies all
   numbered patches to a clean archive, renders the base and routed profiles,
   rejects Gateway API and Envoy resources, and tests the routing services.
3. Run `make host-build-occ OCC_CHECKOUT=/path/to/checkout
   OCC_UPSTREAM_CONTROLLER_IMAGE=<local pinned upstream image>`. This
   builds sequentially, tests the resolver against the packaged controller,
   imports the four local components, and prints immutable image references.
   It does not deploy them or push to a registry.
4. Layer the public Breadboard root CA onto the pinned runtime with
   `Dockerfile.relay-trust`. Tag it `localhost/cc178-occ-runtime:<full pin>`;
   run `import-image.sh runtime` and use the returned digest.
5. Set `OCC_CONTEXT`, `OCC_CHECKOUT`, `OCC_CONTROLLER_IMAGE`,
   `OCC_RUNTIME_IMAGE`, `OCC_ADMIN_EMAIL`, and the target
   `BREADBOARD_DOMAIN`. Run `make host-install-occ`. This installs the
   dedicated TLS PostgreSQL service and pinned control plane. It preserves
   existing bootstrap secrets and refuses to overwrite startup trust or an
   existing Helm release. For a reviewed update, invoke
   `install-profile.sh --upgrade` with the same explicit arguments and the
   site overlay. An existing customized startup config must be supplied
   through `OCC_INSTALLATION_FILE` with matching contents. The script does
   not silently migrate a pilot or replace its database.

The base installation does not create Slack apps, agents, external chat
routes, or workspace routes. Use the [pilot reference](EXTERNAL-CHAT-MVP.md)
and [assistant manifests](assistant/README.md) for the second stage.
They show the site-specific identity, namespace, Secrets and persistent
volume relationships. Configure the relay key as an inference-only Messages
credential scoped to the chosen model. Do not use the relay as a network
proxy. Existing testbox credentials and pilot identifiers are not inputs
for a new cluster.

## Revision changes and trust

Use `reconcile-chat-route.py` (requires `yq` v4) after an approved agent rollout. It looks up
the active revision in OCC, checks that its exact Service has a ready
endpoint, checks the proxy's current /32 against startup trust, and shows
what needs changing. With `--apply` it updates the exact ingress/egress
policies and projected revision pin. Use `--workspace-deployment` for the
assistant to also verify its live workspace volume and repin the two file
endpoints. Run without `--apply` first. The startup CA, keys, and network
trust are never widened by reconciliation.

On testbox, for example:

```sh
python3 deploy/occ/reconcile-chat-route.py \
  --context default --origin https://occ.testbox.local --connect-ip 192.168.1.145 \
  --proxy occ-assistant-chat-proxy --tenant oce-5a5c69cac4262c2 \
  --ingress-policy occ-assistant-chat-proxy-ingress \
  --workspace-deployment occ-assistant-workspace
```

If a chat proxy pod IP changes, the command fails closed. Trust repair and
a fresh gateway revision are still required in that case. A shared pod
CIDR is not an acceptable replacement for this pin. The clean-cluster
qualification should cover Slack login and threaded delivery, workspace
read/save, assistant rollout and recall, and chat proxy pod replacement.
Use `check-site.py` for a read-only site smoke test with exact OCC and Slack
IDs once the workspace service and QE token exist. It verifies both URLs,
the four workspace reads, and the authentication boundaries without
printing credentials or conversations. The existing testbox installation
is a working reference, not evidence that the clean-cluster profile has passed.

# Original testbox pilot procedure

This is opt-in. The default Breadboard deploy does not install OCC. Use
the exact source revision in `upstream-revision` for the Helm chart, controller,
and runtime. Run builds sequentially and do not push the local images.

1. Run `provision-postgres.sh CONTEXT` for the dedicated PostgreSQL 18.6
   database. It creates the two limited database roles, a local 20 GiB
   volume, the TLS server certificate, and separate OCC connection Secrets.
   Leaf TLS certificates expire after 90 days and need operator rotation
   before expiry. The pilot CA signing key is not retained.
2. Build the upstream runtime and controller using the pinned upstream
   source build instructions. Tag each with
   `localhost/cc178-occ-ROLE:SOURCE_REVISION`. For Model Relay, layer
   `Dockerfile.relay-trust` onto the runtime with only the public Breadboard
   CA as build context. Import both images using `import-image.sh` and use
   its printed digest references.
3. Run `install-testbox.sh CONTEXT UPSTREAM_DIR CONTROLLER_DIGEST
   RUNTIME_DIGEST ADMIN_EMAIL HTTPS_ORIGIN`. Use
   `https://occ.testbox.local` for testbox LAN access. The pilot
   also supports `https://occ.testbox.local:18443` for initial loopback checks.
   The install script performs a static render and API preflight, prepares
   OCC bootstrap Secrets, then submits a fresh Helm install. Inspect an
   existing release or bootstrap failure before retrying.
4. For LAN access, the Breadboard proxy needs the `occ` route
   and its separate `occ-slack-sibling-tls` leaf. Use the proxy source in this
   checkout or a published image with that route. On client machines,
   use the updated Breadboard root CA and add
   `192.168.1.145 occ.testbox.local` to hosts or LAN DNS. Open
   `https://occ.testbox.local/console/`. The CA was reissued with the
   sibling names and the same signing key.
5. Run `python3 deploy/occ/provision-relay.py CONTEXT` to create or confirm a
   dedicated, short-lived Messages credential. Bind it to the pilot Agent
   through OCC's Kubernetes Secret driver. Use `agent-model-relay.json`
   for the model configuration and render `agent-relay-egress.yaml` into
   that tenant with the current `ingress-proxy` ClusterIP. OCC creates the
   tenant namespace. Before deploying, bind the chart’s tenant API,
   configuration, and worker roles to the system service accounts there,
   following the pinned upstream production Agent guide. The relay is for
   inference only. Verify
   that an authenticated Agent turn using the selected model appears in
   Model Relay usage under the pilot credential.

Do not store credential values or local CA private keys in Git. Do not route
Git, channels or plugin traffic through the relay. This pilot does not claim
the upstream Kubernetes driver blocks other outbound HTTPS.
