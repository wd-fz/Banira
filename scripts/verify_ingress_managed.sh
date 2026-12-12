#!/usr/bin/env bash
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
cli=$(realpath "${1:?current Rust CLI}")
work=$(mktemp -d)
project="banira-ingress-managed-${GITHUB_RUN_ID:-$$}"
database=${BANIRA_INGRESS_TEST_DATABASE:-sqlite}
root="$work/instance"
suffix=${BANIRA_INGRESS_TEST_SUFFIX:-ingress-managed.test}
app="app.$suffix"
resource="resources.$suffix"
host_http=${BANIRA_INGRESS_TEST_HTTP_PORT:-18080}
host_https=${BANIRA_INGRESS_TEST_HTTPS_PORT:-18443}
new_https=$((host_https+1))
origin="https://$app:$host_https"
resources="https://$resource:$host_https"
archive="$work/banira-v0.4.0.tar.gz"
manifest="$repo/deploy/rust/tests/fixtures/v0.4.0-manifest.json"
ca="$root/config/ca.pem"
export NO_PROXY="$app,$resource,127.0.0.1,${NO_PROXY:-}"
instance=("$cli" --root "$root" --json)
nss=
cleanup() {
  local result=$?
  set +e
  if [[ -n $nss ]]; then certutil -D -d "$nss" -n "$project"; fi
  if (( result )); then
    if [[ -s $work/installed.json ]]; then jq 'select(.ok == false)' "$work/installed.json"; fi
    docker ps -a --filter "label=com.docker.compose.project=$project"
    docker ps -aq --filter "label=com.docker.compose.project=$project" |
      xargs -r docker inspect --format '{{.Name}} {{.State.Error}}'
  fi
  docker rm -f "$project-occupied" 2>/dev/null
  docker rm -f "$project-http" 2>/dev/null
  if [[ $database == postgresql ]]; then docker rm -fv "$project-pg" >/dev/null 2>&1; fi
  docker ps -aq --filter "label=com.docker.compose.project=$project" | xargs -r docker rm -f >/dev/null
  docker network ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker network rm >/dev/null
  docker volume ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker volume rm >/dev/null
  rm -rf "$work"
  exit "$result"
}
trap cleanup EXIT
if [[ $suffix != localhost ]]; then
  printf '127.0.0.1 %s %s\n' "$app" "$resource" | sudo tee -a /etc/hosts >/dev/null
fi
if [[ -n ${BANIRA_INGRESS_BASELINE_ASSETS:-} ]]; then
  cp "$BANIRA_INGRESS_BASELINE_ASSETS/${archive##*/}" "$archive"
else
  curl -fsSL --proto '=https' --retry 3 "https://github.com/wd-fz/Banira/releases/download/v0.4.0/${archive##*/}" -o "$archive"
fi
printf '%s  %s\n' "$(jq -er .archive.sha256 "$manifest")" "$archive" | sha256sum --check
install=(install --project "$project" --app-host "$app" --resource-host "$resource" --manifest "$manifest" --archive "$archive")
if [[ $database == postgresql ]]; then
  gateway=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
  docker run -d --user postgres --cap-drop=ALL --security-opt=no-new-privileges --name "$project-pg" -p "$gateway::5432" -e POSTGRES_DB=banira \
    -e POSTGRES_USER=banira -e POSTGRES_PASSWORD=banira-managed-ci postgres:18-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58 >/dev/null
  for attempt in {1..35}; do
    if docker exec "$project-pg" pg_isready -h 127.0.0.1 -U banira -d banira; then break; fi
    sleep 1
  done
  printf 'BANIRA_DATABASE_URL=postgresql://banira:banira-managed-ci@%s/banira\n' \
    "$(docker port "$project-pg" 5432)" > "$work/pg.env"
  install+=(--pg-major 18 --env-file "$work/pg.env")
fi
listeners=(--listen-address 127.0.0.1 --http-port "$host_http" --https-port "$host_https")
service() {
  docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$1"
}
https() {
  curl -fsS --max-time 10 --cacert "$ca" "$@"
}

if "${instance[@]}" "${install[@]}" --tls-mode public --disable-http --dry-run > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "PUBLIC_ACME_PORTS_REQUIRED"' "$work/rejected.json"
if "${instance[@]}" "${install[@]}" --tls-mode internal --disable-http --http-port "$host_http" --dry-run; then exit 1; fi
"${instance[@]}" "${install[@]}" --tls-mode internal "${listeners[@]}" --dry-run |
  jq -e --arg app "$origin" --arg resource "$resources" '.appOrigin == $app and .resourceOrigin == $resource and all(.localPorts[]; . == "available")'
test ! -e "$root"
"${instance[@]}" "${install[@]}" --tls-mode internal "${listeners[@]}" --yes > "$work/installed.json"
jq -e --arg database "$database" '.runningVersion == "v0.4.0" and .runtime.database == $database and (.tls.sha256|length==64)' "$work/installed.json"
"${instance[@]}" doctor | jq -e '.ok and .checks.tls.mode == "internal"'
ca_hash=$(sha256sum "$ca")
caddy=$(service caddy)
test "$(docker port "$caddy" 80/tcp)" = "127.0.0.1:$host_http"
test "$(docker port "$caddy" 443/tcp)" = "127.0.0.1:$host_https"
test -z "$(docker port "$(service app)")"
test -z "$(docker port "$(service resources)")"

curl -fsSI --max-time 10 "http://$app:$host_http/example?q=a" |
  tr -d '\r' | grep -Fxi "location: $origin/example?q=a"
https "$origin/api/v1/health" | jq -e '.status == "ok"'
https "$resources/sdk/banira.js" -o "$work/sdk"
grep -Fq "BANIRA_PARENT_ORIGIN__=\"$origin\"" "$work/sdk"
https -D "$work/policy" "$origin/login" -o /dev/null
grep -Fi "frame-src $resources" "$work/policy"
curl -sS --max-time 10 --cacert "$ca" -X POST -H "Origin: https://$app" "$origin/api/v1/auth/login" |
  jq -e '.error.code == "BAD_ORIGIN"'
docker exec -i "$(service app)" python - seed-program < "$repo/scripts/lifecycle_fixture.py" > "$work/data.json"

if [[ ${BANIRA_INGRESS_BROWSER:-0} == 1 ]]; then
  nss="sql:$HOME/.pki/nssdb"
  mkdir -p "$HOME/.pki/nssdb"
  if [[ ! -f $HOME/.pki/nssdb/cert9.db ]]; then certutil -N --empty-password -d "$nss"; fi
  certutil -A -d "$nss" -n "$project" -t 'C,,' -i "$ca"
  BANIRA_TEST_RELEASE="$(jq -er .runningVersion "$work/installed.json")" \
    BANIRA_TEST_APP_ORIGIN="$origin" BANIRA_TEST_RESOURCE_ORIGIN="$resources" NODE_EXTRA_CA_CERTS="$ca" \
    npm --prefix "$repo/frontend" exec -- playwright test --config "$repo/frontend/playwright.ingress.config.ts"
fi

caddy_image=$(docker inspect --format '{{.Config.Image}}' "$caddy")
docker run --pull never -d --name "$project-occupied" -p "127.0.0.1:$new_https:80" "$caddy_image" >/dev/null
"${instance[@]}" ingress configure --https-port "$new_https" --disable-http --dry-run |
  jq -e --arg port "$new_https" '.dryRun and .originsChanged and .localPorts[$port] == "in-use"'
if "${instance[@]}" ingress configure --https-port "$new_https" --disable-http --yes > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "HTTPS_PORT_IN_USE"' "$work/rejected.json"
docker rm -f "$project-occupied" >/dev/null
"${instance[@]}" ingress configure --listen-address 192.0.2.254 --dry-run |
  jq -e 'all(.localPorts[]; . == "address-not-assigned")'
docker run --pull never -d --name "$project-http" -p "127.0.0.1:80:80" "$caddy_image" >/dev/null
"${instance[@]}" ingress configure --https-port "$new_https" --disable-http --yes |
  jq -e '.ok and .ingress.endpoint.httpPort == null'
test "$(docker inspect -f '{{.State.Running}}' "$project-http")" = true
test "$(docker port "$project-http" 80/tcp)" = "127.0.0.1:80"
docker rm -f "$project-http" >/dev/null
caddy=$(service caddy)
test "$(docker port "$caddy")" = "443/tcp -> 127.0.0.1:$new_https"
docker exec "$caddy" netstat -ltn > "$work/listeners"
awk '$4 ~ /:443$/ {https=1} $4 ~ /:80$/ {http=1} END {exit !(https && !http)}' "$work/listeners"
if curl --max-time 2 -fsS "http://$app:$host_http"; then exit 1; fi
if https "$origin/api/v1/health"; then exit 1; fi
https "https://$app:$new_https/api/v1/health" | jq -e '.status == "ok"'
"${instance[@]}" doctor | jq -e .ok
test "$ca_hash" = "$(sha256sum "$ca")"
test ! -e "$root/state/ingress-change.json"
docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" | cmp "$work/data.json" -

# A conflicting second loopback address only blocks the new wildcard bind.
docker run --pull never -d --name "$project-occupied" -p "127.0.0.2:$new_https:80" "$caddy_image" >/dev/null
if "${instance[@]}" ingress configure --listen-address 0.0.0.0 --yes > "$work/rejected.json"; then exit 1; fi
jq -e '.ok == false and .errorCode != "INGRESS_RECOVERY_REQUIRED"' "$work/rejected.json"
docker rm -f "$project-occupied" >/dev/null
test "$(docker port "$(service caddy)")" = "443/tcp -> 127.0.0.1:$new_https"
test ! -e "$root/state/ingress-change.json"

"${instance[@]}" ingress configure --http-port "$host_http" --yes > "$work/interrupted.json" &
changing=$!
for attempt in {1..600}; do
  if jq -e --argjson port "$host_http" '.endpoint.httpPort == $port' "$root/config/ingress.json" >/dev/null; then break; fi
  kill -0 "$changing"
  sleep .1
done
test -f "$root/state/ingress-change.json"
kill -KILL "$changing"
wait "$changing" 2>/dev/null || true
for attempt in {1..120}; do
  if "${instance[@]}" resume > "$work/resume.json"; then break; fi
  jq -e '.errorCode == "INSTANCE_LOCKED"' "$work/resume.json"
  sleep 1
done
jq -e '.ok and .ingressChange == "restored"' "$work/resume.json"
test ! -e "$root/state/ingress-change.json"
test ! -e "$root/config/maintenance/enabled"
test "$(docker port "$(service caddy)")" = "443/tcp -> 127.0.0.1:$new_https"
"${instance[@]}" doctor | jq -e .ok
docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" | cmp "$work/data.json" -
