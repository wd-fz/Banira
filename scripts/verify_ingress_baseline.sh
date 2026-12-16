#!/usr/bin/env bash
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
native=$(realpath "${1:?current Rust CLI}")
stage=$(mktemp -d)
project="banira-ingress-baseline-${GITHUB_RUN_ID:-$$}"
root="$stage/instance"
case $(uname -m) in x86_64) arch=amd64 ;; aarch64) arch=arm64 ;; *) exit 2 ;; esac
suffix=${BANIRA_INGRESS_TEST_SUFFIX:-ingress-baseline.test}
app="app.$suffix"
resource="resources.$suffix"
export NO_PROXY="$app,$resource,127.0.0.1,${NO_PROXY:-}"
cleanup() {
  local result=$?
  set +e
  if (( result )); then
    if [[ -s $stage/installed.json ]]; then jq 'select(.ok == false)' "$stage/installed.json"; fi
    docker ps -a --filter "label=com.docker.compose.project=$project"
    docker ps -aq --filter "label=com.docker.compose.project=$project" |
      xargs -r docker inspect --format '{{.Name}} {{.State.Error}}'
  fi
  docker ps -aq --filter "label=com.docker.compose.project=$project" | xargs -r docker rm -f >/dev/null
  docker network ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker network rm >/dev/null
  docker volume ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker volume rm >/dev/null
  rm -rf "$stage"
  exit "$result"
}
trap cleanup EXIT
if [[ $suffix != localhost ]]; then
  printf '127.0.0.1 %s %s\n' "$app" "$resource" | sudo tee -a /etc/hosts >/dev/null
fi

fixtures="$repo/deploy/rust/tests/fixtures"
manifest="$fixtures/v0.4.0-manifest.json"
archive="$stage/banira-v0.4.0.tar.gz"
previous="$stage/banira-linux-$arch"
asset_url=https://github.com/wd-fz/Banira/releases/download/v0.4.0
for path in "$previous" "$archive"; do
  if [[ -n ${BANIRA_INGRESS_BASELINE_ASSETS:-} ]]; then
    cp "$BANIRA_INGRESS_BASELINE_ASSETS/${path##*/}" "$path"
  else
    curl -fsSL --proto '=https' --retry 3 "$asset_url/${path##*/}" -o "$path"
  fi
done
printf '%s  %s\n' "$(jq -er --arg arch "$arch" '.linux[$arch].sha256' "$fixtures/v0.4.0-cli-manifest.json")" "$previous" | sha256sum --check
printf '%s  %s\n' "$(jq -er .archive.sha256 "$manifest")" "$archive" | sha256sum --check
chmod 0700 "$previous"
"$previous" --version | grep -Fx 'banira 0.4.0'

bash "$repo/scripts/wait_legacy_ports.sh"
"$previous" --root "$root" install --app-host "$app" --resource-host "$resource" \
  --project "$project" --tls-mode internal --manifest "$manifest" --archive "$archive" --yes > "$stage/installed.json"
test ! -e "$root/config/ingress.json"
ca="$root/config/ca.pem"
ca_hash=$(sha256sum "$ca")
settings_hash=$(sha256sum "$root/config/instance.json")
before=$(docker volume ls --format '{{.Name}}' --filter "label=com.docker.compose.project=$project" | sort)
for cli in "$previous" "$native"; do
  name=${cli##*/}
  "$cli" --root "$root" status --json | jq -S 'del(.worker.lastHeartbeatAt)' > "$stage/$name.status.json"
  "$cli" --root "$root" doctor --json | jq -e .ok
  "$cli" --root "$root" backup --json > "$stage/$name.backup.json"
  backup=$(jq -er .id "$stage/$name.backup.json")
  test "$(stat -c %a "$root/backups/$backup.zip")" = 600
  jq -S 'keys' "$stage/$name.backup.json" > "$stage/$name.backup.keys"
done
# Compare every shared status field, excluding only retired client diagnostics from v0.4.0.
jq -e '.runtime.database=="sqlite" and (.runtime | length)==6' "$stage/${previous##*/}.status.json"
diff -u <(jq -S '.runtime |= {version, schema, database, sandbox}' "$stage/${previous##*/}.status.json") \
  "$stage/${native##*/}.status.json"
diff -u "$stage/${previous##*/}.backup.keys" "$stage/${native##*/}.backup.keys"
"$native" --root "$root" ingress show --json | jq -e --arg app "$app" --arg resource "$resource" '
  .schemaVersion == 1 and .legacyInferred and
  .ingress == {schemaVersion:1, appOrigin:("https://" + $app), resourceOrigin:("https://" + $resource),
    endpoint:{mode:"managed", listenAddress:"0.0.0.0", httpPort:80, httpsPort:443}, tlsMode:"internal"}'
curl --fail --silent --show-error --cacert "$ca" "https://$app/api/v1/health" | jq -e '.status == "ok"'
curl --fail --silent --show-error --cacert "$ca" "https://$resource/sdk/banira.js" | grep -F "BANIRA_PARENT_ORIGIN__=\"https://$app\"" >/dev/null
test ! -e "$root/config/ingress.json"
test "$ca_hash" = "$(sha256sum "$ca")"
test "$settings_hash" = "$(sha256sum "$root/config/instance.json")"
test "$before" = "$(docker volume ls --format '{{.Name}}' --filter "label=com.docker.compose.project=$project" | sort)"
test "$(readlink "$root/current")" = releases/v0.4.0
