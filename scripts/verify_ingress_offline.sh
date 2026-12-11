#!/usr/bin/env bash
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
cli=$(realpath "${1:?native Rust CLI}")
arch=${2:?architecture}
variant=${3:?application image variant}
database=sqlite
if [[ $variant == pg18 ]]; then database=postgresql; fi
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
args=("$repo/scripts/bundle_ci_candidate.py" assemble release indexes candidate/oci.tar "$work/unused" "$cli")
python3 "${args[@]}" "$work/external" --arch "$arch" --variant "$variant" --ingress-mode external
python3 "${args[@]}" "$work/dns" --arch "$arch" --variant "$variant" --ingress-mode dns \
  --dns-oci dns-candidate/dns-oci.tar --dns-indexes dns-indexes

mkdir "$work/bin"
export INGRESS_TEST_DOCKER=$(command -v docker)
cat > "$work/bin/docker" <<'DOCKER'
#!/bin/bash
set -euo pipefail
for action in "$@"; do
  case $action in pull|build|buildx) exit 87 ;; esac
done
exec "$INGRESS_TEST_DOCKER" "$@"
DOCKER
chmod 0700 "$work/bin/docker"
isolated=(sudo unshare --net runuser -u "$(id -un)" -- env
  "INGRESS_TEST_DOCKER=$INGRESS_TEST_DOCKER" "PATH=$work/bin" "DOCKER_HOST=unix:///var/run/docker.sock"
  HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= "$cli" --root "$work/dns-target" --json)
if sudo unshare --net curl -fsS --max-time 4 https://api.github.com/ >/dev/null; then exit 1; fi
"${isolated[@]}" bundle verify "$work/dns" |
  jq -e '.verified and .ingressMode == "dns" and (.caddy.platformDigest | startswith("sha256:"))'
"${isolated[@]}" bundle import "$work/dns" |
  jq -e '.verified and .caddy.imageId != null'
version=$(jq -er .version "$work/dns/release-manifest.json")
pg=()
if [[ $variant == pg18 ]]; then pg=(--pg-major 18); fi
"${isolated[@]}" prefetch --offline --version "$version" --ingress-mode dns "${pg[@]}" |
  jq -e '.prefetched'
if "${isolated[@]}" prefetch --offline --version "$version" --ingress-mode external "${pg[@]}" > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "OFFLINE_BUNDLE_REQUIRED"' "$work/rejected.json"

# Change the companion manifest and recompute its inventory entry. Verification must detect the wrong source commit.
companion="$work/dns/ingress-manifest.json"
jq '.sourceCommit = "0000000000000000000000000000000000000000"' "$companion" > "$work/changed"
mv "$work/changed" "$companion"
jq --arg hash "$(sha256sum "$companion" | cut -d' ' -f1)" --argjson bytes "$(stat -c %s "$companion")" \
  '.files["ingress-manifest.json"]={sha256:$hash,size:$bytes}' "$work/dns/files.json" > "$work/new-inventory"
mv "$work/new-inventory" "$work/dns/files.json"
if "${isolated[@]}" bundle verify "$work/dns" > "$work/invalid.json"; then exit 1; fi
jq -e '.errorCode == "INVALID_INGRESS_MANIFEST"' "$work/invalid.json"

BANIRA_INGRESS_TEST_OFFLINE=1 BANIRA_INGRESS_TEST_DATABASE="$database" \
  BANIRA_INGRESS_EXTERNAL_PUBLIC_PORT=18478 BANIRA_INGRESS_EXTERNAL_APP_PORT=18540 BANIRA_INGRESS_EXTERNAL_RESOURCE_PORT=18541 \
  bash "$repo/scripts/verify_ingress_external.sh" "$cli" "$work/external"
