#!/usr/bin/env bash
# Only a change to the reviewed reference record requests a paired benchmark.
set -euo pipefail
base=${1:?PR base}
record=scripts/security/benchmark.json
[[ $base =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]]
git rev-parse --verify "$base^{commit}" >/dev/null
if git diff --quiet "$base" HEAD -- "$record"; then exit 0; fi
revision=$(jq -er '.commit' "$record")
[[ $revision =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]]
git merge-base --is-ancestor "$revision" HEAD
mkdir recipe
for path in Dockerfile Dockerfile.dockerignore; do
  git show "$revision:deploy/$path" > "recipe/$path"
  hash=$(jq -er --arg path "$path" '.[$path]' "$record")
  [[ $hash =~ ^[0-9a-f]{64}$ ]]
  printf '%s  %s\n' "$hash" "recipe/$path" | sha256sum --check
done
echo "paired=true" >> "$GITHUB_OUTPUT"
