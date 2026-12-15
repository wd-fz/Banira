#!/usr/bin/env bash
set -euo pipefail
umask 077

cli=$(realpath "${1:?native CLI}")
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
project="banira-tls-${GITHUB_RUN_ID:-$$}"
app="app.${BANIRA_TEST_HOST_SUFFIX:-banira-tls.test}"
resource="resources.${BANIRA_TEST_HOST_SUFFIX:-banira-tls.test}"
archive="$work/banira-v0.3.0.tar.gz"
manifest="$repo/deploy/rust/tests/fixtures/v0.3.0-manifest.json"
args=(--project "$project" --app-host "$app" --resource-host "$resource" --archive "$archive" --manifest "$manifest")
root="$work/internal"
pebble_pid=
remove_stack() {
  local kind ids
  for kind in container network volume; do
    if [[ $kind == container ]]; then
      ids=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
    else
      ids=$(docker "$kind" ls -q --filter "label=com.docker.compose.project=$project")
    fi
    if [[ -n $ids ]]; then
      if [[ $kind == container ]]; then xargs -r docker rm -f <<< "$ids" >/dev/null; else xargs -r docker "$kind" rm <<< "$ids" >/dev/null; fi
    fi
  done
}
cleanup() {
  local status=$?
  set +e
  if (( status )); then
    "$cli" --root "$root" logs
    if [[ -f $work/pebble.log ]]; then tail -30 "$work/pebble.log"; fi
  fi
  remove_stack
  if [[ -n $pebble_pid ]]; then kill "$pebble_pid"; fi
  rm -rf "$work"
  exit "$status"
}
trap cleanup EXIT
service() {
  docker ps -q --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$1"
}
if [[ -z ${BANIRA_TEST_HOST_SUFFIX:-} ]]; then
  printf '127.0.0.1 %s %s\n' "$app" "$resource" | sudo tee -a /etc/hosts >/dev/null
fi
curl -fsSL --proto '=https' --retry 2 \
  https://github.com/wd-fz/Banira/releases/download/v0.3.0/banira-v0.3.0.tar.gz -o "$archive"
jq -er --arg archive "$archive" '.archive.sha256 + "  " + $archive' "$manifest" | sha256sum -c -

bash "$repo/scripts/wait_legacy_ports.sh"
"$cli" --root "$root" install "${args[@]}" --dry-run | jq -e '.tlsMode=="public" and (.dns.app|index("127.0.0.1")!=null)'
test ! -e "$root"
"$cli" --root "$root" install "${args[@]}" --tls-mode internal | jq -e '.tls.sha256|length==64'
"$cli" --root "$root" tls export-ca | jq -er .sha256 > "$work/ca-before"
"$cli" --root "$root" restart --yes >/dev/null
"$cli" --root "$root" tls export-ca | jq -er .sha256 | cmp "$work/ca-before" -
"$cli" --root "$root" doctor | jq -e '.ok and .checks.tls.mode=="internal"'
if curl -fsS --max-time 5 --noproxy '*' "https://$app/api/v1/health"; then exit 1; fi
curl -fsS --max-time 5 --noproxy '*' --cacert "$root/config/ca.pem" "https://$resource/sdk/banira.js" -o "$work/sdk.js"
grep -Fq "BANIRA_PARENT_ORIGIN__=\"https://$app\"" "$work/sdk.js"
remove_stack

# Exercise the one-click path with the same verified archive and disposable
# domains. Debug builds can exceed the bootstrap's 64 MiB binary limit.
root="$work/interactive"
strip -o "$work/cli" "$cli"
python3 "$repo/scripts/verify_install_tui.py" "$work/cli" --live --directory "$root" "${args[@]}"
"$root/bin/banira" doctor | jq -e '.ok and .checks.tls.mode=="internal"'
"$root/bin/banira" tls export-ca | jq -e '.sha256 | length == 64'
remove_stack

root="$work/custom"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 \
  -subj /CN=Banira-Root -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign \
  -out "$work/ca.pem" -keyout "$work/ca.key" 2>/dev/null
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=Banira-Intermediate \
  -out "$work/intermediate.csr" -keyout "$work/intermediate.key" 2>/dev/null
printf 'basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\n' > "$work/intermediate.ext"
openssl x509 -req -in "$work/intermediate.csr" -CA "$work/ca.pem" -CAkey "$work/ca.key" \
  -set_serial 1 -days 2 -extfile "$work/intermediate.ext" -out "$work/intermediate.pem" 2>/dev/null
lease() {
  local serial=$1 sans=$2 days=${3:-1}
  openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj "/CN=$app" \
    -out "$work/leaf-$serial.csr" -keyout "$work/leaf-$serial.key" 2>/dev/null
  printf 'subjectAltName=%s\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n' "$sans" > "$work/leaf.ext"
  openssl x509 -req -in "$work/leaf-$serial.csr" -CA "$work/intermediate.pem" -CAkey "$work/intermediate.key" \
    -set_serial "$serial" -days "$days" -extfile "$work/leaf.ext" -out "$work/leaf-$serial.pem" 2>/dev/null
  cat "$work/leaf-$serial.pem" "$work/intermediate.pem" > "$work/chain-$serial.pem"
}
lease 10 "DNS:$app,DNS:$resource"
lease 11 "DNS:$app"
lease 12 "DNS:$app,DNS:$resource"
lease 13 "DNS:$app,DNS:$resource" 0
sleep 1
cert=(--tls-mode custom --ca-file "$work/ca.pem" --https-port 18463 --disable-http)
rejected() {
  local code=$1
  shift
  if "$cli" --json --root "$root" install "${args[@]}" --dry-run "${cert[@]}" "$@" > "$work/rejected"; then exit 1; fi
  jq -e --arg code "$code" '.errorCode==$code' "$work/rejected"
  test ! -e "$root"
}
rejected TLS_KEY_MISMATCH_OR_UNSUPPORTED --cert-file "$work/chain-10.pem" --key-file "$work/leaf-12.key"
rejected TLS_CERT_HOSTNAME --cert-file "$work/chain-11.pem" --key-file "$work/leaf-11.key"
rejected TLS_CERT_UNTRUSTED --cert-file "$work/leaf-10.pem" --key-file "$work/leaf-10.key"
rejected TLS_CERT_EXPIRED --cert-file "$work/chain-13.pem" --key-file "$work/leaf-13.key"
"$cli" --root "$root" install "${args[@]}" "${cert[@]}" --cert-file "$work/chain-10.pem" --key-file "$work/leaf-10.key" --dry-run |
  jq -e '.tlsMode=="custom" and .database=="sqlite"'
test ! -e "$root"
"$cli" --root "$root" install "${args[@]}" "${cert[@]}" --cert-file "$work/chain-10.pem" --key-file "$work/leaf-10.key" | jq -e '.runningVersion=="v0.3.0"'
"$cli" --root "$root" doctor | jq -e '.ok and .checks.tls.mode=="custom"'
docker exec -i "$(service app)" python - seed < "$repo/scripts/lifecycle_fixture.py" > "$work/before.json"
container=$(service app)
"$cli" --root "$root" tls renew --yes --cert-file "$work/chain-12.pem" --key-file "$work/leaf-12.key" | jq -e .ok
test "$container" = "$(service app)"
openssl s_client -connect "$app:18463" -servername "$app" -CAfile "$work/ca.pem" -verify_return_error </dev/null |
  openssl x509 -noout -serial | grep -Fx serial=0C
docker exec -i "$(service app)" python - snapshot < "$repo/scripts/lifecycle_fixture.py" | cmp "$work/before.json" -
test "$(stat -Lc %a "$root/config/tls/current/key.pem")" = 600
remove_stack

if [[ -n ${BANIRA_TEST_SKIP_ACME:-} ]]; then exit 0; fi
root="$work/acme"
gateway=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
mkdir -p "$root/config"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 1 \
  -subj /CN=Banira-Test-ACME -addext "subjectAltName=IP:127.0.0.1,IP:$gateway" \
  -out "$work/pebble.pem" -keyout "$work/pebble.key" 2>/dev/null
jq -n --arg cert "$work/pebble.pem" --arg key "$work/pebble.key" \
  '{pebble:{listenAddress:"0.0.0.0:14000",managementListenAddress:"127.0.0.1:15000",certificate:$cert,privateKey:$key,httpPort:80,tlsPort:443}}' \
  > "$work/pebble.json"
GOBIN="$work" go install github.com/letsencrypt/pebble/v2/cmd/pebble@v2.8.0
PEBBLE_VA_NOSLEEP=1 PEBBLE_WFE_NONCEREJECT=0 "$work/pebble" -config "$work/pebble.json" > "$work/pebble.log" 2>&1 &
pebble_pid=$!
for _ in {1..20}; do
  if curl -fsS --max-time 2 --cacert "$work/pebble.pem" --noproxy '*' https://127.0.0.1:15000/roots/0 -o "$root/config/ca.pem"; then break; fi
  sleep 1
done
test -s "$root/config/ca.pem"
"$cli" --root "$root" install "${args[@]}" --tls-mode public --dry-run | jq -er .caddyfile > "$work/public.Caddyfile"
sed "1a\\    acme_ca https://$gateway:14000/dir\n    acme_ca_root /run/pebble.pem" "$work/public.Caddyfile" > "$root/config/compose.Caddyfile"
jq -n --arg pem "$work/pebble.pem" '{services:{caddy:{volumes:[{type:"bind",source:$pem,target:"/run/pebble.pem",read_only:true}]}}}' \
  > "$root/config/compose.storage.yaml"
"$cli" --root "$root" install "${args[@]}" | jq -e '.runningVersion=="v0.3.0"'
for _ in {1..30}; do
  if curl -fsS --max-time 4 --cacert "$root/config/ca.pem" --noproxy '*' "https://$app/api/v1/health" &&
     curl -fsS --max-time 4 --cacert "$root/config/ca.pem" --noproxy '*' "https://$resource/sdk/banira.js" -o "$work/acme-sdk.js"; then break; fi
  sleep 2
done
test -s "$work/acme-sdk.js"
"$cli" --root "$root" doctor | jq -e '.ok and .checks.tls.mode=="site"'
