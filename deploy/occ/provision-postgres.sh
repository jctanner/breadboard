#!/usr/bin/env bash
set -euo pipefail
umask 077
context=${1:?usage: provision-postgres.sh KUBECONFIG_CONTEXT}
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
k=(kubectl --context "$context" -n openclaw-system)
host=occ-postgres.openclaw-system.svc.cluster.local
if [[ -z $(kubectl --context "$context" get namespace openclaw-system --ignore-not-found -o name) ]]; then
  kubectl --context "$context" create namespace openclaw-system
fi

exists() {
  [[ -n $("${k[@]}" get secret "$1" --ignore-not-found -o name) ]]
}

if ! exists occ-postgres-roles; then
  for role in postgres app migration; do
    openssl rand -hex 32 | tr -d '\n' > "$work/$role-password"
  done
  "${k[@]}" create secret generic occ-postgres-roles \
    --from-file="$work/postgres-password" --from-file="$work/app-password" \
    --from-file="$work/migration-password"
fi
if ! exists occ-database; then
  for role in app migration; do
    "${k[@]}" get secret occ-postgres-roles -o "jsonpath={.data.$role-password}" |
      base64 --decode > "$work/$role-password"
  done
  for binding in 'app application occ_app' 'migration migration occ_migrator'; do
    read -r role key username <<< "$binding"
    printf 'postgresql://%s:%s@%s:5432/occ?sslmode=verify-full&sslrootcert=/etc/openclaw/database-ca/ca.pem' \
      "$username" "$(cat "$work/$role-password")" "$host" > "$work/$key-url"
  done
  "${k[@]}" create secret generic occ-database \
    --from-file="$work/application-url" --from-file="$work/migration-url"
fi

if ! exists occ-postgres-tls; then
  if exists occ-database-ca; then
    echo 'Existing database CA without its matching leaf; operator recovery is required.' >&2
    exit 1
  fi
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 \
    -keyout "$work/ca.key" -out "$work/ca.pem" -days 365 -subj '/CN=OCC testbox database CA' \
    -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' \
    -addext 'keyUsage=critical,keyCertSign,cRLSign'
  openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
    -keyout "$work/server.key" -out "$work/server.csr" -subj "/CN=$host"
  printf 'subjectAltName=DNS:%s\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n' "$host" > "$work/ext"
  openssl x509 -req -in "$work/server.csr" -CA "$work/ca.pem" -CAkey "$work/ca.key" \
    -CAcreateserial -out "$work/server.crt" -days 90 -sha256 -extfile "$work/ext"
  openssl verify -CAfile "$work/ca.pem" -verify_hostname "$host" "$work/server.crt"
  "${k[@]}" create secret generic occ-postgres-tls \
    --from-file="tls.crt=$work/server.crt" --from-file="tls.key=$work/server.key" \
    --from-file="ca.pem=$work/ca.pem"
fi
if ! exists occ-database-ca; then
  "${k[@]}" get secret occ-postgres-tls -o 'jsonpath={.data.ca\.pem}' |
    base64 --decode > "$work/ca.pem"
  openssl x509 -in "$work/ca.pem" -noout -checkend 0
  "${k[@]}" create secret generic occ-database-ca --from-file="$work/ca.pem"
fi

"${k[@]}" apply --dry-run=server -f "$dir/postgres.yaml"
"${k[@]}" apply -f "$dir/postgres.yaml"
