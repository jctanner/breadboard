#!/usr/bin/env bash
# Offline manifest qualification against a local checkout at the OCC pin.
set -euo pipefail
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$dir/../.." && pwd)
checkout=${1:?usage: check-profile.sh PINNED_OCC_CHECKOUT}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

"$dir/prepare-external-chat.sh" "$checkout" "$work/source"
chart="$work/source/deploy/helm/openclaw-enterprise"
args=(-f "$dir/values-testbox.yaml" --set-string bootstrap.adminEmail=admin@example.invalid --set-string "images.controller=localhost/cc178-occ-controller@sha256:$(printf %064d 1)" --set-string "cluster.cidrs[0]=192.0.2.1/32" --set-string "database.cidrs[0]=192.0.2.2/32")
helm template oce "$chart" "${args[@]}" > "$work/base.yaml"
helm template oce "$chart" "${args[@]}" \
  -f "$dir/assistant/testbox-values.yaml" \
  --set-string breadboardExternalChat.origin=https://occ-chat-proxy.openclaw-system.svc.cluster.local:8443 \
  --set-string breadboardExternalChat.secretName=occ-chat-client \
  --set-string breadboardExternalChat.namespaceId=ns_40514dcf-071b-4f3b-9e8f-c8eec1e60944 \
  --set-string breadboardExternalChat.agentId=agt_ff0b008d-c704-4b55-a988-d2a2c9db2b1a \
  > "$work/with-workspace.yaml"

for file in "$work/"*.yaml; do
  if grep -Eq '^kind: (Gateway|HTTPRoute|EnvoyProxy|SecurityPolicy)$' "$file"; then
    echo "Unexpected Gateway API/Envoy dependency in $file" >&2
    exit 1
  fi
done
if grep -q 'OCC_BREADBOARD_\|name: breadboard-workspace' "$work/base.yaml"; then
  echo 'Base profile unexpectedly enabled a private compatibility route' >&2
  exit 1
fi
[[ $(grep -c 'name: OCC_BREADBOARD_CHAT_SECONDARY_' "$work/with-workspace.yaml") == 6 ]]
[[ $(grep -c 'name: OCC_BREADBOARD_WORKSPACE_' "$work/with-workspace.yaml") == 5 ]]
[[ $(grep -c 'name: breadboard-workspace' "$work/with-workspace.yaml") == 2 ]]
for component in occ-chat-proxy occ-workspace-files; do
  (cd "$root/src/$component" && go test ./...)
done
printf '%s\n' 'OCC patches, offline Helm profiles, and routing-service tests passed.'
