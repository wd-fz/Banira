#!/usr/bin/env bash
# Read manifests as data only. No binaries or application code from releases run here.
set -euo pipefail
mkdir -p published-scans
gh api --paginate "repos/$GITHUB_REPOSITORY/releases" --jq '
  .[] | select(.draft==false and .prerelease==false) | .assets[]
  | select(.name=="release-manifest.json" or .name=="ingress-manifest.json")
  | [.id,.name]|@tsv' > "$RUNNER_TEMP/assets"
test -s "$RUNNER_TEMP/assets"
while read -r id name; do
  [[ $id =~ ^[0-9]+$ ]]
  gh api -H 'Accept: application/octet-stream' "repos/$GITHUB_REPOSITORY/releases/assets/$id" > "$RUNNER_TEMP/$id.json"
  jq -r 'if .images then (.images | .. | objects | select(has("platforms"))) else . end |
    .platforms | to_entries[] | [.key,.value] | @tsv' "$RUNNER_TEMP/$id.json" > "$RUNNER_TEMP/platforms"
  test -s "$RUNNER_TEMP/platforms"
  while read -r arch digest; do
    [[ $digest =~ ^sha256:[0-9a-f]{64}$ && $arch =~ ^(amd64|arm64)$ ]]
    echo "Scanning $name asset $id $arch $digest" >> "$GITHUB_STEP_SUMMARY"
    trivy image --image-src remote --platform "linux/$arch" --scanners vuln --format json --no-progress \
      --output "published-scans/$id-$arch-${digest#sha256:}.json" "ghcr.io/wd-fz/banira@$digest"
  done < "$RUNNER_TEMP/platforms"
done < "$RUNNER_TEMP/assets"
python3 scripts/security/gate.py --release --image published-scans/*.json
