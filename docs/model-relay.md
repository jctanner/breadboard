# Model Relay

Model Relay (`checkouts/model-relay`) is a Rust gateway that accepts Vertex
`rawPredict`/`streamRawPredict` and Anthropic Messages requests from Claude
Code clients, forwards them to a project's upstream account, and records usage
in SQLite. Its own README is the reference for the relay itself; this page
covers how Breadboard runs it.

## Endpoints

| Name | Backend | Purpose |
| --- | --- | --- |
| `https://relay.local` | `model-relay-admin:8081` | Admin console (`/admin/`) and `/api/private/v1/*` |
| `https://relay-api.local` | `model-relay:8080` | Inference: Vertex routes, `/v1/messages`, `/health` |
| `http://model-relay.ai-pipeline.svc.cluster.local:8080` | `model-relay:8080` | In-cluster inference |
| `http://model-relay.ai-pipeline.svc.cluster.local:8082/v1/token` | `model-relay:8082` | In-cluster Google token exchange for `external_account` clients |

Both names route through the host proxy and resolve in-cluster through the
CoreDNS rewrites in `deploy/k8s/22-fullsend-networking.yaml`. Add them to the
host's `/etc/hosts` next to the other `*.local` names.

## Deployment

| File | Role |
| --- | --- |
| `deploy/scripts/05m-build-model-relay.sh` | Builds the checkout's `Dockerfile` (fmt, tests, clippy, release) and imports `model-relay:latest` into k3s |
| `deploy/scripts/27-deploy-model-relay.sh` | Creates the admin key Secret once, applies certificate, manifest and ingress |
| `deploy/k8s/29-model-relay.yaml` | ConfigMap, PVC, two Services and the Deployment |

```bash
make host-deploy-relay      # first deployment
make host-rebuild-relay     # rebuild image, import into k3s, restart
make host-relay-admin-key   # print the admin console key
make host-logs-relay
```

The Deployment runs one replica with the `Recreate` strategy: SQLite and the
managed provider credentials under `/data` (PVC `model-relay-data`) have a single
owner, and the relay refuses to start if another process holds the volume.

Run `make host-rebuild-relay` from the Breadboard root for relay changes.

## Breadboard's relay clients

All agentic traffic in Breadboard goes through the relay; no Breadboard
service, job or onboarded repository holds a Google, Anthropic or OpenAI
credential. `deploy/scripts/relay-clients.py` owns the relay side of that
wiring, and `deploy-all.sh` runs it right after deploying the relay:

| Secret | Relay project / client | Used by |
| --- | --- | --- |
| `gcp-credentials-relay` | `breadboard` / `breadboard-cluster` (exchange-only workload key) | Dashboard Kubernetes and OpenShell jobs (Claude Code and OpenCode in Vertex mode) |
| `fullsend-model-relay-key` | `breadboard` / `fullsend-agents` (Messages key) | Fullsend repositories on the `inference.gateway` route; set on each onboarded repository |
| `epic-evals-relay` | `epic-evals` / `epic-evals` (Messages key) | Epic Creator comparison jobs |
| `strat-evals-relay` | `strat-evals` / `strat-evals` (Messages key) | Strat Creator comparison jobs |
| `observatory-relay` | `observatory` / `observatory` (Messages key) | Observatory chat |

The projects are created with explicit routing and **no upstream account**:
requests are refused with "No upstream route for this model" (never sent to
the simulator) until an operator connects an account in the console and runs:

```bash
make host-relay-assign UPSTREAM=<account-id>   # every Breadboard project
make host-relay-status                          # projects' upstream, keys
make host-relay-clients                         # re-seed; ROTATE=1 for new keys
```

Assigning changes no key or Secret: with explicit routing, changing a
project's default upstream does not invalidate issued keys. Re-running the
seed keeps working keys and replaces Messages keys within a week of their
90-day expiry, so run it periodically.

## Dashboard jobs

Three settings on the dashboard Deployment route job pods through the relay:

| Dashboard setting | Effect on each job pod |
| --- | --- |
| `PIPELINE_MODEL_RELAY_URL` | Set as `ANTHROPIC_VERTEX_BASE_URL` (ends in `/v1`) |
| `PIPELINE_MODEL_RELAY_PROJECT` | Replaces `ANTHROPIC_VERTEX_PROJECT_ID` and sets `GOOGLE_CLOUD_PROJECT` |
| `PIPELINE_GCP_CREDENTIALS_SECRET` | Secret mounted at `/home/pipelineagent/.config/gcloud` (`gcp-credentials-relay`) |

`gcp-credentials-relay` holds `credentials.json`, an `external_account` ADC
configuration whose token URL is the relay's port 8082, and `workload-key`.
The credential's audience names the relay project, and it names the key by
absolute path, so it works only where the Secret is mounted at that path.
`GOOGLE_CLOUD_PROJECT` is required: without it, Google's auth library resolves
the project through Cloud Resource Manager, which rejects the relay's token.

- **OpenShell jobs** get the same settings; the dashboard copies the
  credential and its workload key into the sandbox (rewriting the key path).
  The sandbox policy allows only in-cluster services (the k3s Service range,
  `OPENSHELL_SERVICE_CIDRS`), including the relay's 8080 and 8082, and no
  direct Google egress. The jobs mount the pipeline PVCs, which needs
  `allowDriverConfig` on the OpenShell gateway (`openshell-values.yaml`);
  resource admission stays on, so only the PVCs labelled
  `openshell.ai/sandbox-attachable` for workspace `breadboard` attach.
- **OpenCode jobs** (`harness=opencode`): `scripts/lib/opencode_relay.sh`
  sets the `google-vertex-anthropic` provider's `baseURL` to the relay's
  Vertex path, so OpenCode authenticates with the same relay credential. The
  relay accepts OpenCode's `<model>@default` IDs.

Port 8082 is opened by `SHIM_MOCK_ADC_KEY_ID`, which deliberately names no
registry key, so the keyless metadata token endpoint on that port issues
nothing; only workload-key exchange works.

## Markov workflows

Markov `agent_job` steps (`base: k8s_job`) build their own pods, so they do
not inherit the dashboard's settings. Their step types set
`ANTHROPIC_VERTEX_BASE_URL`, `ANTHROPIC_VERTEX_PROJECT_ID` and
`GOOGLE_CLOUD_PROJECT` for relay project `breadboard` (overriding
`pipeline-secrets`) and mount `gcp-credentials-relay`. The repository-local
`.markovd-cli-config.toml` mounts the same Secret as its default secret volume.

## Fullsend

Repositories onboarded from the dashboard get `inference.gateway` (url
`https://relay-api.<domain>`, `auth: api-key`) in `.fullsend/config.yaml`,
the relay key as their `FULLSEND_INFERENCE_GATEWAY_API_KEY` secret, and
`FULLSEND_MODEL=gateway/<model>` (`FULLSEND_ONBOARD_MODEL`). The Actions
runner has no Vertex settings or Google credential, so a repository still on
the Vertex route fails rather than calling Google.

## Observatory

Observatory's chat agent calls the Messages API through the relay: its
Deployment sets `ANTHROPIC_BASE_URL` to the relay's port 8080 and reads
`OBSERVATORY_ANTHROPIC_API_KEY` from the `observatory-relay` Secret.

The relay forwards each Messages client's `anthropic-version` header as sent,
so current SDKs (which send newer versions than `2023-06-01`) work. On Vertex
upstreams the version also goes in the request body, where Vertex names
`2023-06-01` as `vertex-2023-10-16`.

## Configuration

- `SHIM_BACKEND=mock`: the bootstrap `default` profile is a simulator. Connect
  an upstream account under **Upstream accounts** in the console and assign
  projects to it; the account login runs inside the pod and needs only a
  pasted authorization code for Anthropic OAuth. EnMaaS accounts instead use
  **Set token** to store a personal API token privately on the relay.
  Google Vertex accounts use **Vertex credentials** for their upstream Google
  Cloud project, region and secret service-account JSON. The key stays in a
  private file on the relay volume; Google access tokens refresh automatically.
- `/config/keys.json` is `{ "keys": [] }` and `/config/models.json` is `{}`;
  projects, client keys and model grants are managed in the console and
  persist in SQLite.
- The admin key lives in the `model-relay-admin` Secret, created by the
  deploy script. It defaults to `admin` for local development; set
  `MODEL_RELAY_ADMIN_KEY` before the first deploy to use another value, or
  delete the Secret and redeploy to change it.
- The relay needs egress to Anthropic's login, token and inference endpoints
  for Anthropic accounts, or `https://api.enmaas.devshift.net` for EnMaaS.
  Vertex needs `oauth2.googleapis.com` and the selected Google AI Platform
  endpoint (`aiplatform.googleapis.com` for `global`).

The console's **Models** controls manage each upstream's enabled inventory.
The Projects **Routing** column and editor select a default account plus exact
model overrides, or explicit routes only with no default. The built-in
`vertex-shim-local` project sends `rits/zai-org/glm-5-3` to `enmaas-personal`
and defaults Claude models to `vertex-strat-evals`, using its independently
configured Google Cloud project and region. Clients retain their existing
credentials and select the desired model; the relay chooses its account.
Unavailable destinations fail without falling back to another account.
Projects can inherit that inventory or set an explicit allowlist and blocks;
tokens can narrow access further. Blocks win, including through aliases, and
changes apply to subsequent requests without rotating client credentials.
Existing upstreams retain their prior access until explicit inventory policy
is saved; a saved empty enabled set denies all models.

EnMaaS currently permits only `rits/zai-org/glm-5-3` with medium effort. Its
live catalog omits GLM, so the relay registers it manually and keeps other
discovered models disabled. The `enmaas-glm` project provides a separate
GLM-only option alongside the built-in project's mixed routing.
Clients use relay-issued Messages/MaaS keys or Vertex workload credentials and
select the exact GLM ID; no new edits to user settings files are required.
Input/output limits remain unknown until verified with the provider.
