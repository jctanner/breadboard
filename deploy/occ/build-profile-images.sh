#!/usr/bin/env bash
# Build Breadboard's OCC controller overlay and the local routing/Slack components.
set -euo pipefail
shopt -s inherit_errexit
checkout=${1:?usage: build-profile-images.sh PINNED_CHECKOUT PINNED_UPSTREAM_CONTROLLER_IMAGE}
base=${2:?usage: build-profile-images.sh PINNED_CHECKOUT PINNED_UPSTREAM_CONTROLLER_IMAGE}
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$dir/../.." && pwd)
pin=$(cat "$dir/upstream-revision")
[[ $(podman image inspect --format '{{index .Labels "org.opencontainers.image.revision"}}' "$base") == "$pin" ]]

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
"$dir/prepare-external-chat.sh" "$checkout" "$work/source"
mkdir "$work/controller" "$work/files"
cp "$work/source/apps/controller/src/drivers/compute/kubernetes/index.ts" "$work/controller/index.ts"
cp "$work/source/apps/controller/src/composition/workspace-files.ts" "$work/controller/workspace-files.ts"
cat > "$work/controller/Containerfile" <<'CONTAINERFILE'
ARG OCC_CONTROLLER_BASE
FROM ${OCC_CONTROLLER_BASE}
COPY --chown=node:node index.ts /app/apps/controller/src/drivers/compute/kubernetes/index.ts
COPY --chown=node:node workspace-files.ts /app/apps/controller/src/composition/workspace-files.ts
CONTAINERFILE

# Keep the builds sequential. Do not publish or change any workloads here.
base_id=$(podman image inspect --format '{{.Id}}' "$base")
sum=$( { printf '%s\n' "$pin" "$base_id"; for patch in "$dir"/patches/*.patch; do sha256sum < "$patch"; done; } | sha256sum )
tag="${pin:0:12}-${sum:0:12}"
controller="localhost/cc178-occ-controller:$tag"
podman build --pull=never --build-arg "OCC_CONTROLLER_BASE=$base" --label "org.opencontainers.image.revision=$pin" \
  -t "$controller" "$work/controller" >&2
podman run --rm -i --network=none --workdir /app --entrypoint node \
  "$controller" --input-type=module - < "$dir/test-external-chat.mjs" >&2

proxy=localhost/cc178-occ-chat-proxy:profile
files=localhost/cc178-occ-workspace-files:profile
bridge=localhost/breadboard-slack-occ-bridge:profile
podman build -t "$proxy" "$root/src/occ-chat-proxy" >&2
(cd "$root/src/occ-workspace-files" && CGO_ENABLED=0 go build -trimpath -ldflags='-s -w' -o "$work/files/occ-workspace-files" .)
podman build -t "$files" -f "$root/src/occ-workspace-files/Containerfile.binary" "$work/files" >&2
podman build -t "$bridge" "$root/src/slack-occ-bridge" >&2

ctr=(k3s ctr)
if (( EUID != 0 )); then ctr=(sudo -n "${ctr[@]}"); fi
import() {
  local image=$1 repo=${1%:*} digest
  podman save --format oci-archive "$image" | "${ctr[@]}" images import --digests --base-name "$repo" - >&2
  digest=$("${ctr[@]}" images ls | awk -v image="$image" '$1==image{print $3}')
  [[ $digest =~ ^sha256:[a-f0-9]{64}$ ]]
  if ! "${ctr[@]}" images ls -q | grep -Fx "$repo@$digest" >/dev/null; then
    "${ctr[@]}" images tag "$image" "$repo@$digest" >&2
  fi
  printf '%s\n' "$repo@$digest"
}
controller_ref=$(import "$controller")
proxy_ref=$(import "$proxy")
files_ref=$(import "$files")
bridge_ref=$(import "$bridge")
printf 'OCC_CONTROLLER_IMAGE=%s\n' "$controller_ref"
printf 'OCC_CHAT_PROXY_IMAGE=%s\n' "$proxy_ref"
printf 'OCC_WORKSPACE_IMAGE=%s\n' "$files_ref"
printf 'OCC_SLACK_BRIDGE_IMAGE=%s\n' "$bridge_ref"
