#!/usr/bin/env bash
# Record CLI assets in a companion manifest so historical v1 release readers keep working.
set -euo pipefail
version=${1:?release tag}
commit=${2:?source commit}
cd "${3:?asset directory}"
for arch in amd64 arm64; do sha256sum --check "banira-linux-$arch.sha256"; done
jq -n --arg version "$version" --arg commit "$commit" \
  --arg amd64 "$(cut -d ' ' -f1 banira-linux-amd64.sha256)" \
  --arg arm64 "$(cut -d ' ' -f1 banira-linux-arm64.sha256)" \
  --argjson amd64_size "$(wc -c < banira-linux-amd64)" \
  --argjson arm64_size "$(wc -c < banira-linux-arm64)" \
  '{schemaVersion:1,version:$version,sourceCommit:$commit,linux:{
    amd64:{name:"banira-linux-amd64",sha256:$amd64,size:$amd64_size},
    arm64:{name:"banira-linux-arm64",sha256:$arm64,size:$arm64_size}
  }}' > cli-manifest.json
jq -n --arg version "$version" --arg commit "$commit" \
  '{schemaVersion:1, version:$version, sourceCommit:$commit, minimumCli:"v0.7.0-0",
    recommendedCli:$version, agentProtocol:{minimum:1,maximum:1}}' > compatibility.json
