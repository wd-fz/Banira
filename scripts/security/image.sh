#!/usr/bin/env bash
set -euo pipefail
image=${1:?image}
report=${2:?report}
# Public SBOM and vulnerability evidence never contain Trivy's secret matches.
trivy image --scanners vuln,license --format json --output "$report" --no-progress "$image"
if ! trivy image --scanners secret --exit-code 1 --no-progress --format json \
  --output "$RUNNER_TEMP/image-private.json" "$image"; then
  echo 'Image secret scan failed or requires private review.' >&2
  exit 1
fi
