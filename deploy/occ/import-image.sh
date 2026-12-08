#!/usr/bin/env bash
# Import an already built Podman image under its actual manifest digest.
set -euo pipefail
umask 077
role=${1:?usage: import-image.sh controller\|runtime}
[[ $role == controller || $role == runtime ]]
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
pin=$(cat "$dir/upstream-revision")
repo="localhost/cc178-occ-$role"
tag="$repo:$pin"
[[ $(podman image inspect "$tag" --format '{{index .Labels "org.opencontainers.image.revision"}}') == "$pin" ]]
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
podman save --format oci-archive -o "$work/image.tar" "$tag" >&2
sudo -n k3s ctr images import --digests --base-name "$repo" "$work/image.tar" >&2
digest=$(sudo -n k3s ctr images list | awk -v ref="$tag" '$1 == ref {print $3}')
[[ $digest =~ ^sha256:[a-f0-9]{64}$ ]]
if ! sudo -n k3s ctr images list -q | awk -v ref="$repo@$digest" '$0 == ref {found=1} END {exit !found}'; then
  sudo -n k3s ctr images tag "$tag" "$repo@$digest" >&2
fi
printf '%s\n' "$repo@$digest"
