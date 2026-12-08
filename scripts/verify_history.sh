#!/usr/bin/env bash
set -euo pipefail
umask 077
workspace=$(mktemp -d)
repo=$(cd "$(dirname "$0")/.." && pwd)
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
cat > compose.history.yaml <<'YAML'
services:
  caddy:
    ports: !override
      - '127.0.0.1::443'
YAML
compose=(docker compose -p "$project" -f compose.yaml -f compose.history.yaml)
cleanup() {
  status=$?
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
