#!/usr/bin/env bash
set -euo pipefail
db="${TRIVY_CACHE_DIR:?}/db"
scanner=$(trivy --version | awk '/^Version:/ {print $2}')
jq --arg sha "sha256:$(sha256sum "$db/trivy.db" | cut -d' ' -f1)" --arg scanner "$scanner" \
   '{version: .Version, updated: .UpdatedAt, sha256: $sha, scanner: $scanner}' "$db/metadata.json" > "${1:?}"
