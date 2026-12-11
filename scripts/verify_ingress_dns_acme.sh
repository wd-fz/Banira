#!/usr/bin/env bash
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$repo/deploy/caddy-dns"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=Banira-Pebble \
  -addext 'subjectAltName=IP:127.0.0.1' -out "$work/pebble.pem" -keyout "$work/pebble.key" 2>/dev/null
GOBIN="$work" go install github.com/letsencrypt/pebble/v2/cmd/pebble@v2.10.1
PEBBLE_TEST_BINARY="$work/pebble" PEBBLE_TEST_CERT="$work/pebble.pem" PEBBLE_TEST_KEY="$work/pebble.key" \
  go test -mod=readonly -count=1 -timeout 3m -run TestPebbleDNSIssuanceAndRenewal -v
