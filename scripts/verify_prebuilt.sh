#!/usr/bin/env bash
# Run only on the disposable native runner. Both installs share a disconnected
# namespace and the host Docker daemon, but have distinct projects and DBs.
set -euo pipefail
export -n BANIRA_CI_RELEASE_TOKEN
cli=$(realpath "${1:?native CLI}")
arch=${2:?architecture}
variant=${3:?database variant}
database=sqlite
[[ $variant == base ]] || exit 2
(cd dist-offline && sha256sum --check ./*.tar.gz.sha256)
archive=$(realpath dist-offline/*.tar.gz)
receipt=$(realpath dist-offline/*.json)
jq -e --arg arch "$arch" --arg variant "$variant" '.arch==$arch and .variant==$variant' "$receipt"
while read -r digest; do
  if docker image inspect "$digest" >/dev/null 2>&1; then
    echo "Unexpected image in native acceptance runner: $digest" >&2
    exit 1
  fi
done < <(jq -r '.images[] | .platformDigest, .imageId' "$receipt")
BANIRA_CI_RELEASE_TOKEN="${BANIRA_CI_RELEASE_TOKEN:-}" \
  BANIRA_PREBUILT="$archive" BANIRA_OFFLINE_BASELINE=v0.5.0 \
  bash scripts/verify_experience_offline.sh "$cli" "$database" "$arch"
