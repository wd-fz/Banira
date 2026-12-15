#!/usr/bin/env bash
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
database=${1:-sqlite}
native=${2:-}
migrate=${3:-}
case "$database" in sqlite|postgresql) ;; *) exit 2 ;; esac
stage=$(mktemp -d)
project="banira-rust-baseline-${GITHUB_RUN_ID:-$$}-$database"
root="$stage/instance"
bundle="$stage/banira-v0.3.0.tar.gz"
manifest="$repo/deploy/rust/tests/fixtures/v0.3.0-manifest.json"
golden="$repo/deploy/rust/tests/fixtures/v0.3.0-contract.json"
app=banira-baseline.test
resource='resource-baseline.test'
export NO_PROXY="$app,$resource,localhost,127.0.0.1,${NO_PROXY:-}"
cleanup() {
  local result=$?
  set +e
  if [[ -n ${unit:-} ]]; then
    systemctl --user stop "$unit"
    systemctl --user disable "$unit"
  fi
  if (( result )); then docker ps -a --filter "label=com.docker.compose.project=$project"; fi
  ids=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
  if [[ -n $ids ]]; then xargs -r docker rm -f <<< "$ids" >/dev/null; fi
  volumes=$(docker volume ls -q --filter "label=com.docker.compose.project=$project")
  if [[ -n $volumes ]]; then xargs -r docker volume rm <<< "$volumes" >/dev/null; fi
  networks=$(docker network ls -q --filter "label=com.docker.compose.project=$project")
  if [[ -n $networks ]]; then xargs -r docker network rm <<< "$networks" >/dev/null; fi
  if [[ $database == postgresql ]]; then docker rm -fv "$project-pg" >/dev/null; fi
  rm -rf "$stage"
  exit "$result"
}
trap cleanup EXIT
if [[ $migrate == migrate ]]; then
  sudo loginctl enable-linger "$(id -un)"
  XDG_RUNTIME_DIR=/run/user/$(id -u)
  export XDG_RUNTIME_DIR
  export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
  export XDG_CONFIG_HOME="$stage/xdg"
  for _ in {1..20}; do
    if systemctl --user is-system-running >/dev/null 2>&1; then break; fi
    sleep 1
  done
fi
mkdir -p "$root/config"
curl -fsSL --proto '=https' --retry 2 \
  https://github.com/wd-fz/Banira/releases/download/v0.3.0/banira-v0.3.0.tar.gz -o "$bundle"
jq -er '.archive.sha256' "$manifest" | xargs -I '{}' printf '%s  %s\n' '{}' "$bundle" | sha256sum -c -
tar --no-same-owner -xzf "$bundle" -C "$stage"
old=(python3 "$stage/banira-v0.3.0/deploy/banira" --root "$root")
"${old[@]}" --help > "$stage/help"
jq -r '.commands[]' "$golden" | while IFS= read -r command; do grep -Eq "^[[:space:]]+${command}[[:space:]]" "$stage/help"; done
sed '/^{[$]BANIRA_.*HOST} {/a\    tls internal' "$stage/banira-v0.3.0/deploy/compose.Caddyfile" > "$root/config/compose.Caddyfile"
printf '127.0.0.1 %s %s\n' "$app" "$resource" | sudo tee -a /etc/hosts >/dev/null
pg_args=()
if [[ $database == postgresql ]]; then
  address=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
  docker run -d --user postgres --cap-drop=ALL --security-opt=no-new-privileges --name "$project-pg" -p "$address::5432" \
    -e POSTGRES_DB=banira -e POSTGRES_USER=banira -e POSTGRES_PASSWORD=banira-baseline-only postgres:18-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58
  for _ in {1..30}; do
    if docker exec "$project-pg" pg_isready -U banira -d banira; then break; fi
    sleep 1
  done
  printf 'BANIRA_DATABASE_URL=postgresql://banira:banira-baseline-only@%s/banira\n' \
    "$(docker port "$project-pg" 5432)" > "$stage/postgres.env"
  pg_args=(--pg-major 18 --env-file "$stage/postgres.env")
fi
install=(install --app-host "$app" --resource-host "$resource" --project "$project" --manifest "$manifest" --archive "$bundle" "${pg_args[@]}")
bash "$repo/scripts/wait_legacy_ports.sh"
"${old[@]}" "${install[@]}" > "$stage/installed.json"
app_id=$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=app)
caddy=$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=caddy)
for _ in {1..20}; do
  if docker cp "$caddy:/data/caddy/pki/authorities/local/root.crt" "$root/config/ca.pem" 2>/dev/null; then break; fi
  sleep 1
done
docker exec -i "$app_id" python - seed < "$repo/scripts/lifecycle_fixture.py" > "$stage/seed.json"
docker exec -i "$app_id" python - <<'PY'
from datetime import timedelta
from sqlalchemy import select
from banira import create_app
from banira.common import now
from banira.models import Assignment, AssignmentTarget, ScheduledPublication, db
with create_app().app_context():
    row = db.session.scalar(select(Assignment))
    classes = db.session.scalars(select(AssignmentTarget.class_id)).all()
    stamp = now()
    db.session.add(ScheduledPublication(
        id="1" * 32, owner_id=row.owner_id, version_id=row.version_id, title="Scheduled fixture", class_ids=classes,
        release_at=stamp + timedelta(days=3), deadline_at=stamp + timedelta(days=5),
        state="SCHEDULED", revision=1, created_at=stamp, updated_at=stamp,
    ))
    db.session.commit()
PY

check_keys() { jq -e --slurpfile golden "$golden" --arg field "$2" 'keys == $golden[0][$field]' "$1" >/dev/null; }
check_keys "$root/config/instance.json" settingsKeys
check_keys "$root/state/v0.3.0.json" releaseKeys
check_keys "$stage/installed.json" statusKeys
jq -e --arg p "$project" --slurpfile golden "$golden" \
  '(.volumes | keys) == $golden[0].volumes and all(.volumes | to_entries[]; .value == ($p + "_" + .key))' "$root/config/instance.json"
jq -e '.runningVersion == "v0.3.0" and .transaction.phase == "IDLE"' "$stage/installed.json"
test "$(stat -c %a "$root/config/instance.json")" = 600
test "$(readlink "$root/current")" = releases/v0.3.0
"${old[@]}" doctor --json | jq -e .ok
"${old[@]}" backup --json > "$stage/backup.json"
check_keys "$stage/backup.json" backupKeys
backup_id=$(jq -er .id "$stage/backup.json")
test "$(stat -c %a "$root/backups/$backup_id.zip")" = 600
"${old[@]}" status --json > "$stage/python.json"
if [[ -n $native ]]; then
  "$native" --root "$root" status --json > "$stage/rust.json"
  projection='del(.worker.lastHeartbeatAt)'
  diff -u <(jq -S "$projection" "$stage/python.json") <(jq -S "$projection" "$stage/rust.json")
  "$native" --root "$root" doctor --json | jq -e .ok
  "$native" --root "$root" backup --json > "$stage/rust-backup.json"
  check_keys "$stage/rust-backup.json" backupKeys
fi

XDG_CONFIG_HOME="$stage/xdg" "${old[@]}" agent install --yes
"${old[@]}" restart --yes > /dev/null
app_id=$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=app)
docker exec -i "$app_id" python - <<'PY'
import os
from datetime import UTC, datetime, timedelta
from banira_update_protocol import REQUEST_BYTES, request_name, timestamp, write_file
identity = "e" * 32
stamp = datetime.now(UTC)
message = {"schemaVersion": 1, "requestId": identity, "instanceId": os.environ["BANIRA_UPDATE_INSTANCE"],
           "action": "update", "actorId": "a" * 32, "notBefore": timestamp(stamp + timedelta(minutes=10)),
           "expiresAt": timestamp(stamp + timedelta(hours=1)), "expectedCurrentVersion": "v0.3.0",
           "expectedCurrentDigest": os.environ["BANIRA_RESOLVED_DIGEST"], "targetVersion": "v0.4.0",
           "reason": "synthetic compatibility test", "expectedRevision": None}
write_file(os.environ["BANIRA_UPDATE_REQUESTS"], request_name(identity, "update"), message, replace=False, limit=REQUEST_BYTES)
PY
"${old[@]}" agent once > "$stage/status.json"
ledger="$root/state/agent/eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee.json"
check_keys "$ledger" agentKeys
jq -e '.state == "PENDING_APPROVAL" and .revision == 1' "$ledger"
test "$(stat -c %a "$ledger")" = 600
test "$(stat -c %a "$root/bridge/status/status.json")" = 644
test "$(stat -c %a "$root/bridge/requests")" = 1777
if [[ $migrate == migrate ]]; then
  unit=$(basename "$XDG_CONFIG_HOME"/systemd/user/*.service)
  systemctl --user link "$XDG_CONFIG_HOME/systemd/user/$unit"
  systemctl --user daemon-reload
  systemctl --user start "$unit"
  cp "$ledger" "$stage/pending.json"
  "$native" --root "$root" upgrade-cli --yes
  "$root/bin/banira" --root "$root" status --json | jq -e '.runningVersion == "v0.3.0"'
  grep -q 'ExecStart=.*bin/banira' "$XDG_CONFIG_HOME/systemd/user/$unit"
  cmp "$stage/pending.json" "$ledger"
  systemctl --user is-active --quiet "$unit"
  "$native" --root "$root" upgrade-cli --restore-previous --yes
  grep -q 'ExecStart=.*python' "$XDG_CONFIG_HOME/systemd/user/$unit"
  cmp "$stage/pending.json" "$ledger"
  systemctl --user stop "$unit"
  "$native" --root "$root" upgrade-cli --yes
  if systemctl --user is-active --quiet "$unit"; then exit 1; fi
  "$native" --root "$root" upgrade-cli --restore-previous --yes
  if systemctl --user is-active --quiet "$unit"; then exit 1; fi
  cmp "$stage/pending.json" "$ledger"
  if [[ $database == sqlite ]]; then
    # A live unit that cannot emit a heartbeat must never commit a new CLI.
    override="$XDG_RUNTIME_DIR/systemd/user/$unit.d"
    mkdir -p "$override"
    printf '[Service]
ExecStart=
ExecStart=/usr/bin/sleep infinity
' > "$override/lost-heartbeat.conf"
    systemctl --user daemon-reload
    # Start the faulting unit directly. Launching the Python agent first races its project lock.
    systemctl --user start "$unit"
    systemctl --user is-active --quiet "$unit"
    pid=$(systemctl --user show --property=MainPID --value "$unit")
    for _ in {1..20}; do
      if grep -qx sleep "/proc/$pid/comm"; then break; fi
      sleep 0.1
    done
    grep -qx sleep "/proc/$pid/comm"
    if "$native" --root "$root" --json upgrade-cli --yes > "$stage/failure"; then exit 1; fi
    jq '{errorCode}' "$stage/failure"
    jq -e '.errorCode=="CLI_RECOVERY_REQUIRED"' "$stage/failure"
    rm "$override/lost-heartbeat.conf"
    systemctl --user daemon-reload
    "$native" --root "$root" upgrade-cli --resume --yes
    systemctl --user is-active --quiet "$unit"
    cmp "$stage/pending.json" "$ledger"
    systemctl --user stop "$unit"
  fi
fi
docker exec -i "$app_id" python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$stage/readback.json"
cmp "$stage/seed.json" "$stage/readback.json"
docker exec -i "$app_id" python - <<'PY'
from sqlalchemy import select
from banira import create_app
from banira.models import ScheduledPublication, db
with create_app().app_context():
    assert db.session.scalar(select(ScheduledPublication.state)) == "SCHEDULED"
PY
echo "Verified v0.3.0 $database contracts, scheduled work, snapshots, named volumes, agent ledger and trusted TLS"
