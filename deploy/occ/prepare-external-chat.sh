#!/usr/bin/env bash
# Produce a patched copy without changing the upstream checkout.
set -euo pipefail
src=${1:?usage: prepare-external-chat.sh PINNED_CHECKOUT NEW_BUILD_DIR}
dst=${2:?usage: prepare-external-chat.sh PINNED_CHECKOUT NEW_BUILD_DIR}
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
pin=$(cat "$dir/upstream-revision")
[[ $(git -C "$src" rev-parse HEAD) == "$pin" ]]
mkdir -- "$dst"
git -C "$src" archive "$pin" | tar -xf - -C "$dst"
(
  cd "$dst"
  shopt -s nullglob
  patches=("$dir"/patches/[0-9]*.patch)
  (("${#patches[@]}" > 0))
  for patch in "${patches[@]}"; do git apply "$patch"; done
)
