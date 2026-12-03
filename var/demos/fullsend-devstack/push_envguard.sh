#!/usr/bin/env bash
# Push the envguard project (./envguard) into demos/envguard in the GitHub
# emulator, the ordinary way: clone over HTTPS, copy the sources in, commit,
# push. Prints each git command (without the auth header) and git's own output,
# for the demo's terminal card. Authenticates with the emulator's development
# admin token, read from the live deployment and never printed.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DOMAIN="${BREADBOARD_DOMAIN:-testbox.local}"
WORK="${WORK:-$HOME/.cache/fullsend-demo-video/work}"
REMOTE="https://github.${DOMAIN}/demos/envguard.git"

CA="$WORK/ca.crt"; mkdir -p "$WORK"
kubectl -n ai-pipeline get configmap internal-ca-cert -o jsonpath='{.data.ca\.crt}' > "$CA"
TOKEN="$(kubectl -n ai-pipeline get deploy github-emulator -o jsonpath='{range .spec.template.spec.containers[0].env[*]}{.name}={.value}{"\n"}{end}' | sed -n 's/^GITHUB_EMULATOR_DEFAULT_ADMIN_TOKEN=//p')"
AUTH="Authorization: Basic $(printf 'admin:%s' "$TOKEN" | base64 -w0)"
g() { GIT_SSL_CAINFO="$CA" git -c http.extraHeader="$AUTH" -c user.name="envguard maintainer" -c user.email="maintainer@envguard.example" -c init.defaultBranch=main "$@" 2>&1; }

rm -rf "$WORK/envguard"
echo "\$ git clone $REMOTE"; g clone -q "$REMOTE" "$WORK/envguard"
cd "$WORK/envguard"
echo "\$ cp -r envguard/. . && git add -A"
cp -r "$HERE/envguard/." . ; g add -A
echo "\$ git commit -m 'envguard 0.4.2'"; g commit -q -m "envguard 0.4.2: check .env files against a schema" && git log --oneline -1
echo "\$ git push origin main"; g push origin main
