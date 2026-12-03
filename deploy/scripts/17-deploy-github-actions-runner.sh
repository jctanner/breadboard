#!/usr/bin/env bash
# Configure in-cluster .local DNS and deploy the GitHub emulator Actions runner.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
TOKEN="${GITHUB_EMULATOR_TOKEN:-ghp_admin_default_token}"

echo "==> Configuring in-cluster DNS"
"${SCRIPT_DIR}/apply-domain-manifests.sh" "${PROJECT_ROOT}/deploy/k8s/22-fullsend-networking.yaml"
kubectl -n kube-system rollout restart deployment/coredns
kubectl -n kube-system rollout status deployment/coredns --timeout=120s

echo "==> Creating runner credential secret"
kubectl -n ai-pipeline create secret generic github-actions-runner-credentials \
  --from-literal=token="${TOKEN}" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "==> Deploying GitHub emulator Actions runners"
# Two runners, two tiers (runner consolidation plan): the agent runner at
# site scope, label `fullsend`, serving every Fullsend job in every
# repository; and the hosted stand-in, an upstream actions/runner at
# enterprise scope serving ubuntu-24.04 / ubuntu-latest. The former
# github-actions-config-runner served the deprecated org-mode
# fullsend-dev/.fullsend config repository (Fullsend ADR 0044) and was
# retired in phase 3; nothing had run on it since 2026-09-17.
"${SCRIPT_DIR}/apply-domain-manifests.sh" "${PROJECT_ROOT}/deploy/k8s/23-github-actions-runner.yaml"
"${SCRIPT_DIR}/apply-domain-manifests.sh" "${PROJECT_ROOT}/deploy/k8s/23c-github-actions-site-runner.yaml"

# F4: confine the Fullsend runners to the cluster. Applied here rather than
# left to a manual step, because a policy that only exists on the cluster it
# was typed into regresses on the next deploy-all and nothing reports it.
"${SCRIPT_DIR}/apply-domain-manifests.sh" "${PROJECT_ROOT}/deploy/k8s/27-fullsend-runner-egress.yaml"
kubectl -n ai-pipeline rollout restart statefulset/github-actions-runner
kubectl -n ai-pipeline rollout restart deployment/github-actions-site-runner
kubectl -n ai-pipeline rollout status statefulset/github-actions-runner --timeout=180s
kubectl -n ai-pipeline rollout status deployment/github-actions-site-runner --timeout=180s

echo "==> Runner status"
kubectl -n ai-pipeline get statefulset/github-actions-runner
kubectl -n ai-pipeline get deployment/github-actions-site-runner
kubectl -n ai-pipeline get pods -l 'breadboard.dev/role in (fullsend,fullsend-router)' -o wide
