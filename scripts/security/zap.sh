#!/usr/bin/env bash
# Only request known, read-only endpoints on an ephemeral Docker-internal network.
set -euo pipefail
zap=ghcr.io/zaproxy/zaproxy:stable@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c
net="banira-zap-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
tmp=$(mktemp -d)
cleanup() {
  docker rm -f "$net" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  sudo rm -rf "$tmp"
}
trap cleanup EXIT
docker pull "$zap"
docker network create --internal "$net" >/dev/null
export BANIRA_SECRET_KEY="$(openssl rand -hex 32)" BANIRA_RESOURCE_KEY="$(openssl rand -hex 32)"
docker run --rm -d --name "$net" --network "$net" --network-alias school.test \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -e BANIRA_SECRET_KEY -e BANIRA_RESOURCE_KEY -e BANIRA_APP_ORIGIN=http://school.test:5000 \
  -e BANIRA_RESOURCE_ORIGIN=http://resources.test:5001 -e BANIRA_DATA_DIR=/tmp/school \
  banira-candidate:local sh -ec 'python /opt/banira/scripts/manage.py db upgrade && exec gunicorn --bind 0.0.0.0:5000 wsgi:app' >/dev/null
for i in {1..30}; do
  if docker exec "$net" python -c 'import urllib.request; urllib.request.urlopen("http://school.test:5000/api/v1/health", timeout=2)' 2>/dev/null; then break; fi
  sleep 1
done
cat > "$tmp/plan.yaml" <<'PLAN'
env:
  contexts:
    - name: synthetic
      urls: ["http://school.test:5000"]
  parameters:
    failOnError: true
    progressToStdout: true
jobs:
  - type: passiveScan-config
    parameters:
      scanOnlyInScope: true
  - type: requestor
    requests:
      - url: http://school.test:5000/
        responseCode: 200
      - url: http://school.test:5000/api/v1/health
        responseCode: 200
      - url: http://school.test:5000/api/v1/auth/csrf
        responseCode: 200
  - type: passiveScan-wait
    parameters:
      maxDuration: 3
  - type: report
    parameters:
      template: traditional-json
      reportDir: /zap/wrk
      reportFile: private.json
  - type: exitStatus
    parameters:
      errorLevel: High
      warnLevel: High
PLAN
# The official image runs with UID 1000. Only this temporary directory is shared.
sudo chown -R 1000:1000 "$tmp"
docker run --rm --network "$net" --cap-drop ALL --security-opt no-new-privileges \
  -v "$tmp:/zap/wrk:rw" "$zap" zap.sh -cmd -silent -autorun /zap/wrk/plan.yaml
sudo jq -e '[.site[] | select(.["@host"]=="school.test")]|length>0' "$tmp/private.json"
sudo jq -r '.site[].alerts[] | [.pluginid,.riskdesc,.name,.count] | @tsv' "$tmp/private.json" >> "$GITHUB_STEP_SUMMARY"
