#!/usr/bin/env bash
# GitHub-hosted Linux runners only. Older installers probe 0.0.0.0 and publish
# both ports from dockerd. Moving just the Docker client cannot isolate either.
set -euo pipefail
[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && $# -gt 0 ]] || exit 2
if ! command -v slirp4netns >/dev/null; then
  sudo apt-get -qq update
  sudo apt-get install -y --no-install-recommends slirp4netns
fi
work=$(sudo mktemp -d /var/tmp/banira-legacy-XXXXXXXX)
name=${work##*/}
socket="unix://$work/docker.sock"
net=(sudo ip netns exec "$name")
cleanup() {
  local status=$?
  set +e
  if (( status )); then
    sudo journalctl --no-pager -n 25 -u "$name-net" -u "$name-docker"
  fi
  sudo systemctl stop "$name-docker" "$name-net" 2>/dev/null
  sudo ip netns del "$name"
  sudo rm -rf -- "/etc/netns/$name" "$work"
  exit "$status"
}
trap cleanup EXIT
sudo chmod 711 "$work"
sudo ip netns add "$name"
sudo mkdir -p "/etc/netns/$name"
sudo cp /etc/hosts "/etc/netns/$name/hosts"
# User-mode networking keeps downloads on the runner's normal outbound path.
# No host port publishing, changes to the host firewall or daemon restart.
echo 'nameserver 10.0.2.3' | sudo tee "/etc/netns/$name/resolv.conf" >/dev/null
sudo systemd-run --collect --unit="$name-net" "$(command -v slirp4netns)" \
  --configure --disable-host-loopback --netns-type=path "/run/netns/$name" tap0
for _ in {1..50}; do
  if sudo ip -n "$name" route show default | grep -q 'dev tap0'; then break; fi
  sleep .2
done
sudo ip -n "$name" route show default | grep -q 'dev tap0'
sudo ip -n "$name" link set lo up

# A separate rootful engine keeps historical Compose, the original bindings
# and the real CLI port preflight intact. Its socket is local to this job.
echo '{}' | sudo tee "$work/daemon.json" >/dev/null
sudo systemd-run --collect --unit="$name-docker" -p Delegate=yes \
  "$(command -v ip)" netns exec "$name" "$(command -v dockerd)" \
  --config-file "$work/daemon.json" --host "$socket" --pidfile "$work/docker.pid" \
  --exec-root "$work/exec" --data-root "$work/data"
for _ in {1..60}; do
  if docker --host "$socket" info >/dev/null 2>&1; then break; fi
  sleep .5
done
test "$(docker --host "$socket" info --format '{{.DockerRootDir}}')" = "$work/data"
test "$(readlink /proc/self/ns/net)" != "$("${net[@]}" readlink /proc/self/ns/net)"
"${net[@]}" runuser -u "$(id -un)" -- env "PATH=$PATH" "HOME=$HOME" \
  "DOCKER_HOST=$socket" "LIFECYCLE_NATIVE=${LIFECYCLE_NATIVE:-}" \
  "GITHUB_RUN_ID=$GITHUB_RUN_ID" "$@"
