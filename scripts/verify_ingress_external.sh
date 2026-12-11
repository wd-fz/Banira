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
public=${BANIRA_INGRESS_EXTERNAL_PUBLIC_PORT:-18468}
app_port=${BANIRA_INGRESS_EXTERNAL_APP_PORT:-18530}
resource_port=${BANIRA_INGRESS_EXTERNAL_RESOURCE_PORT:-18531}
origin="https://$app:$public"
resources="https://$resource:$public"
fixture_caddy=caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
export NO_PROXY="$app,$resource,$unrelated,127.0.0.1,${NO_PROXY:-}"
instance=("$cli" --root "$root" --json)
proxy=
cleanup() {
  local result=$?
  set +e
  if [[ -n $proxy ]]; then kill "$proxy"; wait "$proxy"; fi
  if (( result )); then
    if [[ -f $work/installed.json ]]; then jq 'select(.ok == false)' "$work/installed.json"; fi
    if [[ -f $work/proxy.log ]]; then tail -40 "$work/proxy.log"; fi
    docker ps -a --filter "label=com.docker.compose.project=$project"
    worker=$(service worker)
    if [[ -n $worker ]]; then docker logs --tail 25 "$worker" 2>&1; fi
  fi
  docker rm -f "$project-fixture-caddy" >/dev/null 2>&1
  docker ps -aq --filter "label=com.docker.compose.project=$project" | xargs -r docker rm -f >/dev/null
  docker network ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker network rm >/dev/null
  docker volume ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker volume rm >/dev/null
  rm -rf "$work"
  exit "$result"
}
trap cleanup EXIT
if [[ $suffix != localhost ]]; then
  printf '127.0.0.1 %s %s %s\n' "$app" "$resource" "$unrelated" | sudo tee -a /etc/hosts >/dev/null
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
install=(install --project "$project" --app-host "$app" --resource-host "$resource"
  --manifest "$manifest" --archive "$archive" --local-build --tls-mode external
  --app-port "$app_port" --resource-port "$resource_port" --https-port "$public" --ca-file "$work/ca.pem")
"${instance[@]}" "${install[@]}" --dry-run | jq -e --arg origin "$origin" '
  .tlsMode == "external" and .appOrigin == $origin and all(.localPorts[]; . == "available")'
if "${instance[@]}" "${install[@]}" --dry-run --disable-http > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "EXTERNAL_MANAGED_LISTENER"' "$work/rejected.json"
"${instance[@]}" "${install[@]}" --yes > "$work/installed.json"
jq -e '.ingressReadiness.state == "pending" and (.services|length==4) and all(.services[]; .Service != "caddy")' "$work/installed.json"
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=caddy)"
test "$(docker port "$(service app)")" = "5000/tcp -> 127.0.0.1:$app_port"
test "$(docker port "$(service resource-gateway)")" = "5001/tcp -> 127.0.0.1:$resource_port"
test -z "$(docker port "$(service resources)")"
test "$(docker network inspect --format '{{.Internal}}' "${project}_resources")" = true
test "$(stat -c %a "$root/config/external")" = 700
test "$(stat -c %a "$root/config/external/caddy-auth.caddy")" = 600
test "$(curl -sS --max-time 6 -o /dev/null -w '%{http_code}' -H "Host: $app:$public" \
  -H 'X-Forwarded-Proto: https' -H "X-Forwarded-Host: $app:$public" "http://127.0.0.1:$app_port/api/v1/health")" = 403
test "$(curl -sS --max-time 6 -o /dev/null -w '%{http_code}' -H "Host: $resource:$public" \
  "http://127.0.0.1:$resource_port/sdk/banira.js")" = 403
if "${instance[@]}" tls export-ca > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "TLS_MANAGED_BY_EXTERNAL_PROXY"' "$work/rejected.json"
if "${instance[@]}" restart caddy --yes > "$work/rejected.json"; then exit 1; fi
jq -e '.errorCode == "TLS_MANAGED_BY_EXTERNAL_PROXY"' "$work/rejected.json"

for format in nginx caddy; do
  "$cli" --root "$root" ingress export --format "$format" --cert-file "$work/proxy.pem" --key-file "$work/proxy.key" > "$work/$format.sites"
  test -s "$work/$format.sites"
  if grep -qFf "$root/config/external/proxy-token" "$work/$format.sites"; then exit 1; fi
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
    if https "$origin/api/v1/health" > "$work/health.json" 2>/dev/null; then break; fi
    kill -0 "$proxy"
    sleep 1
  done
  jq -e '.status == "ok"' "$work/health.json"
  https -H 'Forwarded: host=wrong.test;proto=http' -H 'X-Forwarded-For: invalid' \
    -H 'X-Forwarded-Host: wrong.test' -H 'X-Forwarded-Proto: http' "$origin/api/v1/health" | jq -e '.status == "ok"'
  https "$resources/sdk/banira.js" -o "$work/sdk"
  grep -Fq "BANIRA_PARENT_ORIGIN__=\"$origin\"" "$work/sdk"
  test "$(https "https://$unrelated:$public")" = 'independent test site'
  "${instance[@]}" doctor | jq -e '.ok and .ingressReadiness.state == "verified" and (.checks.tls.certificates.app.notAfter | length > 0)'
  if [[ $format == nginx ]]; then
    docker exec -i "$(service app)" python - seed-program < "$repo/scripts/lifecycle_fixture.py" > "$work/data.json"
  fi
  https -c "$work/cookies" "$origin/api/v1/auth/csrf" > "$work/csrf.json"
  https -b "$work/cookies" -c "$work/cookies" -H "X-CSRF-Token: $(jq -er .csrfToken "$work/csrf.json")" \
    -H "Origin: $origin" -H "Referer: $origin/login" -H 'Content-Type: application/json' \
    --data '{"username":"lifecycle-ci-student","password":"Synthetic-deployment-fixture-only"}' "$origin/api/v1/auth/login" |
      jq -e '.user.role == "student" or .role == "student"'
  id=$("${instance[@]}" backup | jq -er .id)
  "${instance[@]}" rollback --backup "$id" | jq -e '.trialPassed and (.applied|not)'
  "${instance[@]}" restart --yes | jq -e '.ingressReadiness.state == "verified"'
  kill -0 "$proxy"
  test "$(https "https://$unrelated:$public")" = 'independent test site'
  docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" | cmp "$work/data.json" -
  kill "$proxy"
  wait "$proxy" || true
  proxy=
done
