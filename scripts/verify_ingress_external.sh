#!/usr/bin/env bash
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
cli=$(realpath "${1:?current Rust CLI}")
release=$(realpath "${2:?packaged v0.4.1 candidate}")
manifest="$release/release-manifest.json"
version=$(jq -er .version "$manifest")
archive="$release/banira-$version.tar.gz"
work=$(mktemp -d)
project="${BANIRA_INGRESS_EXTERNAL_PROJECT:-banira-ingress-external-${GITHUB_RUN_ID:-$$}}"
root="$work/instance"
suffix=${BANIRA_INGRESS_TEST_SUFFIX:-ingress-external.test}
app="app.$suffix"
resource="resources.$suffix"
unrelated="unrelated.$suffix"
ops_host="operations.$suffix"
ops_project=
public=${BANIRA_INGRESS_EXTERNAL_PUBLIC_PORT:-18468}
app_port=${BANIRA_INGRESS_EXTERNAL_APP_PORT:-18530}
resource_port=${BANIRA_INGRESS_EXTERNAL_RESOURCE_PORT:-18531}
origin="https://$app:$public"
resources="https://$resource:$public"
fixture_caddy=$(awk '$1=="image:" && $2~/^ghcr.io\/wd-fz\/banira:proxy-/ {print $2}' "$repo/deploy/compose.yaml")
[[ $fixture_caddy =~ ^ghcr\.io/wd-fz/banira:proxy-[0-9]+-[0-9]+@sha256:[a-f0-9]{64}$ ]]
export NO_PROXY="$app,$resource,$unrelated,127.0.0.1,${NO_PROXY:-}"
offline=${BANIRA_INGRESS_TEST_OFFLINE:-0}
variant=${BANIRA_INGRESS_TEST_DATABASE:-sqlite}
namespace=
host_link=
address=127.0.0.1
instance=("$cli" --root "$root" --json)
proxy=
nss=
cleanup() {
  local result=$?
  set +e
  if [[ -n $nss ]]; then certutil -D -d "$nss" -n "$project"; fi
  if [[ -n $proxy ]]; then kill "$proxy"; wait "$proxy"; fi
  if (( result )); then
    if [[ -f $work/installed.json ]]; then jq 'select(.ok == false)' "$work/installed.json"; fi
    if [[ -f $work/proxy.log ]]; then tail -40 "$work/proxy.log"; fi
    docker ps -a --filter "label=com.docker.compose.project=$project"
    worker=$(service worker)
    if [[ -n $worker ]]; then
      docker inspect --format '{{json .State.Health}}' "$worker" |
        jq '{Status, FailingStreak, checks: [.Log[] | {Start, End, ExitCode}]}'
      docker logs --tail 25 "$worker" 2>&1
    fi
  fi
  docker rm -f "$project-fixture-caddy" >/dev/null 2>&1
  docker ps -aq --filter "label=com.docker.compose.project=$project" | xargs -r docker rm -f >/dev/null
  docker network ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker network rm >/dev/null
  docker volume ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker volume rm >/dev/null
  if [[ -n $ops_project ]]; then
    docker ps -aq --filter "label=com.docker.compose.project=$ops_project" | xargs -r docker rm -f >/dev/null
    docker volume ls -q --filter "label=com.docker.compose.project=$ops_project" | xargs -r docker volume rm >/dev/null
    docker network ls -q --filter "label=com.docker.compose.project=$ops_project" | xargs -r docker network rm >/dev/null
    docker network rm "$ops_project-business" >/dev/null 2>&1
  fi
  if [[ $variant == postgresql ]]; then docker rm -fv "$project-pg" >/dev/null 2>&1; fi
  if [[ -n $namespace ]]; then sudo ip netns del "$namespace"; fi
  if [[ -n $host_link ]]; then sudo ip link del "$host_link" 2>/dev/null; fi
  rm -rf "$work"
  exit "$result"
}
trap cleanup EXIT
if [[ $offline == 1 ]]; then
  namespace="banira-external-$$"
  host_link="bvext$$"
  peer="bvpeer$$"
  address=10.248.117.1
  sudo ip netns add "$namespace"
  sudo ip link add "$host_link" type veth peer name "$peer"
  sudo ip link set "$peer" netns "$namespace"
  sudo ip addr add "$address/30" dev "$host_link"
  sudo ip link set "$host_link" up
  sudo ip netns exec "$namespace" ip addr add 10.248.117.2/30 dev "$peer"
  sudo ip netns exec "$namespace" ip link set "$peer" up
  sudo ip netns exec "$namespace" ip link set lo up
  if sudo ip netns exec "$namespace" curl -fsS --max-time 4 https://ghcr.io/v2/ >/dev/null; then exit 1; fi
  mkdir "$work/restricted"
  export INGRESS_TEST_DOCKER=$(command -v docker)
  cat > "$work/restricted/docker" <<'DOCKER'
#!/bin/bash
set -euo pipefail
for action in "$@"; do
  case $action in pull|build|buildx) exit 87 ;; esac
done
exec "$INGRESS_TEST_DOCKER" "$@"
DOCKER
  chmod 0700 "$work/restricted/docker"
  instance=(sudo ip netns exec "$namespace" runuser -u "$(id -un)" -- env
    "INGRESS_TEST_DOCKER=$INGRESS_TEST_DOCKER" "PATH=$work/restricted"
    "DOCKER_HOST=unix:///var/run/docker.sock" "NO_PROXY=$app,$resource,127.0.0.1"
    "$cli" --root "$root" --json)
  "${instance[@]}" bundle verify "$release" |
    jq -e '.verified and .ingressMode == "external" and (has("caddy")|not)'
  "${instance[@]}" bundle import "$release" | jq -e .verified
fi
if [[ $suffix != localhost ]]; then
  printf '%s %s %s %s %s\n' "$address" "$app" "$resource" "$unrelated" "$ops_host" | sudo tee -a /etc/hosts >/dev/null
fi
service() {
  docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$1"
}
printf '%s  %s\n' "$(jq -er .archive.sha256 "$manifest")" "$archive" | sha256sum --check
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 3 \
  -subj /CN=Banira-Test-Root -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign \
  -out "$work/ca.pem" -keyout "$work/root.key" 2>/dev/null
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj "/CN=$app" \
  -out "$work/request.pem" -keyout "$work/proxy.key" 2>/dev/null
printf 'basicConstraints=critical,CA:FALSE\nsubjectAltName=DNS:%s,DNS:%s,DNS:%s\nextendedKeyUsage=serverAuth\n' \
  "$app" "$resource" "$unrelated" > "$work/leaf.ext"
openssl x509 -req -in "$work/request.pem" -CA "$work/ca.pem" -CAkey "$work/root.key" \
  -set_serial 1 -days 2 -extfile "$work/leaf.ext" -out "$work/proxy.pem" 2>/dev/null
install=(install --project "$project" --app-host "$app" --resource-host "$resource" --tls-mode external
  --app-port "$app_port" --resource-port "$resource_port" --https-port "$public" --ca-file "$work/ca.pem")
if [[ $offline == 1 ]]; then
  install+=(--offline --version "$version")
else
  install+=(--manifest "$manifest" --archive "$archive" --local-build)
fi
if [[ $variant == postgresql ]]; then
  gateway=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
  docker run -d --user postgres --cap-drop=ALL --security-opt=no-new-privileges --name "$project-pg" -p "$gateway::5432" -e POSTGRES_DB=banira \
    -e POSTGRES_USER=banira -e POSTGRES_PASSWORD=banira-ingress-test postgres:18-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58 >/dev/null
  for attempt in {1..35}; do
    if docker exec "$project-pg" pg_isready -h 127.0.0.1 -U banira -d banira; then break; fi
    sleep 1
  done
  pg_address=$(docker port "$project-pg" 5432)
  printf 'BANIRA_DATABASE_URL=postgresql://banira:banira-ingress-test@%s/banira\n' "$pg_address" > "$work/db.env"
  install+=(--pg-major 18 --env-file "$work/db.env")
fi
"${instance[@]}" "${install[@]}" --dry-run | jq -e --arg origin "$origin" '
  .tlsMode == "external" and .appOrigin == $origin and all(.localPorts[]; . == "available")'
if "${instance[@]}" "${install[@]}" --dry-run --disable-http > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "EXTERNAL_MANAGED_LISTENER"' "$work/rejected.json"
"${instance[@]}" "${install[@]}" --yes > "$work/installed.json"
jq -e --arg expected "$version" '.runningVersion == $expected and .ingressReadiness.state == "pending" and (.services|length==4) and all(.services[]; .Service != "caddy")' "$work/installed.json"
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=caddy)"
test "$(docker port "$(service app)")" = "5000/tcp -> 127.0.0.1:$app_port"
test "$(docker port "$(service resource-gateway)")" = "5001/tcp -> 127.0.0.1:$resource_port"
test -z "$(docker port "$(service resources)")"
test "$(docker network inspect --format '{{.Internal}}' "${project}_resources")" = true
test "$(stat -c %a "$root/config/external")" = 700
for site in app resources; do
  test "$(stat -c %a "$root/config/external/$site-caddy-auth.caddy")" = 600
  test "$(stat -c %a "$root/config/external/$site-nginx-auth.conf")" = 600
done
test "$(curl -sS --max-time 6 -o /dev/null -w '%{http_code}' -H "Host: $app:$public" \
  -H 'X-Forwarded-Proto: https' -H "X-Forwarded-Host: $app:$public" "http://127.0.0.1:$app_port/api/v1/health")" = 403
test "$(curl -sS --max-time 6 -o /dev/null -w '%{http_code}' -H "Host: $resource:$public" \
  "http://127.0.0.1:$resource_port/sdk/banira.js")" = 403
check_cross_site_token() {
  local source=$1 authority=$2 port=$3 path=$4 token_header
  token_header=$(mktemp "$work/proxy-header.XXXXXX")
  printf 'X-Banira-Proxy-Token: %s\n' "$(<"$root/config/external/$source-proxy-token")" > "$token_header"
  test "$(curl -sS --max-time 6 -o /dev/null -w '%{http_code}' -H "@$token_header" \
    -H "Host: $authority" -H "X-Forwarded-Host: $authority" -H "X-Forwarded-Port: $public" \
    -H 'X-Forwarded-Proto: https' "http://127.0.0.1:$port$path")" = 403
  rm -f "$token_header"
}
check_cross_site_token resources "$app:$public" "$app_port" /api/v1/health
check_cross_site_token app "$resource:$public" "$resource_port" /sdk/banira.js
if "${instance[@]}" tls export-ca > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "TLS_MANAGED_BY_EXTERNAL_PROXY"' "$work/rejected.json"
if "${instance[@]}" restart caddy --yes > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "TLS_MANAGED_BY_EXTERNAL_PROXY"' "$work/rejected.json"

for format in nginx caddy; do
  "$cli" --root "$root" ingress export --format "$format" --cert-file "$work/proxy.pem" --key-file "$work/proxy.key" > "$work/$format.sites"
  test -s "$work/$format.sites"
  for site in app resources; do
    if grep -qFf "$root/config/external/$site-proxy-token" "$work/$format.sites"; then exit 1; fi
  done
done
nginx=${NGINX_EXECUTABLE:-nginx}
caddy=${CADDY_EXECUTABLE:-$work/caddy}
if [[ -z ${CADDY_EXECUTABLE:-} ]]; then
  docker pull "$fixture_caddy" >/dev/null
  docker create --name "$project-fixture-caddy" "$fixture_caddy" >/dev/null
  docker cp "$project-fixture-caddy:/usr/bin/caddy" "$caddy"
fi
cat > "$work/nginx.conf" <<NGINX
pid $work/nginx.pid;
error_log $work/nginx-errors.log warn;
events { worker_connections 512; }
http {
    access_log off;
    client_body_temp_path $work/nginx-client;
    proxy_temp_path $work/nginx-proxy;
    fastcgi_temp_path $work/nginx-fastcgi;
    uwsgi_temp_path $work/nginx-uwsgi;
    scgi_temp_path $work/nginx-scgi;
    include $work/nginx.sites;
    server {
        listen $public ssl;
        server_name $unrelated;
        ssl_certificate $work/proxy.pem;
        ssl_certificate_key $work/proxy.key;
        return 200 "independent test site";
    }
}
NGINX
cat > "$work/Caddyfile" <<CADDY
{
    admin off
    auto_https disable_redirects
}
import $work/caddy.sites
https://$unrelated:$public {
    tls $work/proxy.pem $work/proxy.key
    respond "independent test site"
}
CADDY
https() { curl -fsS --max-time 10 --cacert "$work/ca.pem" "$@"; }
"$nginx" -p "$work" -c "$work/nginx.conf" -t
"$caddy" validate --config "$work/Caddyfile" --adapter caddyfile
for format in nginx caddy; do
  if [[ $format == nginx ]]; then
    "$nginx" -p "$work" -c "$work/nginx.conf" -g 'daemon off;' > "$work/proxy.log" 2>&1 &
  else
    "$caddy" run --config "$work/Caddyfile" --adapter caddyfile > "$work/proxy.log" 2>&1 &
  fi
  proxy=$!
  for attempt in {1..30}; do
    if https -D "$work/main.headers" "$origin/api/v1/health" > "$work/health.json" 2>/dev/null; then break; fi
    kill -0 "$proxy"
    sleep 1
  done
  jq -e '.status == "ok"' "$work/health.json"
  https -H 'Forwarded: host=wrong.test;proto=http' -H 'X-Forwarded-For: invalid' \
    -H 'X-Forwarded-Host: wrong.test' -H 'X-Forwarded-Proto: http' "$origin/api/v1/health" | jq -e '.status == "ok"'
  https -D "$work/sdk.headers" "$resources/sdk/banira.js" -o "$work/sdk"
  for headers in "$work/main.headers" "$work/sdk.headers"; do
    # Caddy suppresses Server. Stock Nginx can suppress its version.
    tr -d '\r' < "$headers" | awk -v proxy="$format" '
      tolower($1) == "strict-transport-security:" { count++; if ($2 != "max-age=31536000" || NF != 2) exit 1 }
      tolower($1) == "server:" { if (proxy != "nginx" || $2 != "nginx" || NF != 2) exit 1 }
      END { if (count != 1) exit 1 }
    '
  done
  grep -Fq "BANIRA_PARENT_ORIGIN__=\"$origin\"" "$work/sdk"
  test "$(https "https://$unrelated:$public")" = 'independent test site'
  "${instance[@]}" doctor | jq -e '.ok and .ingressReadiness.state == "verified" and (.checks.tls.certificates.app.notAfter | length > 0)'
  if [[ $format == nginx ]]; then
    docker exec -i "$(service app)" python - seed-program < "$repo/scripts/lifecycle_fixture.py" > "$work/data.json"
    if [[ ${BANIRA_CI_OPERATIONS:-0} == 1 ]]; then
      ops_project="banira-ops-$(jq -er .instanceId "$root/config/instance.json")"
      python3 "$repo/scripts/verify_ops_deployment.py" candidate --no-queue --root "$root" --work "$work" \
        --hostname "$ops_host" --bind "$address" --app-origin "$origin" -- "${instance[@]}"
    fi
  fi
  if [[ -n $ops_project ]]; then
    "${instance[@]}" ops refresh | jq -e .ok
    curl --noproxy '*' -fsS --max-time 10 --cacert "$work/ops-ca.pem" \
      "https://$ops_host:19443/api/v1/ops/health" | jq -e '.status == "ok"'
    https "$resources/sdk/banira.js" | grep -F "BANIRA_OPS_PARENT_ORIGIN__=\"https://$ops_host:19443\"" > /dev/null
  fi
  if [[ $format == caddy && ${BANIRA_INGRESS_BROWSER:-0} == 1 ]]; then
    nss="sql:$HOME/.pki/nssdb"
    mkdir -p "$HOME/.pki/nssdb"
    if [[ ! -f $HOME/.pki/nssdb/cert9.db ]]; then certutil -N --empty-password -d "$nss"; fi
    certutil -A -d "$nss" -n "$project" -t 'C,,' -i "$work/ca.pem"
    BANIRA_TEST_RELEASE="$version" \
      BANIRA_TEST_APP_ORIGIN="$origin" BANIRA_TEST_RESOURCE_ORIGIN="$resources" NODE_EXTRA_CA_CERTS="$work/ca.pem" \
      npm --prefix "$repo/frontend" exec -- playwright test --config "$repo/frontend/playwright.ingress.config.ts"
  fi
  https -c "$work/cookies" "$origin/api/v1/auth/csrf" > "$work/csrf.json"
  https -b "$work/cookies" -c "$work/cookies" -H "X-CSRF-Token: $(jq -er .csrfToken "$work/csrf.json")" \
    -H "Origin: $origin" -H "Referer: $origin/login" -H 'Content-Type: application/json' \
    --data '{"username":"lifecycle-ci-student","password":"Synthetic-deployment-fixture-only"}' "$origin/api/v1/auth/login" |
      jq -e '.user.role == "student" or .role == "student"'
  id=$("${instance[@]}" backup | jq -er .id)
  recovery=()
  if [[ $variant == postgresql ]]; then
    docker exec "$project-pg" createdb -U banira "trial_$format"
    printf 'postgresql://banira:banira-ingress-test@%s/trial_%s\n' "$pg_address" "$format" > "$work/trial.url"
    recovery=(--postgres-target "$work/trial.url")
  fi
  "${instance[@]}" rollback --backup "$id" "${recovery[@]}" | jq -e '.trialPassed and (.applied|not)'
  if [[ $offline == 1 && $format == nginx ]]; then
    if [[ $variant == postgresql ]]; then
      docker exec "$project-pg" createdb -U banira restored
      printf 'postgresql://banira:banira-ingress-test@%s/restored\n' "$pg_address" > "$work/restored.url"
      recovery=(--postgres-target "$work/restored.url")
    fi
    "${instance[@]}" rollback --backup "$id" "${recovery[@]}" --apply --yes | jq -e '.phase=="SUCCEEDED" and .applied'
  fi
  "${instance[@]}" restart --yes | jq -e '.ingressReadiness.state == "verified"'
  kill -0 "$proxy"
  test "$(https "https://$unrelated:$public")" = 'independent test site'
  docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" | cmp "$work/data.json" -
  kill "$proxy"
  wait "$proxy" || true
  proxy=
done
