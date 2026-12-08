#!/usr/bin/env python3
"""Qualify and optionally repin an existing private OCC chat route."""
import argparse
import base64
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
from urllib.parse import urlsplit

SYSTEM = "openclaw-system"
SEL = "openclaw.dev/"
ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def exact_id(value, prefix):
    require(isinstance(value, str) and value.startswith(prefix) and ID.fullmatch(value[len(prefix):]),
            f"Expected an exact {prefix} ID")
    return value


def revision_service(agent, revision):
    def short(value):
        return hashlib.sha256(value.encode()).hexdigest()[:12]
    return f"chat-{short(agent)}-rev-{short(revision)}"


def selector_path(policy, direction, expected, tenant=None, proxy=None):
    peer_field = {"ingress": "from", "egress": "to"}[direction]
    matches = []
    for i, rule in enumerate(policy["spec"][direction]):
        for j, peer in enumerate(rule.get(peer_field, [])):
            peer_labels = peer.get("podSelector", {}).get("matchLabels", {})
            labels = policy["spec"]["podSelector"].get("matchLabels", {}) if direction == "ingress" else peer_labels
            if all(labels.get(key) == value for key, value in expected.items()) and SEL + "revision" in labels:
                if tenant is not None:
                    namespace_labels = peer.get("namespaceSelector", {}).get("matchLabels", {})
                    require(any(p.get("port") == 8080 and p.get("protocol") == "TCP"
                                for p in rule.get("ports", [])), "Expected the private gateway port")
                    if direction == "egress":
                        require(policy["spec"]["podSelector"].get("matchLabels") == {"app": proxy} and
                                namespace_labels == {"kubernetes.io/metadata.name": tenant},
                                "Unexpected chat proxy egress policy scope")
                    else:
                        require(peer_labels == {"app": proxy} and
                                namespace_labels == {"kubernetes.io/metadata.name": SYSTEM},
                                "Unexpected gateway ingress policy scope")
                matches.append((f"/spec/{direction}/{i}/{peer_field}/{j}/podSelector/matchLabels" if direction == "egress"
                                else "/spec/podSelector/matchLabels", labels))
    require(len(matches) == 1, f"Expected one exact {direction} rule in {policy['metadata']['name']}")
    return matches[0]


def env_at(deployment, container_name, name):
    containers = deployment["spec"]["template"]["spec"]["containers"]
    hits = [(i, j, item) for i, container in enumerate(containers)
            if container["name"] == container_name for j, item in enumerate(container.get("env", []))
            if item["name"] == name]
    require(len(hits) == 1 and isinstance(hits[0][2].get("value"), str), f"Expected exactly one literal {name}")
    i, j, item = hits[0]
    return item["value"], f"/spec/template/spec/containers/{i}/env/{j}/value"


def workspace_updates(get, args, namespace, agent, revision, endpoints):
    """Bind the file service to the same known PVC as the active gateway."""
    if not args.workspace_deployment:
        return []
    name = args.workspace_deployment
    files = get(args.tenant, "deployment", name)
    require(files["spec"]["selector"].get("matchLabels") == {"app": name}, "Unexpected workspace selector")
    for key, expected in (("OCC_NAMESPACE_ID", namespace), ("OCC_AGENT_ID", agent)):
        require(env_at(files, "files", key)[0] == expected, f"Workspace {key} does not match the proxy")
    claims = []
    pods = {e.get("targetRef", {}).get("name") for e in endpoints
            if e.get("targetRef", {}).get("kind") == "Pod"}
    require(len(pods) == 1, "Workspace reconciliation needs one ready active gateway pod")
    for pod in pods:
        spec = get(args.tenant, "pod", pod)["spec"]
        gateway = next(c for c in spec["containers"] if c["name"] == "gateway")
        mount = next(m for m in gateway["volumeMounts"] if m["mountPath"] == "/home/node/.openclaw/workspace")
        require(mount.get("subPath") == "workspace", "Unexpected gateway workspace subPath")
        claims += [v["persistentVolumeClaim"]["claimName"] for v in spec["volumes"] if v["name"] == mount["name"]]
    spec = files["spec"]["template"]["spec"]
    container = next(c for c in spec["containers"] if c["name"] == "files")
    mount = next(m for m in container["volumeMounts"] if m["mountPath"] == "/workspace")
    require(mount.get("subPath") == "workspace" and len(set(claims)) == 1 and
            any(v["name"] == mount["name"] and v.get("persistentVolumeClaim", {}).get("claimName") == claims[0]
                for v in spec["volumes"]), "Workspace service is not on the active gateway's workspace volume")
    api = get(SYSTEM, "deployment", "openclaw-enterprise-api")
    for key, expected in (("ORIGIN", f"https://{name}.{args.tenant}.svc.cluster.local:8443"),
                          ("NAMESPACE", namespace), ("AGENT", agent)):
        require(env_at(api, "api", "OCC_BREADBOARD_WORKSPACE_" + key)[0] == expected,
                f"API workspace {key} does not match the service")
    updates = []
    for kube_ns, dep, container_name, key in (
        (args.tenant, files, "files", "OCC_REVISION_ID"),
        (SYSTEM, api, "api", "OCC_BREADBOARD_WORKSPACE_REVISION"),
    ):
        current, path = env_at(dep, container_name, key)
        if current != revision:
            updates.append((kube_ns, "deployment", dep, path))
    return updates

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True)
    parser.add_argument("--proxy", required=True)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--ingress-policy", required=True)
    parser.add_argument("--origin", default=f"https://occ.{os.environ.get('BREADBOARD_DOMAIN', 'local')}")
    parser.add_argument("--connect-ip", type=ipaddress.IPv4Address, help="Override destination IP, retaining TLS hostname")
    parser.add_argument("--workspace-deployment", help="Also update the assistant file service and API pins")
    parser.add_argument("--apply", action="store_true", help="Update exact policy selectors and projected revision pin")
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    require(origin.scheme == "https" and origin.hostname and not (
        origin.username or origin.password or origin.path or origin.query or origin.fragment
    ), "Specify an HTTPS origin without a path or credentials")

    def kubectl(namespace, *words, payload=None):
        return subprocess.run(["kubectl", "--context", args.context, "-n", namespace, *words],
                              input=json.dumps(payload) if payload is not None else None,
                              text=True, check=True, stdout=subprocess.PIPE).stdout

    def get(namespace, kind, name):
        return json.loads(kubectl(namespace, "get", kind, name, "-o", "json"))

    def patch(namespace, kind, obj, updates):
        name = obj["metadata"]["name"]
        status = kubectl(namespace, "patch", kind, name, "--type=json", "--patch-file=/dev/stdin",
                         payload=[{"op": "test", "path": "/metadata/resourceVersion",
                                   "value": obj["metadata"]["resourceVersion"]}, *updates])
        print(status.strip())

    dep = get(SYSTEM, "deployment", args.proxy)["spec"]
    require(dep["selector"].get("matchLabels") == {"app": args.proxy}, "Unexpected proxy selector")
    podspec = dep["template"]["spec"]
    container = next(c for c in podspec["containers"] if c["name"] == "proxy")
    env = {entry["name"]: entry.get("value") for entry in container["env"]}
    agent = exact_id(env.get("OCC_AGENT_ID"), "agt_")
    namespace = exact_id(env.get("OCC_NAMESPACE_ID"), "ns_")
    require(env.get("GATEWAY_NAMESPACE") == args.tenant and
            env.get("OCC_REVISION_FILE") == "/etc/occ-revision/revision", "Unexpected proxy routing configuration")
    pin_mount = next(v for v in container["volumeMounts"] if v["mountPath"] == "/etc/occ-revision")
    pin_name = next(v["configMap"]["name"] for v in podspec["volumes"] if v["name"] == pin_mount["name"])
    pods = json.loads(kubectl(SYSTEM, "get", "pods", "-l", f"app={args.proxy}", "-o", "json"))["items"]
    ready = [pod for pod in pods if not pod["metadata"].get("deletionTimestamp") and
             any(c["type"] == "Ready" and c["status"] == "True" for c in pod["status"].get("conditions", []))]
    require(len(ready) == 1, "The proxy must have exactly one ready pod")
    source = f"{ipaddress.IPv4Address(ready[0]['status']['podIP'])}/32"
    startup = base64.b64decode(get(SYSTEM, "secret", "occ-installation-startup")["data"]["installation.yaml"])
    cmd = ["yq", "-o=json", ".drivers.compute.configuration.network.gatewayTrustedProxyCidrs", "-"]
    trusted = json.loads(subprocess.check_output(cmd, input=startup))
    require(trusted and source in trusted, f"Proxy is now {source}, which OCC does not trust. No trust changes made.")

    ca = get("ai-pipeline", "configmap", "internal-ca-cert")["data"]["ca.crt"]
    key = base64.b64decode(get(SYSTEM, "secret", "occ-bootstrap-credentials")["data"]["admin-service-key"]).decode()
    tls = ssl.create_default_context(cadata=ca)

    def active_revision():
        conn = http.client.HTTPSConnection(origin.hostname, origin.port or 443, context=tls, timeout=15)
        if args.connect_ip:
            conn._create_connection = lambda addr, timeout, local: socket.create_connection(
                (str(args.connect_ip), addr[1]), timeout, local)
        try:
            conn.request("GET", f"/namespaces/{namespace}/agents/{agent}", headers={"x-api-key": key})
            resp = conn.getresponse()
            require(resp.status == 200, f"OCC agent read returned HTTP {resp.status}")
            result = json.load(resp)["data"]
        finally:
            conn.close()
        require(result.get("desiredRuntimeState") == "running", "OCC agent is not running")
        return exact_id(result.get("activeRevisionId"), "rev_")

    revision = active_revision()
    service_name = revision_service(agent, revision)
    service = get(args.tenant, "service", service_name)
    expected = {SEL + "namespace": namespace, SEL + "agent": agent, SEL + "workload-role": "gateway"}
    selector = service["spec"]["selector"]
    require(all(selector.get(k) == v for k, v in (expected | {SEL + "revision": revision}).items()) and
            any(p["port"] == 8080 and p.get("protocol") == "TCP" for p in service["spec"]["ports"]),
            "OCC revision Service has an unexpected selector or port")
    slices = json.loads(kubectl(args.tenant, "get", "endpointslices",
                               "-l", f"kubernetes.io/service-name={service_name}", "-o", "json"))["items"]
    endpoints = [e for s in slices for e in s["endpoints"]
                 if e.get("conditions", {}).get("ready") is True and e.get("addresses")]
    require(endpoints, "OCC revision Service has no ready endpoint")

    pin = get(SYSTEM, "configmap", pin_name)
    policies = [(SYSTEM, get(SYSTEM, "networkpolicy", args.proxy), "egress"),
                (args.tenant, get(args.tenant, "networkpolicy", args.ingress_policy), "ingress")]
    steps = []
    for kube_ns, policy, direction in policies:
        path, labels = selector_path(policy, direction, expected, args.tenant, args.proxy)
        if labels[SEL + "revision"] != revision:
            steps.append((kube_ns, "networkpolicy", policy, path + "/openclaw.dev~1revision"))
    if pin["data"]["revision"] != revision:
        steps.append((SYSTEM, "configmap", pin, "/data/revision"))
    steps += workspace_updates(get, args, namespace, agent, revision, endpoints)
    print(f"{args.proxy}: active {revision}, ready Service {service_name}, trusted source {source}.")
    if not steps:
        print("The policies and projected revision are already in sync.")
        return
    print(f"{len(steps)} objects need repinning" + ("." if args.apply else "; no writes requested."))
    if args.apply:
        require(active_revision() == revision, "Active revision changed during qualification. Retry.")
        for kube_ns, kind, obj, path in steps:
            patch(kube_ns, kind, obj, [{"op": "replace", "path": path, "value": revision}])
            if kind == "deployment":
                print(kubectl(kube_ns, "rollout", "status", "deployment/" + obj["metadata"]["name"],
                              "--timeout=90s").strip())
        print("Wait for the projected pin to refresh, then smoke-test Slack and any configured workspace route.")


if __name__ == "__main__":
    main()
