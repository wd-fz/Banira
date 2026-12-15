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
resource="resource-offline.test"
baseline=${BANIRA_OFFLINE_BASELINE:-v0.3.0}
case "$baseline" in v0.3.0|v0.4.0|v0.5.0) ;; *) exit 2 ;; esac
ops_checks=${BANIRA_CI_OPERATIONS:-0}
ops_host=operations-offline.test
ops_project=
export OFFLINE_TEST_DOCKER
OFFLINE_TEST_DOCKER=$(command -v docker)
cleanup() {
  local result=$?
  set +e
  if (( result )); then
    "$native" --root "$root" logs || true
    docker ps -aq --filter "label=com.docker.compose.project=$project" |
      xargs -r docker inspect --format '{{.Name}} {{.State.Status}} {{.State.Error}}'
  fi
  if [[ -n ${BANIRA_PREBUILT:-} ]]; then
    chmod -R u+w "$work/read only media" 2>/dev/null
    docker ps -aq --filter "label=com.docker.compose.project=$project-delta" | xargs -r docker rm -f
    docker volume ls -q --filter "label=com.docker.compose.project=$project-delta" | xargs -r docker volume rm
    docker network ls -q --filter "label=com.docker.compose.project=$project-delta" | xargs -r docker network rm
    docker ps -aq --filter "label=com.docker.compose.project=$project-fresh" | xargs -r docker rm -f
    docker volume ls -q --filter "label=com.docker.compose.project=$project-fresh" | xargs -r docker volume rm
    docker network ls -q --filter "label=com.docker.compose.project=$project-fresh" | xargs -r docker network rm
  fi
  for type in container network volume; do
    ids=$(docker "$type" ls -q -a --filter "label=com.docker.compose.project=$project" 2>/dev/null || \
      docker "$type" ls -q --filter "label=com.docker.compose.project=$project")
    if [[ -n $ids ]]; then
      if [[ $type == container ]]; then xargs -r docker rm -f <<< "$ids"; else xargs -r docker "$type" rm <<< "$ids"; fi
    fi
  done
  if [[ -n $ops_project ]]; then
    docker ps -aq --filter "label=com.docker.compose.project=$ops_project" | xargs -r docker rm -f
    docker volume ls -q --filter "label=com.docker.compose.project=$ops_project" | xargs -r docker volume rm
    docker network ls -q --filter "label=com.docker.compose.project=$ops_project" | xargs -r docker network rm
    docker network rm "$ops_project-business" 2>/dev/null
  fi
  docker rm -fv "$project-postgres" 2>/dev/null
  if mountpoint -q "$work/small"; then sudo umount "$work/small"; fi
  sudo ip netns del "$namespace" 2>/dev/null
  sudo ip link del banira-host 2>/dev/null
  rm -rf "$work"
  exit "$result"
}
trap cleanup EXIT
pg=()
install_pg=()
variant=base
if [[ $database == postgresql ]]; then
  variant=pg18
  pg=(--pg-major 18)
  gateway=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
  docker run -d --user postgres --cap-drop=ALL --security-opt=no-new-privileges --name "$project-postgres" -p "$gateway::5432" -e POSTGRES_DB=banira \
    -e POSTGRES_USER=banira -e POSTGRES_PASSWORD=banira-offline-ci postgres:18-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58
  # The image's initialization server only listens on the Unix socket.
  for attempt in {1..30}; do
    if docker exec "$project-postgres" pg_isready -h 127.0.0.1 -U banira -d banira; then break; fi
    sleep 1
  done
  docker exec "$project-postgres" pg_isready -h 127.0.0.1 -U banira -d banira
  address=$(docker port "$project-postgres" 5432)
  printf 'BANIRA_DATABASE_URL=postgresql://banira:banira-offline-ci@%s/banira\n' "$address" > "$work/pg.env"
  install_pg=(--pg-major 18 --env-file "$work/pg.env")
  docker exec "$project-postgres" createdb -U banira rehearsal
  docker exec "$project-postgres" createdb -U banira crash_recovery
  printf 'postgresql://banira:banira-offline-ci@%s/rehearsal\n' "$address" > "$work/target.url"
  printf 'postgresql://banira:banira-offline-ci@%s/crash_recovery\n' "$address" > "$work/crash.url"
fi
compatibility=()
if [[ $baseline == v0.3.0 ]]; then
  # This historical release predates the authenticated native CLI assets.
  compatibility=(--compatibility-cli "$native")
fi
for attempt in 1 2 3 4; do
  if "$native" --root "$root" bundle create --version "$baseline" --arch "$arch" \
    "${compatibility[@]}" "${pg[@]}" --output "$work/offline" > "$work/bundle-preparation.json"; then
    cat "$work/bundle-preparation.json"
    break
  fi
  cat "$work/bundle-preparation.json"
  if (( attempt == 4 )) || ! jq -e '.errorCode == "NETWORK_ACCESS_DENIED" or .errorCode == "NETWORK_TIMEOUT" or .errorCode == "NETWORK_RATE_LIMITED" or .errorCode == "UNTRUSTED_REGISTRY_REDIRECT"' "$work/bundle-preparation.json"; then
    exit 1
  fi
  sleep "$((attempt * 8))"
done
if [[ -n ${BANIRA_PREBUILT:-} ]]; then
  case "$arch" in
    amd64) prior_sha=01d1c986403018076b6fbf3c7e9bd91f7bf274ebe5938e9eb682483962619bd0 ;;
    arm64) prior_sha=a7b16194e714642c197a4dcb4f99c67fee419db96e1d5e58c72e16aaeaf162c4 ;;
    *) exit 1 ;;
  esac
  curl -fsSL --retry 3 --proto '=https' "https://github.com/wd-fz/Banira/releases/download/v0.5.1/banira-linux-$arch" -o "$work/prior"
  echo "$prior_sha  $work/prior" | sha256sum -c -
  suffix=
  if [[ $variant == pg18 ]]; then suffix=-pg18; fi
  prior_pkg="banira-offline-v0.5.1$suffix-$arch.tar.gz"
  awk -v name="$prior_pkg" '$2==name' "$repo/deploy/rust/tests/fixtures/v0.5.1-offline.sha256" > "$work/$prior_pkg.sha256"
  curl --retry 3 -fsSL --proto '=https' "https://github.com/wd-fz/Banira/releases/download/v0.5.1/$prior_pkg" -o "$work/$prior_pkg"
  (cd "$work" && sha256sum -c "$prior_pkg.sha256")
fi
next_version=
candidate="$work/candidate"
package="$work/read only media"
if [[ -n ${BANIRA_CI_RELEASE:-} ]]; then
  next_version=$(jq -er .version "$BANIRA_CI_RELEASE/release-manifest.json")
  python3 "$repo/scripts/bundle_ci_candidate.py" assemble "$BANIRA_CI_RELEASE" "${BANIRA_CI_INDEXES:?OCI descriptors}" \
    "${BANIRA_CI_OCI:?native OCI archive}" "$native" "$candidate" --arch "$arch" --variant "$variant" \
    --managed-proxy "${BANIRA_CI_PROXY:?verified proxy export}"
fi
if [[ -n $next_version || -n ${BANIRA_PREBUILT:-} ]]; then
  mkdir "$work/proof-tools"
  ln -s "$(command -v gh)" "$work/proof-tools/gh"
  gh attestation trusted-root > "$work/trusted-root.jsonl"
fi
mkdir -p "$root/config" "$work/tests"
mkdir "$work/small"
sudo mount -t tmpfs -o "size=32m,uid=$(id -u),gid=$(id -g),mode=0700" tmpfs "$work/small"
cat > "$work/tests/docker" <<'SH'
#!/bin/bash
set -euo pipefail
for operation in "$@"; do
  if [[ $operation == pull || $operation == build || $operation == buildx ]]; then
    echo "Network/build operation inside the offline test" >&2
    exit 87
  fi
done
if [[ -f ${0%/*}/interrupt ]]; then
  read -r phase < "${0%/*}/interrupt"
  case "$phase:$*" in
    maintenance:*' stop --timeout 70 app'|migration:*' up -d --no-build --pull never --wait --wait-timeout 180')
      kill -KILL "$PPID"
      exit 137
      ;;
  esac
fi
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
printf '10.243.165.1 %s %s %s\n' "$app" "$resource" "$ops_host" | sudo tee -a /etc/hosts >/dev/null
offline=(sudo ip netns exec "$namespace" runuser -u "$(id -un)" -- env "PATH=$work/tests:$PATH" "OFFLINE_TEST_DOCKER=$OFFLINE_TEST_DOCKER"
  GH_NO_UPDATE_NOTIFIER=1 HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= http_proxy= https_proxy= all_proxy= DOCKER_HOST=unix:///var/run/docker.sock)
if "${offline[@]}" curl --max-time 2 -fsS https://api.github.com/ -o /dev/null; then exit 1; fi
cli=("${offline[@]}" /usr/bin/env "PATH=$work/tests" "XDG_CONFIG_HOME=$work/xdg" "$native" --root "$root")
"${offline[@]}" /usr/bin/env "PATH=$work/tests" /bin/bash -c '! command -v python && ! command -v python3 && ! command -v node'
if [[ -n ${BANIRA_PREBUILT:-} ]]; then
  # A request to the namespace's resolver must be observable even when it fails.
  for transport in udp tcp; do
    sudo ip netns exec "$namespace" iptables -I OUTPUT -p "$transport" --dport 53 -j REJECT
  done
  "${offline[@]}" python3 "$repo/scripts/measure_offline.py" "$native" "$BANIRA_PREBUILT" "$package" "$repo/offline-measurements.json" \
    --transport-dir "$repo/dist-transports"
  cmp "$native" "$package/managed/banira-linux-$arch"
  next_version=$(jq -er .version "$package/offline-manifest.json")
  candidate="$package/managed"
  installer=("${offline[@]}" bash "$package/install.sh")
  credentials=()
  if [[ -f $candidate/release-provenance.jsonl ]]; then
    credentials=(--require-attestation --trusted-root "$work/trusted-root.jsonl")
  fi
  fresh="$work/fresh"
  new=("$app" "$resource" --directory "$fresh" --project "$project-fresh" --http-port 18074 --https-port 18475 "${credentials[@]}")
  if [[ $database == postgresql ]]; then
    docker exec "$project-postgres" createdb -U banira portable
    printf 'BANIRA_DATABASE_URL=postgresql://banira:banira-offline-ci@%s/portable\n' "$address" > "$work/fresh.env"
    new+=(--env-file "$work/fresh.env")
  fi
  test -z "$(sudo ip netns exec "$namespace" ip route show default)"
  "${offline[@]}" bash "$repo/scripts/verify_prebuilt_inputs.sh" "$native" "$package" "$work" \
    --app-host "$app" --resource-host "$resource" "${install_pg[@]}"
  chmod -R a-w "$package"
  "${offline[@]}" python3 "$repo/scripts/verify_install_tui.py" --prebuilt "$package" "$fresh" "$app" "$resource" "$variant"
  "${installer[@]}" "${new[@]}" --dry-run | jq -e '.tlsMode=="internal" and .imageMode=="offline"'
  test ! -e "$fresh"
  if ! "${installer[@]}" "${new[@]}" --yes | tee "$work/fresh.json" |
      jq -e --arg expected "$next_version" '.runningVersion==$expected and .digest==.runningDigest and (.tls.sha256|length==64)'; then
    cat "$work/fresh.json"
    docker ps -aq --filter "label=com.docker.compose.project=$project-fresh" |
      xargs -r docker inspect --format '{{.Name}} {{.State.Status}} {{.State.Error}}'
    exit 1
  fi
  "${offline[@]}" "$fresh/bin/banira" doctor | jq -e '.ok and .checks.tls.ok and .checks.worker.ok'
  if "${offline[@]}" curl --max-time 3 -fsS "https://$app:18475/api/v1/health" >/dev/null; then exit 1; fi
  "${offline[@]}" curl --max-time 10 --cacert "$fresh/config/ca.pem" -fsS "https://$app:18475/api/v1/health" -o /dev/null
  docker exec -i "$(docker ps -q --filter "label=com.docker.compose.project=$project-fresh" --filter label=com.docker.compose.service=app)" \
    python - seed-program < "$repo/scripts/lifecycle_fixture.py" | jq -e '.fixture.submissions[0][3]==300'
  if "${installer[@]}" "${new[@]}" --yes > "$work/reinstall.json"; then exit 1; fi
  jq -e '.errorCode=="INSTANCE_EXISTS"' "$work/reinstall.json"
  "${installer[@]}" --directory "$fresh" --import-only --ingress-mode dns "${credentials[@]}" | jq -e '.verified and .ingressMode=="dns"'
  "${installer[@]}" --directory "$fresh" --import-only "${credentials[@]}" | jq -e '.verified'
  sudo ip netns exec "$namespace" iptables -nvxL OUTPUT | \
    awk '/dpt:53/ {n++; packets+=$1} END {exit n!=2 || packets!=0}'
  test -z "$(sudo ip netns exec "$namespace" ip route show default)"
  docker cp "$(docker ps -q --filter "label=com.docker.compose.project=$project-fresh" --filter label=com.docker.compose.service=caddy)":/usr/bin/caddy "$work/caddy"
  docker ps -aq --filter "label=com.docker.compose.project=$project-fresh" | xargs -r docker rm -f
  # Independent v0.5.1 business instance; do not replace the v0.5.0 history lane below.
  delta_root="$work/delta-instance"
  delta_cli=("${offline[@]}" "$native" --root "$delta_root")
  base_dir="$work/verified-base"
  "${delta_cli[@]}" offline unpack "$work/$prior_pkg" --checksum "$work/$prior_pkg.sha256" --output "$base_dir" | jq -e '.verified'
  "${delta_cli[@]}" offline compact "$package" --base "$base_dir" --output "$repo/dist-transports" > "$work/delta.json"
  jq -e --slurpfile full "$repo/offline-measurements.json" '.reusedBlobs>0 and .base.version=="v0.5.1" and .size<$full[0].v2.size' "$work/delta.json"
  delta="$repo/dist-transports/$(jq -er .name "$work/delta.json")"
  delta_args=(offline apply-delta "$delta" --base "$base_dir" --checksum "$delta.sha256")
  delta_pg=()
  delta_recovery=()
  if [[ $database == postgresql ]]; then
    docker exec "$project-postgres" createdb -U banira delta
    docker exec "$project-postgres" createdb -U banira delta_restore
    printf 'BANIRA_DATABASE_URL=postgresql://banira:banira-offline-ci@%s/delta\n' "$address" > "$work/delta.env"
    printf 'postgresql://banira:banira-offline-ci@%s/delta_restore\n' "$address" > "$work/delta.url"
    delta_pg=(--env-file "$work/delta.env")
    delta_recovery=(--postgres-target "$work/delta.url")
  fi
  "${delta_cli[@]}" offline install "$base_dir" --app-host "$app" --resource-host "$resource" --project "$project-delta" \
    --tls-mode internal --https-port 18479 --disable-http "${delta_pg[@]}" --yes | jq -e '.runningVersion=="v0.5.1"'
  delta_app() { docker ps -q --filter "label=com.docker.compose.project=$project-delta" --filter label=com.docker.compose.service=app; }
  docker exec -i "$(delta_app)" python - seed-program < "$repo/scripts/lifecycle_fixture.py" | jq -e '.fixture.submissions[0][3]==300'
  docker exec -i "$(delta_app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$work/delta-data"
  # Remove an actual base layer and prove no cutover, stop or replacement occurs.
  layer="$base_dir/managed/application/blobs/sha256/$(jq -er '.layers[0].digest|sub("^sha256:";"")' "$base_dir/managed/application/platform.json")"
  prior_app=$(delta_app)
  mv "$layer" "$work/absent"
  if "${delta_cli[@]}" "${delta_args[@]}" --yes > "$work/incomplete.json"; then exit 1; fi
  jq -e '.errorCode=="OFFLINE_FILE_MISSING"' "$work/incomplete.json"
  test "$prior_app" = "$(delta_app)"
  test ! -e "$delta_root/config/maintenance/enabled"
  mv "$work/absent" "$layer"
  "${delta_cli[@]}" "${delta_args[@]}" --dry-run | jq -e '.phase=="PREFLIGHT"'
  "${delta_cli[@]}" "${delta_args[@]}" --yes > "$work/delta-update.json"
  jq -e '.phase=="SUCCEEDED" and .writesOpened' "$work/delta-update.json"
  "${delta_cli[@]}" doctor --network-policy offline | jq -e .ok
  docker exec -i "$(delta_app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" | cmp "$work/delta-data" -
  "${delta_cli[@]}" rollback --backup "$(jq -er .backupId "$work/delta-update.json")" "${delta_recovery[@]}" --apply --yes | jq -e '.applied'
  "${delta_cli[@]}" status | jq -e '.runningVersion=="v0.5.1"'
  docker exec -i "$(delta_app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" | cmp "$work/delta-data" -
  docker ps -aq --filter "label=com.docker.compose.project=$project-delta" | xargs -r docker rm -f
  jq --slurpfile delta "$work/delta.json" '.delta=$delta[0]' "$repo/offline-measurements.json" > "$work/full-report"
  mv "$work/full-report" "$repo/offline-measurements.json"
  sudo ip netns exec "$namespace" iptables -nvxL OUTPUT | \
    awk '/dpt:53/ {n++; packets+=$1} END {exit n!=2 || packets!=0}'
  BANIRA_INGRESS_TEST_OFFLINE=1 BANIRA_INGRESS_TEST_DATABASE="$database" CADDY_EXECUTABLE="$work/caddy" \
    BANIRA_INGRESS_EXTERNAL_PUBLIC_PORT=18478 BANIRA_INGRESS_EXTERNAL_APP_PORT=18540 BANIRA_INGRESS_EXTERNAL_RESOURCE_PORT=18541 \
    bash "$repo/scripts/verify_ingress_external.sh" "$native" "$package/external"
fi
if "${cli[@]}" bundle create --version "$baseline" --arch "$arch" --output "$work/small/bundle" > "$work/small-result.json"; then exit 1; fi
jq -e '.errorCode=="DISK_SPACE"' "$work/small-result.json"
sudo umount "$work/small"
if "${cli[@]}" install --version "$baseline" --offline --app-host "$app" --resource-host "$resource" \
  --project "$project" --tls-mode internal "${install_pg[@]}"; then exit 1; fi
test ! -f "$root/config/instance.json"
"${cli[@]}" bundle verify "$work/offline" | jq -e .verified
cp "$work/offline/files.json" "$work/files.json"
jq 'if .arch == "amd64" then .arch="arm64" else .arch="amd64" end' "$work/files.json" > "$work/offline/files.json"
if "${cli[@]}" bundle verify "$work/offline" > "$work/wrong-arch"; then exit 1; fi
jq -e '.errorCode=="WRONG_ARCHITECTURE"' "$work/wrong-arch"
mv "$work/files.json" "$work/offline/files.json"
if "${cli[@]}" --require-attestation bundle verify "$work/offline"; then exit 1; fi
printf 'modified' >> "$work/offline/README.txt"
if "${cli[@]}" bundle verify "$work/offline"; then exit 1; fi
truncate -s -8 "$work/offline/README.txt"
if ! "${cli[@]}" bundle import "$work/offline" | tee "$work/import.json" | jq -e .verified; then
  cat "$work/import.json"
  if [[ -f $work/tests/load-results ]]; then cat "$work/tests/load-results"; fi
  exit 1
fi
if [[ -n $next_version ]]; then
  proof_cli=("${offline[@]}" /usr/bin/env "PATH=$work/proof-tools:$work/tests" "$native" --root "$root" --require-attestation)
  if [[ $baseline != v0.3.0 ]]; then
    "${proof_cli[@]}" bundle verify "$work/offline" --trusted-root "$work/trusted-root.jsonl" | jq -e .verified
  fi
  proof=(--offline --archive "$work/offline/banira-$baseline.tar.gz" --proof "$work/offline/release-provenance.jsonl"
    --trusted-root "$work/trusted-root.jsonl" "${pg[@]}")
  "${proof_cli[@]}" prefetch --manifest "$work/offline/release-manifest.json" "${proof[@]}" | jq -e .prefetched
  cp "$work/offline/release-manifest.json" "$work/changed-manifest.json"
  printf '\n' >> "$work/changed-manifest.json"
  if "${proof_cli[@]}" prefetch --manifest "$work/changed-manifest.json" "${proof[@]}" > "$work/rejected-proof.json"; then exit 1; fi
  jq -e '.errorCode=="ATTESTATION_INVALID"' "$work/rejected-proof.json"
fi
install=(install --version "$baseline" --offline --app-host "$app" --resource-host "$resource"
  --project "$project" --tls-mode internal --https-port 18474 --disable-http "${install_pg[@]}")
image=$(jq -er '.application.imageId|sub("^sha256:";"banira-offline:")' "$work/import.json")
docker image rm "$image"
if "${cli[@]}" "${install[@]}" > "$work/missing-image.json"; then exit 1; fi
jq -e '.errorCode=="OFFLINE_IMAGE_MISSING"' "$work/missing-image.json"
test ! -f "$root/config/instance.json"
"${cli[@]}" bundle import "$work/offline" | jq -e .verified
if ! "${cli[@]}" "${install[@]}" | tee "$work/install.json" |
  jq -e --arg expected "$baseline" '.runningVersion==$expected and .digest!=null and .digest==.runningDigest and (.tls.sha256|length==64)'; then
  cat "$work/install.json"
  exit 1
fi
service() { docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$1"; }
test -s "$root/config/ca.pem"
# Compare only the immutable keys, excluding the DB URL changed by an isolated restore.
fingerprint() {
  grep -E '^BANIRA_(SECRET_KEY|RESOURCE_KEY)=' "$root/config/.env" | sort | sha256sum
}
fingerprint > "$work/keys"
docker exec -i "$(service app)" python - seed-program < "$repo/scripts/lifecycle_fixture.py" > "$work/graded.json"
jq -e '.fixture.submissions[0][3]==300' "$work/graded.json"
"${cli[@]}" doctor | jq -e .ok
saved=$("${cli[@]}" backup --json | jq -er .id)
# Verify the historical container archive and its encrypted copy. The host
# management commands retain their Python-free PATH throughout this rehearsal.
openssl rand 32 > "$work/backup.key"
chmod 600 "$work/backup.key"
copy_args=(--key-file "$work/backup.key" --json)
"${cli[@]}" backup-copy --input "$root/backups/$saved.zip" --output "$work/fixture.bkp" "${copy_args[@]}" | jq -e .encrypted
"${cli[@]}" backup-copy --decrypt --input "$work/fixture.bkp" --output "$work/reopened.zip" "${copy_args[@]}" | jq -e .ok
cmp "$root/backups/$saved.zip" "$work/reopened.zip"
if "${cli[@]}" backup-copy --decrypt --input "$work/fixture.bkp" --output "$work/reopened.zip" "${copy_args[@]}" >/dev/null; then
  echo 'Backup export overwrote existing file' >&2
  exit 1
fi
if [[ -n $next_version ]]; then
  "${cli[@]}" bundle verify "$candidate" | jq -e --arg version "$next_version" '.verified and .version==$version'
  import_start=$EPOCHREALTIME
  "${cli[@]}" bundle import "$candidate" | jq -e .verified
  if [[ -n ${BANIRA_PREBUILT:-} ]]; then
    jq --argjson start "$import_start" --argjson stop "$EPOCHREALTIME" '.importSeconds=($stop-$start)' \
      "$repo/offline-measurements.json" > "$work/measured.json"
    mv "$work/measured.json" "$repo/offline-measurements.json"
  fi
  mv "$root/config/ca.pem" "$work/initial-ca.pem"
  if "${cli[@]}" update --offline --version "$next_version" --yes > "$work/rejected-tls.json"; then exit 1; fi
  mv "$work/initial-ca.pem" "$root/config/ca.pem"
  jq -e '.phase=="FAILED_SAFE" and (.writesOpened | not)' "$work/rejected-tls.json"
  test ! -e "$root/config/maintenance/enabled"
  update=("${cli[@]}" update --offline --version "$next_version")
  if [[ -n ${BANIRA_PREBUILT:-} ]]; then
    update=("${installer[@]}" --directory "$root" --upgrade "${credentials[@]}")
  fi
  "${update[@]}" --dry-run | jq -e '.phase=="PREFLIGHT"'
  interrupted_update=("${cli[@]}" update --offline --version "$next_version")
  if [[ -n ${BANIRA_PREBUILT:-} ]]; then
    # Use a real older installed CLI with the frozen, native release sidecars.
    install -m 0700 "$work/prior" "$root/bin/banira"
    interrupted_update+=(--all --manifest "$repo/release/release-manifest.json" --archive "$candidate/banira-$next_version.tar.gz")
    "${interrupted_update[@]}" --dry-run | jq -e '.phase=="PREFLIGHT" and .cli.current=="v0.5.1" and .cli.available and (.cli.updated|not)'
    cmp "$work/prior" "$root/bin/banira"
  fi
  for phase in maintenance migration; do
    printf '%s\n' "$phase" > "$work/tests/interrupt"
    interrupted=0
    "${interrupted_update[@]}" --yes || interrupted=$?
    if [[ -n ${BANIRA_PREBUILT:-} ]]; then
      cmp "$native" "$root/bin/banira"
      cmp "$work/prior" "$root/bin/previous-cli/banira"
      jq -e '.cliPhase=="VERIFIED" and .cli.candidate==.targetVersion' "$root/state/transaction.json"
    fi
    mv "$work/tests/interrupt" "$work/interrupt-$phase"
    test "$interrupted" = 137
    test -f "$root/config/maintenance/enabled"
    if [[ $phase == maintenance ]]; then
      "${cli[@]}" resume | jq -e '.phase=="FAILED_SAFE"'
      test ! -e "$root/config/maintenance/enabled"
    else
      if "${cli[@]}" resume > "$work/recovery.json"; then exit 1; fi
      jq -e '.phase=="RECOVERY_REQUIRED" and (.writesOpened | not)' "$work/recovery.json"
      crash=()
      if [[ $database == postgresql ]]; then crash=(--postgres-target "$work/crash.url"); fi
      "${cli[@]}" rollback --backup "$(jq -er .backupId "$work/recovery.json")" "${crash[@]}" --apply --yes |
        jq -e '.phase=="SUCCEEDED" and .applied'
    fi
    "${cli[@]}" doctor | jq -e .ok
    docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" | cmp "$work/graded.json" -
  done
  "${update[@]}" --yes | jq -e '.phase=="SUCCEEDED"'
  fingerprint | cmp "$work/keys" -
  "${cli[@]}" status | jq -e --arg version "$next_version" '.runningVersion==$version and .digest!=null and .digest==.runningDigest'
  if [[ -n ${BANIRA_CI_RECEIPT:-} ]]; then
    # Check the live services after the isolated CLI imports the native bundle.
    for role in app worker resources; do
      container=$(service "$role")
      image=$(docker inspect --format '{{.Image}}' "$container")
      docker image inspect "$image" | jq -e --slurpfile proof "$BANIRA_CI_RECEIPT" \
        --arg revision "$GITHUB_SHA" --arg arch "$arch" --arg variant "$variant" '
        ($proof | length) == 1 and length == 1 and
        $proof[0].revision == $revision and $proof[0].arch == $arch and $proof[0].variant == $variant and
        .[0].Architecture == $arch and .[0].Os == "linux" and
        .[0].Config.Labels["org.opencontainers.image.revision"] == $revision and
        .[0].RootFS.Layers == $proof[0].oci.diff_ids'
      docker inspect "$container" | jq -e '.[0].HostConfig | .ReadonlyRootfs and
        (.CapDrop | index("ALL") != null) and (.SecurityOpt | any(startswith("no-new-privileges")))'
    done
  fi
  docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$work/upgraded.json"
  jq -e --arg schema "$(jq -er .schemaRevision "$candidate/release-manifest.json")" '.schema==$schema' "$work/upgraded.json"
  cmp <(jq -Sc .fixture "$work/graded.json") <(jq -Sc .fixture "$work/upgraded.json")
  docker exec "$(service caddy)" cat /data/caddy/pki/authorities/local/root.crt | cmp "$root/config/ca.pem" -
  "${cli[@]}" ingress configure --https-port 18473 --disable-http --yes |
    jq -e '.ok and .ingress.endpoint.httpsPort==18473 and .ingress.endpoint.httpPort==null'
  "${cli[@]}" doctor | jq -e .ok
  if [[ $ops_checks == 1 ]]; then
    # Rust -> Python -> Rust, with a pipe for key material and an anonymous inner archive.
    cat "$work/backup.key" "$work/fixture.bkp" | docker exec -i "$(service app)" python -c '
import sys, tempfile
from banira.backup_crypto import transform

key = sys.stdin.buffer.read(32)
with tempfile.TemporaryFile() as verified:
    transform(sys.stdin.buffer, verified, key, decrypt=True)
    verified.seek(0)
    transform(verified, sys.stdout.buffer, key, decrypt=False)
' > "$work/python.bkp"
    "${cli[@]}" backup-copy --decrypt --input "$work/python.bkp" --output "$work/python.zip" "${copy_args[@]}" | jq -e .ok
    cmp "$work/reopened.zip" "$work/python.zip"
    ops_project="banira-ops-$(jq -er .instanceId "$root/config/instance.json")"
    ops_args=(--root "$root" --work "$work" --hostname "$ops_host" --bind 10.243.165.1 --app-origin "https://$app:18473")
    if [[ $database == postgresql ]]; then
      docker exec "$project-postgres" createdb -U banira ops_rehearsal
      printf 'postgresql://banira:banira-offline-ci@%s/ops_rehearsal\n' "$address" > "$work/ops-target.url"
      ops_args+=(--postgres-trial "$work/ops-target.url")
    fi
    python3 "$repo/scripts/verify_ops_deployment.py" candidate "${ops_args[@]}" -- "${cli[@]}"
  fi
fi
if [[ $database == postgresql ]]; then
  trial=(--postgres-target "$work/target.url")
else
  trial=()
fi
"${cli[@]}" rollback --backup "$saved" "${trial[@]}" --apply --yes | jq -e '.phase=="SUCCEEDED" and .applied'
"${cli[@]}" status | jq -e --arg expected "$baseline" '.runningVersion==$expected and .digest==.runningDigest'
if [[ -n $ops_project ]]; then
  python3 "$repo/scripts/verify_ops_deployment.py" rollback "${ops_args[@]}" -- "${cli[@]}"
fi
docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$work/restored.json"
cmp "$work/graded.json" "$work/restored.json"
docker exec "$(service caddy)" cat /data/caddy/pki/authorities/local/root.crt | cmp "$root/config/ca.pem" -
fingerprint | cmp "$work/keys" -
test -z "$(sudo ip netns exec "$namespace" ip route show default)"
echo "Disconnected $arch/$database installation, grading and rollback passed (${next_version:-historical release})"
