# Bug: Fullsend sandbox docs and diagram predate Model Relay and the sandbox namespace

Found by CC-144 on corsair (testbox.local), 2026-12-02, while scripting the
demo's runner/OpenShell explanation.

## Summary

`docs/architecture/diagrams/fullsend-agent-sandbox.mmd` and the "Agent
sandbox" section of `docs/fullsend-integration.md` no longer match the
deployed path:

- They show the sandbox reaching **Vertex AI and Google OAuth**. Repositories
  onboarded now use Fullsend's inference-gateway route: a run-scoped
  `inference-gateway-*` provider (profile
  `fullsend-inference-gateway-claude-*`, bounded at 24 h) carrying the
  repository's Model Relay key (job 594 log, `demos/envguard`).
- They do not say where sandboxes live: `Sandbox` objects
  (`agents.x-k8s.io/v1beta1`) in `ai-pipeline` (`openshell-values.yaml`
  `server.sandboxNamespace`), not `openshell-sandboxes`.
- They omit the network split: `openshell-sandbox-workloads` denies all
  egress for the workload pod (ingress only from the supervisor on 5500);
  `openshell-sandbox-supervisors` allows egress. The agent has no network of
  its own; the OpenShell supervisor enforces the provider profiles.

## Expected

The doc and diagram describe the relay route, the sandbox namespace and the
supervisor/workload network split.

## Related

CC-144 demo diagram `var/demos/fullsend-devstack/recording/runner-openshell.mmd`
(drawn from the live stack) could replace the outdated one.
