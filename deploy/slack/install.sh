#!/usr/bin/env bash
# Build from the pin and apply the standalone Slack emulator.
set -euo pipefail
umask 077

dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$dir/../.." && pwd)
domain=${BREADBOARD_DOMAIN:-local}
mode=${1:-apply}
case "$mode" in apply|--render|--build|--rebuild) ;; *) echo "Usage: $0 [--render|--build|--rebuild]" >&2; exit 2 ;; esac
if [[ ! $domain =~ ^[a-z0-9]+([a-z0-9.-]*[a-z0-9])?$ || ${#domain} -gt 230 ]]; then
  echo 'BREADBOARD_DOMAIN must be a lowercase DNS name' >&2
  exit 2
fi
python3 "$root/deploy/scripts/render_domain_manifest.py" /dev/null "$domain" >/dev/null
pin=$(cat "$dir/upstream-revision")
[[ $pin =~ ^[a-f0-9]{40}$ ]]
shopt -s nullglob
patches=("$dir"/patches/[0-9]*.patch)
(("${#patches[@]}" > 0))
checksum=$( { printf '%s\n' "$pin"; for patch in "${patches[@]}"; do sha256sum < "$patch"; done; } | sha256sum )
image="localhost/breadboard-slack-emulator:${pin:0:12}-${checksum:0:12}"
render() {
  sed -e "s|SLACK_EMULATOR_IMAGE|$image|g" -e "s|https://slack.local|https://slack.$domain|g" "$dir/emulator.yaml"
}
if [[ $mode == --render ]]; then
  render
  exit
fi

ctr=(k3s ctr)
if (( EUID != 0 )); then ctr=(sudo -n "${ctr[@]}"); fi
known=$("${ctr[@]}" images ls -q)
if [[ $mode == --rebuild ]] || ! grep -Fxq "$image" <<<"$known"; then
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  checkout=${SLACK_EMULATOR_CHECKOUT:-"$root/checkouts/slack-emulator"}
  if git -C "$checkout" cat-file -e "$pin^{commit}" 2>/dev/null; then
    source=$checkout
  else
    source="$work/upstream"
    git init -q "$source"
    git -C "$source" fetch --no-tags --depth=1 "${SLACK_EMULATOR_REPO:-https://github.com/jctanner/slack-emulator.git}" "$pin"
  fi
  mkdir "$work/src"
  git -C "$source" archive "$pin" | tar -xf - -C "$work/src"
  for patch in "${patches[@]}"; do git -C "$work/src" apply "$patch"; done

  if command -v podman >/dev/null; then engine=podman
  elif command -v docker >/dev/null; then engine=docker
  else echo 'Building Slack requires Podman or Docker' >&2; exit 1; fi
  # The upstream Containerfile builds the UI and embeds it in the Rust server.
  # Build serially and bound Rust compilation on the shared Breadboard host.
  sed -i '/^RUN cargo build /s/^RUN /RUN CARGO_BUILD_JOBS=2 /' "$work/src/Containerfile"
  "$engine" build -t "$image" --label "org.opencontainers.image.revision=$pin" -f "$work/src/Containerfile" "$work/src"
  "$engine" save "$image" | "${ctr[@]}" images import -
  "${ctr[@]}" images ls -q | grep -Fx "$image"
fi
[[ $mode != --build ]] || exit 0

context=$(kubectl config current-context)
python3 "$dir/provision.py" "$context" workspace --owner-email "${BREADBOARD_SLACK_ADMIN_EMAIL:-admin@$domain}"
before=$(kubectl -n ai-pipeline get deploy slack-emulator --ignore-not-found -o 'jsonpath={.spec.template.spec.containers[?(@.name=="emulator")].image}')
render | kubectl -n ai-pipeline apply -f -
if [[ $mode == --rebuild && $before == "$image" ]]; then
  kubectl -n ai-pipeline rollout restart deploy/slack-emulator
fi
kubectl -n ai-pipeline rollout status deploy/slack-emulator --timeout=120s
echo "Slack emulator: https://slack.$domain/"
