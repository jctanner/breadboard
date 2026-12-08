#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# != 6 ]]; then
  echo 'Usage: install-testbox.sh CONTEXT UPSTREAM_DIR CONTROLLER_DIGEST RUNTIME_DIGEST ADMIN_EMAIL HTTPS_ORIGIN' >&2
  exit 2
fi
context=$1 checkout=$2 controller=$3 runtime=$4 admin=$5 origin=$6
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
pin=$(cat "$dir/upstream-revision")
[[ $(git -C "$checkout" rev-parse HEAD) == "$pin" ]]
[[ -z $(git -C "$checkout" status --porcelain --untracked-files=no) ]]
[[ $controller =~ ^localhost/cc178-occ-controller@sha256:[a-f0-9]{64}$ ]]
[[ $runtime =~ ^localhost/cc178-occ-runtime@sha256:[a-f0-9]{64}$ ]]
[[ $origin == https://occ.testbox.local || $origin == https://occ.dashboard.testbox.local || $origin == https://occ.testbox.local:18443 ]]
origin_host=${origin#https://}
origin_host=${origin_host%%:*}
k=(kubectl --context "$context" -n openclaw-system)
h=(helm --kube-context "$context" -n openclaw-system)
chart="$checkout/deploy/helm/openclaw-enterprise"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

db_service=$("${k[@]}" get svc occ-postgres -o jsonpath='{.spec.clusterIP}')
db_pod=$("${k[@]}" get pod occ-postgres-0 -o jsonpath='{.status.podIP}')
api_service=$(kubectl --context "$context" -n default get svc kubernetes -o jsonpath='{.spec.clusterIP}')
[[ $db_service =~ ^[0-9.]+$ && $db_pod =~ ^[0-9.]+$ && $api_service =~ ^[0-9.]+$ ]]

args=(-f "$dir/values-testbox.yaml" --set-string "images.controller=$controller"
  --set-string "auth.baseUrl=$origin" --set-string "agentNativeAdmin.domain=agents.$origin_host"
  --set-string "bootstrap.adminEmail=$admin"
  --set-string "database.cidrs[0]=$db_service/32,database.cidrs[1]=$db_pod/32"
  --set-string "cluster.cidrs[0]=$api_service/32")
"${h[@]}" template oce "$chart" "${args[@]}" > "$work/render.yaml"
# Helm creates the separate installation-secret namespace before its Roles.
# A server dry run cannot create that prerequisite namespace for later objects.
yq 'select(.metadata.namespace == null or .metadata.namespace == "openclaw-system")'   "$work/render.yaml" | "${k[@]}" apply --dry-run=server -f -
yq 'select(.metadata.namespace != null and .metadata.namespace != "openclaw-system")'   "$work/render.yaml" | kubectl --context "$context" apply --dry-run=client -f -

exists() {
  [[ -n $("${k[@]}" get secret "$1" --ignore-not-found -o name) ]]
}
sed "s|RUNTIME_IMAGE|$runtime|g" "$dir/installation-testbox.yaml" > "$work/installation.yaml"
if ! exists occ-installation-startup; then
  "${k[@]}" create secret generic occ-installation-startup --from-file="$work/installation.yaml"
else
  "${k[@]}" get secret occ-installation-startup -o 'jsonpath={.data.installation\.yaml}' |
    base64 --decode | cmp - "$work/installation.yaml"
fi
if ! exists occ-auth; then
  openssl rand -hex 32 > "$work/secret"
  "${k[@]}" create secret generic occ-auth --from-file="$work/secret"
fi
if ! exists occ-bootstrap-credentials; then
  openssl rand -hex 24 > "$work/admin-password"
  { printf '%s' occ_; openssl rand 32 | basenc --base64url -w0 | tr -d '='; } > "$work/admin-service-key"
  "${k[@]}" create secret generic occ-bootstrap-credentials \
    --from-file="$work/admin-password" --from-file="$work/admin-service-key"
fi

"${h[@]}" install oce "$chart" "${args[@]}" --wait --timeout 5m
