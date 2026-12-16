#!/usr/bin/env bash
# Invoked inside the offline namespace before importing anything. Corrupt one
# input at a time and restore exactly its original bytes before acceptance.
set -euo pipefail
native=$1
package=$2
work=$3
shift 3
check=("$native" --root "$work/invalid" --json offline)
reject() {
  local code=$1
  shift
  if "$@" > "$work/negative.json"; then exit 1; fi
  jq -e --arg code "$code" '.errorCode==$code' "$work/negative.json" || {
    cat "$work/negative.json"
    exit 1
  }
}
archive=$(realpath "$package"/managed/banira-v*.tar.gz)
version=$(jq -er .version "$package/offline-manifest.json")
asset="banira-linux-$(jq -er .arch "$package/offline-manifest.json")"
layer=$(jq -er '.layers[0].digest|sub("^sha256:";"")' "$package/managed/application/platform.json")
files=("$archive" "$package/managed/application/blobs/sha256/$layer" "$package/managed/$asset")
if [[ -f $package/dns/ingress-provenance.jsonl ]]; then files+=("$package/dns/ingress-provenance.jsonl"); fi
for member in "${files[@]}"; do
  printf 'x' >> "$member"
  reject OFFLINE_DIGEST_MISMATCH "${check[@]}" verify "$package"
  if [[ $member == "$package/managed/$asset" ]]; then
    if bash "$package/install.sh" --dry-run >"$work/cli-log" 2>&1; then exit 1; fi
    grep -Fq 'SHA-256' "$work/cli-log"
  fi
  truncate -s -1 "$member"
done
printf 'extra\n' > "$package/undeclared"
reject UNEXPECTED_OFFLINE_FILE "${check[@]}" verify "$package"
rm "$package/undeclared"
mv "$package/README.md" "$work/manual"
reject OFFLINE_FILE_MISSING "${check[@]}" verify "$package"
mv "$work/manual" "$package/README.md"
mv "$package/offline-manifest.json" "$work/original"
jq '.arch="unsupported"' "$work/original" > "$package/offline-manifest.json"
reject WRONG_ARCHITECTURE "${check[@]}" verify "$package"
jq '.variant="unsupported"' "$work/original" > "$package/offline-manifest.json"
reject INVALID_OFFLINE_MANIFEST "${check[@]}" verify "$package"
mv "$work/original" "$package/offline-manifest.json"
reject OFFLINE_ACME_UNAVAILABLE "${check[@]}" install "$package" "$@" --dry-run --tls-mode dns
reject OFFLINE_ACME_UNAVAILABLE "${check[@]}" install "$package" "$@" --dry-run --tls-mode public
reject NETWORK_POLICY_CONFLICT "${check[@]}" install "$package" "$@" --offline --network-policy restricted --dry-run
reject DNS_PROVIDER_REQUIRED "${check[@]}" install "$package" "$@" --network-policy restricted --dry-run --tls-mode dns
reject DISK_SPACE "$native" --root "$work/small/instance" --json offline import "$package"
mkdir "$work/missing-docker"
for utility in dirname uname; do ln -s "$(command -v "$utility")" "$work/missing-docker/"; done
if PATH="$work/missing-docker" /bin/bash "$package/install.sh" --dry-run >"$work/dependency-log" 2>&1; then exit 1; fi
grep -Fq '请先安装 Docker' "$work/dependency-log"
reject DOCKER_COMMAND_FAILED env DOCKER_HOST=unix:///no-such-banira-socket "${check[@]}" import "$package"
# Hold a real port in the CLI namespace.
python3 - "$native" "$package" --root "$work/port" "$@" <<'PY'
import json, socket, subprocess, sys
with socket.socket() as listener:
    listener.bind(("0.0.0.0", 0))
    listener.listen()
    result = subprocess.run([sys.argv[1], "--json", "offline", "install", *sys.argv[2:],
                             "--dry-run", "--https-port", str(listener.getsockname()[1])],
                            capture_output=True, check=False)
    assert result.returncode == 3 and json.loads(result.stdout)["errorCode"] == "HTTPS_PORT_IN_USE", result.stdout
PY
echo "Rejected corrupted and incompatible prebuilt inputs for $version"
