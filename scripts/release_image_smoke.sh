#!/usr/bin/env bash
set -euo pipefail
umask 077

bundle=${1:?unpacked bundle path}
version=${2:?version}
variant=${3:?base or pg18}
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$bundle/deploy"
test "$(cat ../release-version)" = "$version"
case ${4:-release} in
  release) export BANIRA_IMAGE=banira-candidate:local ;;
  reference) export BANIRA_IMAGE=banira-reference:local ;;
  *) exit 2 ;;
esac
export BANIRA_APP_HOST=banira.test BANIRA_RESOURCE_HOST=banira-res.test
export BANIRA_SECRET_KEY="$(openssl rand -hex 32)" BANIRA_RESOURCE_KEY="$(openssl rand -hex 32)"
unset BANIRA_DATABASE_URL
sed -i '/^{\$BANIRA_.*HOST} {/a\    tls internal' compose.Caddyfile
cat > compose.candidate.yaml <<'YAML'
services:
  caddy:
    ports: !override
      - '127.0.0.1::443'
YAML
if [[ $variant == pg18 ]]; then
  export BANIRA_DATABASE_URL=postgresql://banira:ci-only@postgres:5432/banira
  cat >> compose.candidate.yaml <<'YAML'
  postgres:
    user: postgres
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    image: postgres:18-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58
    networks: [main]
    environment:
      POSTGRES_DB: banira
      POSTGRES_USER: banira
      POSTGRES_PASSWORD: ci-only
    healthcheck:
      test: [CMD, pg_isready, -U, banira]
      interval: 2s
      timeout: 5s
      retries: 15
YAML
fi
compose=(docker compose -p "banira-candidate-${GITHUB_RUN_ID:-$$}" -f compose.yaml -f compose.image.yaml -f compose.candidate.yaml)
tmp=$(mktemp -d)
cleanup() {
  status=$?
  if (( status )); then "${compose[@]}" logs --no-color; fi
  "${compose[@]}" down --volumes
}
trap cleanup EXIT
"${compose[@]}" config --format json | python3 -c '
import json, os, sys
data = json.load(sys.stdin)["services"]
for name in ("app", "worker", "resources"):
    assert "build" not in data[name] and data[name]["image"] == os.environ["BANIRA_IMAGE"]
assert data["resources"]["networks"].keys() == {"resources"}
'
if [[ $variant == pg18 ]]; then "${compose[@]}" up -d --wait postgres; fi
"${compose[@]}" pull caddy
started=$(date +%s%N)
"${compose[@]}" up -d --no-build --wait --wait-timeout 150
startup_ns=$(( $(date +%s%N) - started ))
"${compose[@]}" exec -T app python - seed-program < "$root/scripts/lifecycle_fixture.py" > "$tmp/fixture.json"
jq -e '.fixture.submissions[0][3] == 300' "$tmp/fixture.json"
"${compose[@]}" exec -T app python /opt/banira/scripts/manage.py check-data
resources=$("${compose[@]}" ps -q resources)
mode=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/srv/homeworks"}}{{.RW}}{{end}}{{end}} {{.Config.User}}' "$resources")
test "$mode" = "false 10002:10001"
"${compose[@]}" exec -T resources sh -ec 'test -r /srv/homeworks && test ! -e /var/lib/banira/private/db.sqlite3 && test -z "${BANIRA_SECRET_KEY:-}" && test ! -S /var/run/docker.sock'
for service in app worker; do
  "${compose[@]}" exec -T "$service" sh -ec 'test ! -S /var/run/docker.sock'
  test "$("${compose[@]}" exec -T "$service" cat /opt/banira/release-version)" = "$version"
done
"${compose[@]}" exec -T app python - <<'PYTHON'
import ctypes, ctypes.util, sqlite3
assert sqlite3.sqlite_version_info >= (3, 55, 0), sqlite3.sqlite_version
assert not ctypes.util.find_library("minizip")
assert not hasattr(ctypes.CDLL("libz.so.1"), "zipOpenNewFileInZip4_64")
print("SQLite", sqlite3.sqlite_version, "libz without MiniZip")
PYTHON
worker=$("${compose[@]}" ps -q worker)
test "$(docker inspect --format '{{.Config.User}} {{.HostConfig.Memory}} {{.HostConfig.PidsLimit}}' "$worker")" = '10001:10001 2147483648 256'
"${compose[@]}" exec -T worker python - <<'PY'
from time import monotonic
from banira import create_app
from banira.sandbox import isolated_batch
with create_app().app_context():
    result, = isolated_batch("print(int(input()) * 2)", ["3\n"], monotonic() + 45)
    assert result.status == "ok" and result.stdout.strip() == "6"
PY
"${compose[@]}" exec -T app python - probe "$variant" "${4:-release}" < "$root/scripts/security/runtime_probe.py" > "$tmp/runtime.json"
"${compose[@]}" exec -T worker python - benchmark < "$root/scripts/security/runtime_probe.py" > "$tmp/worker.json"
port=$("${compose[@]}" port caddy 443)
port=${port##*:}
for attempt in {1..15}; do
  if "${compose[@]}" cp caddy:/data/caddy/pki/authorities/local/root.crt "$tmp/ca.crt"; then break; fi
  sleep 1
done
tls=(curl -fsS --max-time 15 --cacert "$tmp/ca.crt" --noproxy '*'
  --resolve "banira.test:$port:127.0.0.1" --resolve "banira-res.test:$port:127.0.0.1")
"${tls[@]}" -D "$tmp/headers" "https://banira.test:$port/api/v1/health"
tr -d '\r' < "$tmp/headers" | grep -Fxi 'strict-transport-security: max-age=31536000'
if grep -qi '^server:' "$tmp/headers"; then exit 1; fi
"${tls[@]}" "https://banira.test:$port/lite.html" | grep '/assets/'
"${tls[@]}" "https://banira-res.test:$port/sdk/banira.js" -o "$tmp/sdk.js"
grep -Fq 'BANIRA_PARENT_ORIGIN__="https://banira.test"' "$tmp/sdk.js"
if [[ $variant == pg18 ]]; then
  "${compose[@]}" exec -T app pg_dump --version | grep -E 'PostgreSQL\) 18\.'
  "${compose[@]}" stop worker resources app
  "${compose[@]}" exec -T postgres createdb -U banira banira_encrypted
  "${compose[@]}" run --rm --no-deps -T app sh -ec \
    'python /opt/banira/scripts/manage.py backup /tmp/fixture.zip >&2; cat /tmp/fixture.zip' > "$tmp/backup.zip"
  "${compose[@]}" exec -T postgres createdb -U banira banira_rehearsal
  "${compose[@]}" run --rm --no-deps -T \
    -e BANIRA_DATABASE_URL=postgresql://banira:ci-only@postgres:5432/banira_rehearsal \
    -e BANIRA_DATA_DIR=/tmp/rehearsal app sh -ec \
    'mkdir -p /tmp/rehearsal; cat > /tmp/restore.zip; python /opt/banira/scripts/manage.py restore --yes /tmp/restore.zip; python /opt/banira/scripts/manage.py check-data' < "$tmp/backup.zip"
else
  "${compose[@]}" stop worker resources app
fi
"${compose[@]}" run --rm --no-deps -T -v "$root/scripts/lifecycle_fixture.py:/tmp/fingerprint.py:ro" \
  app python - < "$root/scripts/security/rehearse.py" > "$tmp/rehearsal.json"
if [[ -n ${RUNTIME_REPORT:-} ]]; then
  jq -s --argjson startup_ns "$startup_ns" --argjson build_ns "${BUILD_NS:?}" \
    'add + {startup_ns:$startup_ns, build_ns:$build_ns}' \
    "$tmp/runtime.json" "$tmp/worker.json" "$tmp/rehearsal.json" > "$RUNTIME_REPORT"
fi
