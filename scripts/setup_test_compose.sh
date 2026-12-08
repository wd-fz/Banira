#!/usr/bin/env bash
# Install the tested minimum version into the runner's own Docker CLI plugin directory.
set -euo pipefail
case "$(uname -m)" in
  x86_64) arch=x86_64; sha=dba9d98e1ba5bfe11d88c99b9bd32fc4a0624a30fafe68eea34d61a3e42fd372 ;;
  aarch64) arch=aarch64; sha=d26373b19e89160546d15407516cc59f453030d9bc5b43ba7faf16f7b4980137 ;;
  *) exit 1 ;;
esac
dir="${DOCKER_CONFIG:-$HOME/.docker}/cli-plugins"
mkdir -p "$dir"
download=$(mktemp "$dir/.compose.XXXXXX")
trap 'rm -f "$download"' EXIT
curl --fail --silent --show-error --location --proto '=https' --retry 2 \
  "https://github.com/docker/compose/releases/download/v2.40.3/docker-compose-linux-$arch" -o "$download"
printf '%s  %s\n' "$sha" "$download" | sha256sum -c -
chmod 755 "$download"
mv "$download" "$dir/docker-compose"
docker compose version
docker version --format '{{.Server.Version}} {{.Server.Arch}}'
docker info --format '{{json .DriverStatus}}'
