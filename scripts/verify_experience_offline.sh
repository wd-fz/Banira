#!/usr/bin/env bash
set -euo pipefail
umask 077
native=$(realpath "${1:?native CLI}")
database=${2:-sqlite}
arch=${3:-amd64}
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
root="$work/instance"
project="banira-offline-${GITHUB_RUN_ID:-$$}-$database"
namespace=banira-offline
app=banira-offline.test
resource=resource-offline.test
export OFFLINE_TEST_DOCKER
OFFLINE_TEST_DOCKER=$(command -v docker)
cleanup() {
  local result=$?
  set +e
  if (( result )); then "$native" --root "$root" logs || true; fi
  for type in container network volume; do
    ids=$(docker "$type" ls -q -a --filter "label=com.docker.compose.project=$project" 2>/dev/null || \
      docker "$type" ls -q --filter "label=com.docker.compose.project=$project")
    if [[ -n $ids ]]; then
      if [[ $type == container ]]; then docker rm -f $ids; else docker "$type" rm $ids; fi
    fi
  done
  docker rm -fv "$project-postgres" 2>/dev/null
  sudo ip netns del "$namespace" 2>/dev/null
  sudo ip link del banira-host 2>/dev/null
  rm -rf "$work"
  exit "$result"
}
trap cleanup EXIT
pg=()
install_pg=()
if [[ $database == postgresql ]]; then
  pg=(--pg-major 18)
  gateway=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
  docker run -d --name "$project-postgres" -p "$gateway::5432" -e POSTGRES_DB=banira \
    -e POSTGRES_USER=banira -e POSTGRES_PASSWORD=banira-offline-ci postgres:18
  for attempt in {1..30}; do
    if docker exec "$project-postgres" pg_isready -U banira; then break; fi
    sleep 1
  done
  address=$(docker port "$project-postgres" 5432)
  printf 'BANIRA_DATABASE_URL=postgresql://banira:banira-offline-ci@%s/banira\n' "$address" > "$work/pg.env"
  install_pg=(--pg-major 18 --env-file "$work/pg.env")
  docker exec "$project-postgres" createdb -U banira rehearsal
  printf 'postgresql://banira:banira-offline-ci@%s/rehearsal\n' "$address" > "$work/target.url"
fi
"$native" --root "$root" bundle create --version v0.3.0 --arch "$arch" \
  --compatibility-cli "$native" "${pg[@]}" --output "$work/offline"
mkdir -p "$root/config" "$work/tests"
sed '/^{\$BANIRA_.*HOST} {/a\    tls internal' "$repo/deploy/compose.Caddyfile" > "$root/config/compose.Caddyfile"
cat > "$work/tests/docker" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
for operation in "$@"; do
  if [[ $operation == pull || $operation == build || $operation == buildx ]]; then
    echo "Network/build operation inside the offline test" >&2
    exit 87
  fi
done
if [[ $1 == load ]]; then
  exec "$OFFLINE_TEST_DOCKER" "$@" >>"${0%/*}/load-results" 2>&1
fi
exec "$OFFLINE_TEST_DOCKER" "$@"
SH
chmod 700 "$work/tests/docker"
sudo ip netns add "$namespace"
sudo ip link add banira-host type veth peer name banira-client
sudo ip link set banira-client netns "$namespace"
sudo ip addr add 10.243.165.1/30 dev banira-host
sudo ip link set banira-host up
sudo ip netns exec "$namespace" ip addr add 10.243.165.2/30 dev banira-client
sudo ip netns exec "$namespace" ip link set banira-client up
sudo ip netns exec "$namespace" ip link set lo up
printf '10.243.165.1 %s %s\n' "$app" "$resource" | sudo tee -a /etc/hosts >/dev/null
offline=(sudo ip netns exec "$namespace" runuser -u "$(id -un)" -- env "PATH=$work/tests:$PATH" "OFFLINE_TEST_DOCKER=$OFFLINE_TEST_DOCKER"
  HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= http_proxy= https_proxy= all_proxy= DOCKER_HOST=unix:///var/run/docker.sock)
if "${offline[@]}" curl --max-time 2 -fsS https://api.github.com/ -o /dev/null; then exit 1; fi
cli=("${offline[@]}" "$native" --root "$root")
if "${cli[@]}" install --version v0.3.0 --offline --app-host "$app" --resource-host "$resource" \
  --project "$project" "${install_pg[@]}"; then exit 1; fi
test ! -f "$root/config/instance.json"
"${cli[@]}" bundle verify "$work/offline" | jq -e .verified
cp "$work/offline/bundle.json" "$work/bundle.json"
jq 'if .arch == "amd64" then .arch="arm64" else .arch="amd64" end' "$work/bundle.json" > "$work/offline/bundle.json"
if "${cli[@]}" bundle verify "$work/offline" > "$work/wrong-arch"; then exit 1; fi
jq -e '.errorCode=="WRONG_ARCHITECTURE"' "$work/wrong-arch"
mv "$work/bundle.json" "$work/offline/bundle.json"
if "${cli[@]}" --require-attestation bundle verify "$work/offline"; then exit 1; fi
printf 'modified' >> "$work/offline/README.txt"
if "${cli[@]}" bundle verify "$work/offline"; then exit 1; fi
truncate -s -8 "$work/offline/README.txt"
if ! "${cli[@]}" bundle import "$work/offline" | tee "$work/import.json" | jq -e .verified; then
  cat "$work/import.json"
  if [[ -f $work/tests/load-results ]]; then cat "$work/tests/load-results"; fi
  exit 1
fi
if ! "${cli[@]}" install --version v0.3.0 --offline --app-host "$app" --resource-host "$resource" \
  --project "$project" "${install_pg[@]}" | tee "$work/install.json" |
  jq -e '.runningVersion=="v0.3.0" and .digest==.runningDigest'; then
  cat "$work/install.json"
  exit 1
fi
service() { docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$1"; }
for attempt in {1..20}; do
  if docker cp "$(service caddy):/data/caddy/pki/authorities/local/root.crt" "$root/config/ca.pem" 2>/dev/null; then break; fi
  sleep 1
done
docker exec -i "$(service app)" python - seed-program < "$repo/scripts/lifecycle_fixture.py" > "$work/graded.json"
jq -e '.fixture.submissions[0][3]==300' "$work/graded.json"
"${cli[@]}" doctor | jq -e .ok
saved=$("${cli[@]}" backup --json | jq -er .id)
if [[ $database == postgresql ]]; then
  trial=(--postgres-target "$work/target.url")
else
  trial=()
fi
"${cli[@]}" rollback --backup "$saved" "${trial[@]}" --apply --yes | jq -e '.phase=="SUCCEEDED" and .applied'
docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$work/restored.json"
cmp "$work/graded.json" "$work/restored.json"
docker exec "$(service caddy)" cat /data/caddy/pki/authorities/local/root.crt | cmp "$root/config/ca.pem" -
echo "Disconnected $arch/$database installation, submission grading and separate rollback passed"
