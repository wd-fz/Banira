#!/usr/bin/env bash
set -euo pipefail
umask 077
workspace=$(mktemp -d)
repo=$(cd "$(dirname "$0")/.." && pwd)
candidate=${1:-}
database=${2:-sqlite}
[[ $database == sqlite ]] || exit 2
web_candidate=${3:-}
version=v0.2.0
archive="banira-$version.tar.gz"
project="banira-history-${GITHUB_RUN_ID:-$$}-$database"
export BANIRA_APP_HOST=banira.test BANIRA_RESOURCE_HOST=banira-res.test
BANIRA_SECRET_KEY="$(openssl rand -hex 32)"
BANIRA_RESOURCE_KEY="$(openssl rand -hex 32)"
export BANIRA_SECRET_KEY BANIRA_RESOURCE_KEY
cd "$workspace"
curl -fsSL --retry 2 --proto '=https' "https://github.com/wd-fz/Banira/releases/download/$version/$archive" -o "$archive"
printf '%s  %s\n' 42525c2f942a626708180c203fef0b2ec922ac271f58051ad12f0dd91f5dd0e0 "$archive" | sha256sum -c -
tar --no-same-owner --same-permissions -xzf "$archive"
test "$(cat "banira-$version/release-version")" = "$version"
cd "banira-$version/deploy"
sed -i '/^{[$]BANIRA_.*HOST} {/a\    tls internal' compose.Caddyfile
if [[ -n $candidate ]]; then
  printf '127.0.0.1 %s %s\n' "$BANIRA_APP_HOST" "$BANIRA_RESOURCE_HOST" | sudo tee -a /etc/hosts >/dev/null
  compose=(docker compose -p "$project" -f compose.yaml)
else
  cat > compose.history.yaml <<'YAML'
services:
  caddy:
    ports: !override
      - '127.0.0.1::443'
YAML
  compose=(docker compose -p "$project" -f compose.yaml -f compose.history.yaml)
fi
cleanup() {
  status=$?
  if [[ -n ${agent_pid:-} ]]; then
    kill "$agent_pid" 2>/dev/null || true
    wait "$agent_pid" 2>/dev/null || true
  fi
  if [[ -n $candidate && -n ${old_root:-} && -d $old_root/state ]]; then
    cat "$old_root/state/transaction.json" 2>/dev/null || true
    if [[ -f $old_root/config/compose.storage.yaml ]]; then
      docker compose -p "$project" -f compose.yaml -f "$old_root/config/compose.storage.yaml" down --volumes
    fi
  fi
  if (( status )); then "${compose[@]}" logs --no-color; fi
  "${compose[@]}" down --volumes
}
trap cleanup EXIT
if [[ -n $candidate ]]; then bash "$repo/scripts/wait_legacy_ports.sh"; fi
# If a bind fails during the image build, retry only that race. Never stop an unrelated process or
# change the ports, fixture, checks or timeout to get a passing migration.
if ! "${compose[@]}" up -d --build --wait --wait-timeout 120 2>&1 | tee "$workspace/startup.log"; then
  if [[ -z $candidate ]] || ! grep -Eq 'failed to bind host port .*:443/tcp: address already in use' "$workspace/startup.log"; then
    exit 1
  fi
  # A partially bound proxy can retain a stale port mapping after a failed start.
  # Recreate only this fixture's proxy, retaining the volumes and all original bindings.
  "${compose[@]}" rm -fs caddy
  bash "$repo/scripts/wait_legacy_ports.sh"
  "${compose[@]}" up -d --no-build --wait --wait-timeout 120
fi
"${compose[@]}" exec -T app python - seed < "$repo/scripts/lifecycle_fixture.py" > "$workspace/fixture.json"
"${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/readback.json"
cmp "$workspace/fixture.json" "$workspace/readback.json"
if [[ -f $repo/deploy/tests/fixtures/v0.3.0-launcher.py ]]; then
  # Exercise adoption while the real historical containers and volume are still running.
  printf 'BANIRA_APP_HOST=%s\nBANIRA_RESOURCE_HOST=%s\nBANIRA_SECRET_KEY=%s\nBANIRA_RESOURCE_KEY=%s\n' \
    "$BANIRA_APP_HOST" "$BANIRA_RESOURCE_HOST" "$BANIRA_SECRET_KEY" "$BANIRA_RESOURCE_KEY" > .env
  old_root=$(cd .. && pwd)
  if [[ -n ${LIFECYCLE_NATIVE:-} ]]; then
    cli=("$LIFECYCLE_NATIVE" --root "$old_root")
  else
    cli=(python3 "$repo/deploy/tests/fixtures/v0.3.0-launcher.py" --root "$old_root")
  fi
  "${cli[@]}" adopt --project "$project" --dry-run
  test ! -e "$old_root/config/instance.json"
  "${cli[@]}" adopt --project "$project"
  "${cli[@]}" status --json | jq -e --arg database "$database" '.schema == "92530ab46fa1" and .runtime.database == $database'
  "${cli[@]}" backup --json | jq -e --arg database "$database" '.database == $database and (.sha256 | length == 64)'
  "${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/adopted.json"
  cmp "$workspace/fixture.json" "$workspace/adopted.json"
  if [[ -n $candidate ]]; then
    "${compose[@]}" cp caddy:/data/caddy/pki/authorities/local/root.crt "$old_root/config/ca.pem"
    "${cli[@]}" doctor | tee >(jq '{checks}' >&2) | jq -e '.ok'
    bundle=("$candidate"/banira-*.tar.gz)
    release=(--manifest "$candidate/release-manifest.json" --archive "${bundle[0]}" --local-build)
    tag=$(jq -er .version "$candidate/release-manifest.json")
    build_local_image() {
      local target=$1 archive=$2
      tar --no-same-owner -xzf "$archive" -C "$workspace"
      docker build -f "$workspace/banira-$target/deploy/Dockerfile" \
        -t "banira-server:$target" "$workspace/banira-$target"
    }
    build_local_image "$tag" "${bundle[0]}"
    caddy=$(docker compose -f "$workspace/banira-$tag/deploy/compose.yaml" config --format json | jq -er '.services.caddy.image')
    docker pull "$caddy"
    release+=(--offline)
    "${cli[@]}" update "${release[@]}" --dry-run | jq -e '.phase == "PREFLIGHT" and .dryRun'
      "${compose[@]}" exec -T app python - <<'PY'
from sqlalchemy import select
from banira import create_app
from banira.common import now
from banira.models import LiveQuiz, User, db
with create_app().app_context():
    owner = db.session.scalar(select(User.id).where(User.username == "lifecycle-ci-teacher"))
    db.session.add(LiveQuiz(id="a"*32, owner_id=owner, title="Lifecycle CI",
                           state="LOBBY", revision=0, position=0, duration_seconds=45, allow_changes=True, created_at=now()))
    db.session.commit()
PY
      if "${cli[@]}" update "${release[@]}" --yes; then exit 1; fi
      "${cli[@]}" status | jq -e '.transaction.errorCode == "TEACHING_WINDOW" and .transaction.phase == "FAILED_SAFE"'
      "${compose[@]}" exec -T app python - <<'PY'
from banira import create_app
from banira.models import LiveQuiz, db
with create_app().app_context():
    db.session.delete(db.session.get(LiveQuiz, "a"*32))
    db.session.commit()
PY
    cp -p "${bundle[0]}" "$workspace/corrupt.tar.gz"
    printf 'corrupt' >> "$workspace/corrupt.tar.gz"
    if "${cli[@]}" update "${release[@]}" --archive "$workspace/corrupt.tar.gz" --yes; then exit 1; fi
    "${cli[@]}" status --json | jq -e '.transaction.phase == "FAILED_SAFE" and .desiredVersion == "v0.2.0"'
      # Inject one command failure in the test harness; every other Docker call runs against the real project.
      real_docker=$(command -v docker)
      mkdir "$workspace/test-bin"
      cat > "$workspace/test-bin/docker" <<'SH'
#!/usr/bin/env bash
for arg in "$@"; do
  if [[ $arg == *'manage.py backup /tmp/banira-backup.zip'* ]]; then exit 26; fi
done
exec "$LIFECYCLE_TEST_REAL_DOCKER" "$@"
SH
      chmod 700 "$workspace/test-bin/docker"
      if PATH="$workspace/test-bin:$PATH" LIFECYCLE_TEST_REAL_DOCKER="$real_docker" \
        "${cli[@]}" update "${release[@]}" --yes; then exit 1; fi
      "${cli[@]}" status --json | jq -e '.transaction.phase == "FAILED_SAFE" and .transaction.errorCode == "DOCKER_COMMAND_FAILED"'
      "${cli[@]}" doctor | jq -e '.ok'
    "${cli[@]}" update "${release[@]}" --yes | tee "$workspace/update.json" | jq -e '.phase == "SUCCEEDED" and .writesOpened'
    "${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/upgraded.json"
    cmp <(jq -S .fixture "$workspace/fixture.json") <(jq -S .fixture "$workspace/upgraded.json")
    backup_id=$(jq -er .backupId "$workspace/update.json")
    if [[ -n $web_candidate ]]; then
      web_tag=$(jq -er .version "$web_candidate/release-manifest.json")
      web_archive="$web_candidate/banira-$web_tag.tar.gz"
      build_local_image "$web_tag" "$web_archive"
      "${compose[@]}" exec -T app python - <<'PY'
from werkzeug.security import generate_password_hash
from banira import create_app
from banira.models import User, db
with create_app().app_context():
    db.session.add(User(username="lifecycle-ci-admin", username_key="lifecycle-ci-admin", display_name="CI Admin",
                        role="admin", password_hash=generate_password_hash("Synthetic-maintenance-ci-account-only"),
                        must_change_password=False))
    db.session.commit()
PY
      XDG_CONFIG_HOME="$workspace/xdg" "${cli[@]}" agent install --yes --offline-local-build \
        --offline-manifest "$web_candidate/release-manifest.json" --offline-archive "$web_archive"
      "${cli[@]}" restart --yes
      "${compose[@]}" exec -T app sh -ec 'test -w /run/banira-update/requests && test ! -w /run/banira-update/status && test ! -S /var/run/docker.sock'
      for service in worker resources; do
        "${compose[@]}" exec -T "$service" sh -ec 'test ! -e /run/banira-update && test ! -S /var/run/docker.sock'
      done
      "${cli[@]}" agent run > "$workspace/agent.log" 2>&1 &
      agent_pid=$!
      for _ in {1..20}; do
        if test -s "$old_root/bridge/status/status.json"; then break; fi
        sleep 1
      done
      "${compose[@]}" stop app
      before=$(jq -er .at "$old_root/bridge/status/heartbeat.json")
      for _ in {1..15}; do
        if [[ $(jq -er .at "$old_root/bridge/status/heartbeat.json") != "$before" ]]; then break; fi
        sleep 1
      done
      test "$(jq -er .at "$old_root/bridge/status/heartbeat.json")" != "$before"
      timeout 120 "${compose[@]}" start app
      curl -fsS --cacert "$old_root/config/ca.pem" --noproxy '*' --max-time 5 \
        --retry 20 --retry-delay 2 --retry-max-time 90 --retry-connrefused \
        "https://$BANIRA_APP_HOST/api/v1/health" >/dev/null
      python3 "$repo/scripts/verify_update_bridge.py" "$old_root" "https://$BANIRA_APP_HOST" "$web_tag"
      kill "$agent_pid"
      wait "$agent_pid" || true
      agent_pid=''
    fi
    "${cli[@]}" rollback --backup "$backup_id" | jq -e '.trialPassed and (.applied | not)'
    "${cli[@]}" rollback --backup "$backup_id" --apply --yes | jq -e '.phase == "SUCCEEDED" and .applied'
    "${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/restored.json"
    cmp "$workspace/fixture.json" "$workspace/restored.json"
    "${compose[@]}" exec -T caddy cat /data/caddy/pki/authorities/local/root.crt | cmp "$old_root/config/ca.pem" -
      # The legacy image remains installed while an isolated candidate process fails to start.
      cat > "$old_root/config/compose.host.yaml" <<'YAML'
services:
  app:
    command: [python, /opt/banira/scripts/manage.py, db, upgrade, ci_missing_revision]
    restart: 'no'
YAML
      failure="$workspace/migration-failed.json"
      if "${cli[@]}" update "${release[@]}" --yes > "$failure"; then exit 1; fi
      jq -e '.phase == "RECOVERY_REQUIRED" and (.writesOpened | not)' "$failure"
      if "${cli[@]}" resume; then exit 1; fi
      test -f "$old_root/config/maintenance/enabled"
      rm "$old_root/config/compose.host.yaml"
      "${cli[@]}" rollback --backup "$(jq -er .backupId "$failure")" --apply --yes \
        | jq -e '.phase == "SUCCEEDED" and .applied'
      "${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/recovered.json"
      cmp "$workspace/fixture.json" "$workspace/recovered.json"
  fi
fi
python3 - "$workspace/fixture.json" <<'PY'
import json
import sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text())
assert data["schema"] == "92530ab46fa1"
assert len(data["fixture"]["accounts"]) == 2 and len(data["fixture"]["submissions"]) == 1
print("v0.2.0 fixture:", {name: len(rows) if isinstance(rows, list) else rows for name, rows in data["fixture"].items()})
PY
