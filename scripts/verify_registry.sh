#!/usr/bin/env bash
set -euo pipefail
umask 077
release=$(realpath "${1:?release directory}")
manifest="$release/release-manifest.json"
version=$(jq -er .version "$manifest")
instance=$(mktemp -d)
project="banira-registry-${GITHUB_RUN_ID:-$$}"
mkdir "$instance/config"
export DOCKER_CONFIG="$instance/docker-anonymous"
mkdir "$DOCKER_CONFIG"
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
app=banira-registry.test
resources=banira-res-registry.test
printf '127.0.0.1 %s %s\n' "$app" "$resources" | sudo tee -a /etc/hosts >/dev/null
(cd "$release" && sha256sum -c banira-linux-amd64.sha256)
chmod 755 "$release/banira-linux-amd64"
cli=("$release/banira-linux-amd64" --root "$instance")
cleanup() {
  status=$?
  if (( status )); then "${cli[@]}" logs || true; fi
  if [[ -d "$instance/current" ]]; then
    image=$(jq -er '.images.repository + "@" + .images.base.digest' "$manifest")
    BANIRA_IMAGE="$image" docker compose \
      -f "$instance/current/deploy/compose.yaml" -f "$instance/current/deploy/compose.image.yaml" \
      --env-file "$instance/config/.env" --project-name "$project" down --volumes
  fi
}
trap cleanup EXIT
"${cli[@]}" install --app-host "$app" --resource-host "$resources" --project "$project" \
  --tls-mode internal --manifest "$manifest" --archive "$release/banira-$version.tar.gz" | jq -e --arg version "$version" \
    '.runningVersion == $version and .mode == "image" and (.services | length == 4)'
"${cli[@]}" doctor --json | jq -e '.ok and .checks.tls.ok and .checks.worker.ok'
"${cli[@]}" status --json | jq -e --arg digest "$(jq -er .images.base.digest "$manifest")" \
  '.digest == $digest and all(.services[]; .State == "running")'
