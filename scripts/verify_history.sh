#!/usr/bin/env bash
set -euo pipefail
umask 077
workspace=$(mktemp -d)
repo=$(cd "$(dirname "$0")/.." && pwd)
candidate=${1:-}
version=v0.2.0
archive="banira-$version.tar.gz"
project="banira-history-${GITHUB_RUN_ID:-$$}"
export BANIRA_APP_HOST=banira.test BANIRA_RESOURCE_HOST=banira-res.test
export BANIRA_SECRET_KEY="$(openssl rand -hex 32)" BANIRA_RESOURCE_KEY="$(openssl rand -hex 32)"
cd "$workspace"
curl -fsSL --retry 2 --proto '=https' "https://github.com/wd-fz/Banira/releases/download/$version/$archive" -o "$archive"
printf '%s  %s\n' 42525c2f942a626708180c203fef0b2ec922ac271f58051ad12f0dd91f5dd0e0 "$archive" | sha256sum -c -
tar --no-same-owner --same-permissions -xzf "$archive"
test "$(cat "banira-$version/release-version")" = "$version"
cd "banira-$version/deploy"
sed -i '/^{\$BANIRA_.*HOST} {/a\    tls internal' compose.Caddyfile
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
"${compose[@]}" up -d --build --wait --wait-timeout 120
"${compose[@]}" exec -T app python - seed < "$repo/scripts/lifecycle_fixture.py" > "$workspace/fixture.json"
"${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/readback.json"
cmp "$workspace/fixture.json" "$workspace/readback.json"
if [[ -f $repo/deploy/banira ]]; then
  # Exercise adoption while the real historical containers and volume are still running.
  printf 'BANIRA_APP_HOST=%s\nBANIRA_RESOURCE_HOST=%s\nBANIRA_SECRET_KEY=%s\nBANIRA_RESOURCE_KEY=%s\n' \
    "$BANIRA_APP_HOST" "$BANIRA_RESOURCE_HOST" "$BANIRA_SECRET_KEY" "$BANIRA_RESOURCE_KEY" > .env
  old_root=$(cd .. && pwd)
  cli=(python3 "$repo/deploy/banira" --root "$old_root")
  "${cli[@]}" adopt --project "$project" --dry-run
  test ! -e "$old_root/config/instance.json"
  "${cli[@]}" adopt --project "$project"
  "${cli[@]}" status --json | jq -e '.schema == "92530ab46fa1" and .runtime.database == "sqlite"'
  "${cli[@]}" backup --json | jq -e '.database == "sqlite" and (.sha256 | length == 64)'
  "${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/adopted.json"
  cmp "$workspace/fixture.json" "$workspace/adopted.json"
  if [[ -n $candidate ]]; then
    "${compose[@]}" cp caddy:/data/caddy/pki/authorities/local/root.crt "$old_root/config/ca.pem"
    "${cli[@]}" doctor | jq -e '.ok'
    bundle=("$candidate"/banira-*.tar.gz)
    release=(--manifest "$candidate/release-manifest.json" --archive "${bundle[0]}" --local-build)
    "${cli[@]}" update "${release[@]}" --dry-run | jq -e '.phase == "PREFLIGHT" and .dryRun'
    "${cli[@]}" update "${release[@]}" --yes | tee "$workspace/update.json" | jq -e '.phase == "SUCCEEDED" and .writesOpened'
    "${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/upgraded.json"
    cmp <(jq -S .fixture "$workspace/fixture.json") <(jq -S .fixture "$workspace/upgraded.json")
    backup_id=$(jq -er .backupId "$workspace/update.json")
    "${cli[@]}" rollback --backup "$backup_id" | jq -e '.trialPassed and (.applied | not)'
    "${cli[@]}" rollback --backup "$backup_id" --apply --yes | jq -e '.phase == "SUCCEEDED" and .applied'
    "${compose[@]}" exec -T app python - snapshot < "$repo/scripts/lifecycle_fixture.py" > "$workspace/restored.json"
    cmp "$workspace/fixture.json" "$workspace/restored.json"
    "${compose[@]}" exec -T caddy cat /data/caddy/pki/authorities/local/root.crt | cmp "$old_root/config/ca.pem" -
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
