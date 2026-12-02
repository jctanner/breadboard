"""Configure the CLI from the Breadboard cluster it runs against.

Breadboard is self-contained: models go through Model Relay and Jira is the
in-cluster emulator, so the CLI needs no settings file. ``configure()``
fills the environment the phases and Claude Code read:

- In a pod (``KUBERNETES_SERVICE_HOST`` set), the job's own environment
  already has Jira from ``pipeline-secrets`` and the relay credential; only
  the dashboard-style ``PIPELINE_MODEL_RELAY_URL``/``_PROJECT`` are applied.
- On a host, everything comes from the cluster the current kubeconfig
  selects: the stack's domain (the dashboard's ``BREADBOARD_DOMAIN``), the
  relay's Messages API at ``https://relay-api.<domain>`` with the
  ``breadboard-host`` key from Secret ``breadboard-host-relay-key``, the Jira
  emulator at ``https://jira.<domain>`` with the credentials from
  ``pipeline-secrets``, and the stack's CA from ``internal-ca-cert``.

Values already in the environment win, so an explicit export still
overrides. Secret values are held in this process's environment only; the CA
certificate (public) is cached under ``~/.cache/breadboard``.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

NAMESPACE = "ai-pipeline"


class ClusterUnavailable(RuntimeError):
    """The cluster could not supply a required setting."""


def _kubectl_json(*args: str) -> dict:
    try:
        result = subprocess.run(["kubectl", "-n", NAMESPACE, *args, "-o", "json"],
                                capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise ClusterUnavailable(f"kubectl {' '.join(args)}: {exc}") from exc
    if result.returncode != 0:
        raise ClusterUnavailable(f"kubectl {' '.join(args)}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def _secret(name: str) -> dict[str, str]:
    data = _kubectl_json("get", "secret", name).get("data") or {}
    return {k: base64.b64decode(v).decode().strip() for k, v in data.items()}


def _domain() -> str:
    deployment = _kubectl_json("get", "deployment", "pipeline-dashboard")
    for container in deployment["spec"]["template"]["spec"]["containers"]:
        for item in container.get("env") or []:
            if item.get("name") == "BREADBOARD_DOMAIN" and item.get("value"):
                return item["value"]
    return "local"


def _ca_bundle() -> tuple[str, str]:
    """The internal CA file and a bundle of it plus the public CAs."""
    ca = _kubectl_json("get", "configmap", "internal-ca-cert")["data"]["ca.crt"]
    cache = Path.home() / ".cache" / "breadboard"
    cache.mkdir(parents=True, exist_ok=True)
    internal = cache / "internal-ca.crt"
    internal.write_text(ca)
    try:
        import certifi
        public = Path(certifi.where()).read_text()
    except ImportError:
        public = ""
    bundle = cache / "ca-bundle.pem"
    bundle.write_text(public + "\n" + ca)
    return str(internal), str(bundle)


def _apply_relay_vertex_route() -> None:
    """The dashboard's relay settings, as k8s_orchestrator applies them to pods."""
    url = os.getenv("PIPELINE_MODEL_RELAY_URL")
    if not url:
        return
    os.environ.setdefault("ANTHROPIC_VERTEX_BASE_URL", url)
    project = os.getenv("PIPELINE_MODEL_RELAY_PROJECT")
    if project:
        os.environ["ANTHROPIC_VERTEX_PROJECT_ID"] = project
        os.environ.setdefault("GOOGLE_CLOUD_PROJECT", project)


def configure() -> None:
    if os.getenv("KUBERNETES_SERVICE_HOST"):
        _apply_relay_vertex_route()
        return

    domain = os.getenv("BREADBOARD_DOMAIN") or _domain()
    internal_ca, bundle = _ca_bundle()

    # Model Relay's Messages API; never Vertex or Anthropic directly.
    if not os.getenv("ANTHROPIC_BASE_URL"):
        key = _secret("breadboard-host-relay-key").get("api-key")
        if not key:
            raise ClusterUnavailable(
                "Secret breadboard-host-relay-key has no key; run `make host-relay-clients`")
        os.environ["ANTHROPIC_BASE_URL"] = f"https://relay-api.{domain}"
        os.environ["ANTHROPIC_API_KEY"] = key
    os.environ["CLAUDE_CODE_USE_VERTEX"] = "0"
    for name in ("ANTHROPIC_VERTEX_PROJECT_ID", "ANTHROPIC_VERTEX_BASE_URL", "CLOUD_ML_REGION"):
        os.environ.pop(name, None)

    # The in-cluster Jira emulator, through the stack's ingress.
    jira = _secret("pipeline-secrets")
    os.environ.setdefault("JIRA_SERVER", f"https://jira.{domain}")
    os.environ.setdefault("JIRA_USER", jira.get("JIRA_USER", "admin"))
    os.environ.setdefault("JIRA_TOKEN", jira.get("JIRA_TOKEN", ""))

    # Trust the stack's CA: Node (Claude Code) adds it; Python and git use a
    # bundle with the public CAs as well.
    os.environ.setdefault("NODE_EXTRA_CA_CERTS", internal_ca)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", bundle)
    os.environ.setdefault("SSL_CERT_FILE", bundle)


def configure_or_exit() -> None:
    try:
        configure()
    except ClusterUnavailable as exc:
        print(
            "Error: could not configure from the Breadboard cluster.\n"
            f"  {exc}\n"
            "The CLI reads its settings (Model Relay key, Jira emulator, CA) from\n"
            "the cluster the current kubeconfig selects; check `kubectl -n "
            f"{NAMESPACE} get pods`.",
            file=sys.stderr,
        )
        sys.exit(1)
