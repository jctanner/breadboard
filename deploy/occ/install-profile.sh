#!/usr/bin/env bash
# Explicit OCC profile install/upgrade. Never called from deploy-all.
set -euo pipefail
umask 077
if [[ $# -lt 6 || $# -gt 7 || ! $1 =~ ^--(install|upgrade)$ ]]; then
  echo 'Usage: install-profile.sh --install|--upgrade CONTEXT PINNED_CHECKOUT CONTROLLER_DIGEST RUNTIME_DIGEST ADMIN_EMAIL [SITE_VALUES]' >&2
  exit 2
fi
mode=$1 context=$2 checkout=$3 controller=$4 runtime=$5 admin=$6 site_values=${7:-}
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$dir/../.." && pwd)
domain=${BREADBOARD_DOMAIN:-local}
python3 "$root/deploy/scripts/render_domain_manifest.py" /dev/null "$domain" >/dev/null
[[ $domain =~ ^[a-z0-9]+([a-z0-9.-]*[a-z0-9])?$ ]]
[[ $controller =~ ^localhost/cc178-occ-controller@sha256:[a-f0-9]{64}$ ]]
[[ $runtime =~ ^localhost/cc178-occ-runtime@sha256:[a-f0-9]{64}$ ]]
[[ $admin == *'@'* ]]
[[ -z $site_values || -f $site_values ]]
[[ -z ${OCC_INSTALLATION_FILE:-} || -f $OCC_INSTALLATION_FILE ]]

k=(kubectl --context "$context" -n openclaw-system)
h=(helm --kube-context "$context" -n openclaw-system)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
"$dir/prepare-external-chat.sh" "$checkout" "$work/source"
chart="$work/source/deploy/helm/openclaw-enterprise"
releases=$("${h[@]}" list --all --filter '^oce$' -q)
if [[ $mode == --install && -n $releases ]]; then
  echo 'OCC release already exists. Not installing over it.' >&2
  exit 1
elif [[ $mode == --upgrade && $releases != oce ]]; then
  echo 'No existing OCC release to upgrade.' >&2
  exit 1
fi

# Pre-render with non-routable CIDRs to validate site values before mutations.
origin="https://occ.$domain"
args=(-f "$dir/values-testbox.yaml")
[[ -z $site_values ]] || args+=(-f "$site_values")
args+=(--set-string "images.controller=$controller" --set-string "auth.baseUrl=$origin"
  --set-string "agentNativeAdmin.domain=agents.occ.$domain" --set-string "bootstrap.adminEmail=$admin"
  --set gatewayRouting.enabled=false --set agentNativeAdmin.enabled=false)
"${h[@]}" template oce "$chart" "${args[@]}" --set-string 'database.cidrs[0]=192.0.2.10/32,cluster.cidrs[0]=192.0.2.20/32' > "$work/preflight.yaml"
if grep -Eq '^kind: (Gateway|HTTPRoute|EnvoyProxy|SecurityPolicy)$' "$work/preflight.yaml"; then
  echo 'The OCC profile does not provision Gateway API or Envoy.' >&2
  exit 1
fi
if [[ $mode == --install ]]; then "$dir/provision-postgres.sh" "$context"; fi
"${k[@]}" rollout status statefulset/occ-postgres --timeout=180s
db_service=$("${k[@]}" get svc occ-postgres -o jsonpath='{.spec.clusterIP}')
db_pod=$("${k[@]}" get pod occ-postgres-0 -o jsonpath='{.status.podIP}')
api_service=$(kubectl --context "$context" -n default get svc kubernetes -o jsonpath='{.spec.clusterIP}')
args+=(--set-string "database.cidrs[0]=$db_service/32,database.cidrs[1]=$db_pod/32"
  --set-string "cluster.cidrs[0]=$api_service/32")
"${h[@]}" template oce "$chart" "${args[@]}" > "$work/render.yaml"
if [[ -n ${OCC_INSTALLATION_FILE:-} ]]; then
  sed "s|RUNTIME_IMAGE|$runtime|g" "$OCC_INSTALLATION_FILE" > "$work/installation.yaml"
else
  sed "s|RUNTIME_IMAGE|$runtime|g" "$dir/installation-profile.yaml" > "$work/installation.yaml"
fi
# Never overwrite the live trust policy or credentials as a side effect of Helm.
exists() { [[ -n $("${k[@]}" get secret "$1" --ignore-not-found -o name) ]]; }
if exists occ-installation-startup; then
  if ! "${k[@]}" get secret occ-installation-startup -o 'jsonpath={.data.installation\.yaml}' |
    base64 --decode | cmp -s - "$work/installation.yaml"; then
    echo 'OCC startup configuration drift. Supply the reviewed installation file; live configuration was not overwritten.' >&2
    exit 1
  fi
elif [[ $mode == --install ]]; then
  "${k[@]}" create secret generic occ-installation-startup --from-file="$work/installation.yaml"
else
  echo 'No existing OCC startup configuration to upgrade.' >&2
  exit 1
fi
if [[ $mode == --install ]]; then
  if ! exists occ-auth; then
    openssl rand -hex 32 > "$work/secret"
    "${k[@]}" create secret generic occ-auth --from-file="$work/secret"
  fi
  if ! exists occ-bootstrap-credentials; then
    openssl rand -hex 24 > "$work/admin-password"
    { printf 'occ_'; openssl rand 32 | basenc --base64url -w0 | tr -d '='; } > "$work/admin-service-key"
    "${k[@]}" create secret generic occ-bootstrap-credentials --from-file="$work/admin-password" --from-file="$work/admin-service-key"
  fi
fi
"${h[@]}" "${mode#--}" oce "$chart" "${args[@]}" --wait --timeout 5m
echo "OCC console: $origin/console/"
