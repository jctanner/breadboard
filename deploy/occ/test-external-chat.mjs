// Run in the patched controller image, from its /app workdir.
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

const { KubernetesComputeDriver } = await import(pathToFileURL(resolve(
  "apps/controller/src/drivers/compute/kubernetes/index.ts",
)).href);

const revision = {
  id: "rev_e92d9dac-5f43-4121-87fa-e54bfbf085d5",
  namespaceId: "ns_40514dcf-071b-4f3b-9e8f-c8eec1e60944",
  agentId: "agt_6a239492-5880-4634-9824-3f9db938c43c",
  harness: {mode: "embedded"},
  compute: {admission: "http-chat:v1:"},
  configuration: {
    gateway: {},
    agents: {defaults: {}},
  },
};
const d = Object.create(KubernetesComputeDriver.prototype);
d.options = {
  runtime: {},
  network: {gatewayPort: 8080, gatewayTrustedProxyCidrs: ["10.42.0.20/32"]},
};
delete process.env.OCC_BREADBOARD_CHAT_ORIGIN;
delete process.env.OCC_GATEWAY_API_KEY_PATH;
assert.equal(d.getChatCompletionsEndpoint(revision).status, "unavailable");
process.env.OCC_BREADBOARD_CHAT_ORIGIN = "https://occ-chat-proxy.openclaw-system.svc.cluster.local:8443";
assert.equal(d.getChatCompletionsEndpoint(revision).status, "unavailable", "no anonymous mode");
process.env.OCC_GATEWAY_API_KEY_PATH = "/etc/openclaw/breadboard-chat/key";
process.env.OCC_BREADBOARD_CHAT_NAMESPACE = revision.namespaceId;
process.env.OCC_BREADBOARD_CHAT_AGENT = revision.agentId;
assert.equal(d.getChatCompletionsEndpoint({...revision, agentId: "agt_other"}).status, "unavailable");
const endpoint = d.getChatCompletionsEndpoint(revision);
assert.equal(endpoint.status, "available");
assert.equal(endpoint.url, process.env.OCC_BREADBOARD_CHAT_ORIGIN +
  `/http-chat/namespaces/${revision.namespaceId}/agents/${revision.agentId}/revisions/${revision.id}/v1/chat/completions`);
assert.equal(endpoint.model, "openclaw:main");
assert.equal(d.getGatewayEndpoint(revision), undefined, "other native access is unchanged");

const writes = [];
d.reconcile = async (...args) => { writes.push(args[0]); };
const ownership = {namespaceId: revision.namespaceId, agentId: revision.agentId};
const ns = {name: "oce-5a5c69cac4262c2", plane: "control"};
await d.reconcileGatewayRoute(revision, ownership, ns, false);
assert.equal(writes.length, 0, "no pre-activation route publication");
await d.reconcileGatewayRoute(revision, ownership, ns);
assert.deepEqual(writes.map(o => o.kind), ["Service"], "no Gateway API resources");
assert.equal(writes[0].metadata.name, "chat-53cf663c870d-rev-e87ff54b430a");
assert.equal(writes[0].spec.selector["openclaw.dev/revision"], revision.id);

for (const origin of ["https://outside.example.com", "http://proxy.system.svc.cluster.local",
  "https://proxy.system.svc.cluster.local/path", "https://user@proxy.system.svc.cluster.local"]) {
  process.env.OCC_BREADBOARD_CHAT_ORIGIN = origin;
  assert.equal(d.getChatCompletionsEndpoint(revision).status, "unavailable");
}
console.log("OCC resolver and worker publication passed with routing disabled");
