#!/usr/bin/env bash
# The reference and candidate must consume the exact same source tarball.
set -euo pipefail
target=${1:?output directory}
case "$target" in
  release) tag=banira-candidate:local ;;
  reference)
    tag=banira-reference:local
    mkdir reference
    cp "release/banira-$VERSION.tar.gz"{,.sha256} reference/
    ;;
  *) exit 2 ;;
esac
cd "$target"
sha256sum -c "banira-$VERSION.tar.gz.sha256"
tar -xzf "banira-$VERSION.tar.gz"
if [[ $target == reference ]]; then
  for file in Dockerfile Dockerfile.dockerignore; do
    expected=$(jq -er --arg file "$file" '.[$file]' ../scripts/security/benchmark.json)
    [[ $expected =~ ^[0-9a-f]{64}$ ]]
    printf '%s  %s\n' "$expected" "../recipe/$file" | sha256sum --check
    cp "../recipe/$file" "banira-$VERSION/deploy/$file"
  done
fi
test "$(docker version --format '{{.Server.Arch}}')" = "$ARCH"
docker version --format '{{.Server.Version}}'
docker compose version
case "$VARIANT" in base) pg="" ;; pg18) pg=18 ;; *) exit 2 ;; esac
epoch=$(git log -1 --format=%ct)
builder="banira-$target-candidate"
docker buildx create --driver docker-container --name "$builder"
started=$(date +%s%N)
docker buildx build --builder "$builder" --platform "linux/$ARCH" --provenance=false \
  --output "type=oci,oci-mediatypes=true,compression=gzip,dest=oci.tar" \
  --output "type=docker,dest=candidate.tar" \
  -t "$tag" -f "banira-$VERSION/deploy/Dockerfile" \
  --build-arg "BANIRA_VERSION=$VERSION" --build-arg "BANIRA_SOURCE_COMMIT=$GITHUB_SHA" \
  --build-arg "SOURCE_DATE_EPOCH=$epoch" \
  --build-arg "POSTGRES_CLIENT_MAJOR=$pg" "banira-$VERSION"
export BUILD_NS=$(( $(date +%s%N) - started ))
docker load --input candidate.tar
python3 ../scripts/bundle_ci_candidate.py describe oci.tar "$ARCH" > "$VARIANT-$ARCH.json"
RUNTIME_REPORT="$PWD/runtime.json" bash ../scripts/release_image_smoke.sh "$PWD/banira-$VERSION" "$VERSION" "$VARIANT" "$target"
