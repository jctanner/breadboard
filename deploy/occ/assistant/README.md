# Breadboard Assistant on testbox

A general-purpose persistent Slack companion. In the private
`#breadboard-assistant` channel on `slack.testbox.local`, mention
**@Breadboard Assistant** on each turn, including replies in a thread.
Use “remember,” “what do you remember,” “correct,” and “forget” to manage
its workspace notes. Slack thread context is separate from durable memory.

The four Markdown files in this directory were supplied as
`initialWorkspaceFiles` when creating the agent. The agent configuration
uses Claude Haiku 5.5 through Model Relay and allows only workspace
`read`, `write`, and `edit` tools. `MEMORY.md` is created by the agent
after an explicit remember request. The agent's gateway state is mounted on
its own persistent volume rather than the bridge's SQLite inbox volume.

To render the same assistant for another cluster, run
`python3 deploy/occ/assistant/render.py configuration --domain <domain>`
and submit it as an OCC Agent Configuration. Then use `render.py agent`
with the returned `--configuration` ID, `--namespace`, and `--secret-id`
from the target OCC namespace. This produces a creation payload with all
four initial workspace files and a reference to the namespace-local Model
Relay credential. It does not copy any credentials or write to OCC.

## Routing on testbox

Relay Pilot retains its original route and bridge. The assistant uses
a separate Slack app, bridge, exact-agent OCC credential and private chat
proxy. For a future Helm reconciliation, rebuild the controller against
the OCC pin with the three patches from `../patches/` and layer
`testbox-values.yaml` over the established primary-route values. The
live controller was updated in place, so the secondary settings are
not stored in the current Helm release values.

- Controller image imported locally as
  `localhost/cc178-occ-controller:second-route`, manifest digest
  `sha256:bd44848595890a093c7c62fa66835518598df218a59bca650a6ce5b4ae2a1ab4`.
- Proxy `occ-assistant-chat-proxy` has a current trusted pod CIDR of
  `10.42.0.232/32` and is pinned to revision
  `rev_a554c069-a861-41fb-a766-33eb50e559ef`. Retain the original
  proxy CIDR and CA when adding or changing the assistant's entry.
  If the proxy pod IP or agent revision changes, reconcile the trust
  and exact-revision pin before using the route.
- `bridge-testbox.yaml` assumes the live `slack-occ-assistant` Secret.
  It references the dedicated bot/app tokens and exact-agent OCC key
  without storing any credentials here. Rotate the OCC service key before
  its one-year expiration.

## Verified live

A Slack mention saved the synthetic notebook preference to `MEMORY.md`.
The assistant gateway was restarted with the same volume, the file still
contained the entry, and a mention in a new Slack thread recalled it from
the file. No Gateway API or Envoy resources were introduced.


## OCC Workspace tab

The primary and secondary chat proxies still handle chat only. The
assistant's Workspace tab instead uses the private
`occ-assistant-workspace` HTTPS Service defined in
`workspace-files-testbox.yaml`. The backend mounts only the assistant
workspace subdirectory. It allows GET and PUT for the four console files,
rejects links, and writes through atomic replacement. It cannot operate
on `MEMORY.md`. OCC still authorizes reads and writes against the
currently selected agent revision and audits writes.

The live API uses `localhost/cc178-occ-controller:workspace-files1`
(`sha256:84c9a19d8221063c20ae7da23ba74c43d1976fa7d06c762d2e4aa7c8daa00914`);
the worker remains on the second-route image. The file Service uses
`localhost/cc178-occ-workspace-files:v1`
(`sha256:7933cdc0a15462b02a772139f11149766ee29115b1f74fabe2caac7d2b15c34a`).
For a future Helm reconciliation, use the workspace-enabled API image
and preserve the workspace values. The API and file service share a
dedicated key through separate Secrets. The server certificate must cover
the internal Service name and chain to the assistant CA already trusted
by the API. Update the Service and API revision pins together after a
new assistant revision is active. The service uses one pod in the
four-pod tenant quota.

Live verification read all four files through OCC, rejected anonymous
access and a non-allowlisted filename, and saved and reread `SOUL.md`
without changing its contents.
