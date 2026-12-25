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
cleanup() {
  local status=$?
  set +e
  if (( status )); then
    sudo journalctl --no-pager -n 25 -u "$name-net" -u "$name-docker"
  fi
  sudo systemctl stop "$name-docker" "$name-net" 2>/dev/null
  sudo ip netns del "$name"
  sudo rm -rf -- "$work"
  exit "$status"
}
trap cleanup EXIT
sudo chmod 711 "$work"
sudo ip netns add "$name"
sudo cp /etc/hosts "$work/hosts"
# Report real contention without logging process names or touching listeners.
if [[ -n $(ss -H -ltn '( sport = :80 or sport = :443 )') ]]; then
  echo 'Runner already has a listener on 80/443. Keeping both test ports inside the private network.'
fi
# User-mode networking keeps downloads on the runner's normal outbound path.
# No host port publishing, changes to the host firewall or daemon restart.
echo 'nameserver 10.0.2.3' | sudo tee "$work/resolv.conf" >/dev/null
sudo chmod 0644 "$work/hosts" "$work/resolv.conf"
sudo systemd-run --collect --unit="$name-net" "$(command -v slirp4netns)" \
  --configure --disable-host-loopback --netns-type=path "/run/netns/$name" tap0
for _ in {1..50}; do
  if sudo ip -n "$name" route show default | grep -q 'dev tap0'; then break; fi
  sleep .2
done
sudo ip -n "$name" route show default | grep -q 'dev tap0'
sudo ip -n "$name" link set lo up

# ip netns exec remounts /sys without the runner's cgroups. Join via systemd
# instead, and hide the host containerd socket so this engine starts its own.
echo '{}' | sudo tee "$work/daemon.json" >/dev/null
sudo systemd-run --collect --unit="$name-docker" -p Delegate=yes \
  -p "NetworkNamespacePath=/run/netns/$name" -p TemporaryFileSystem=/run/containerd \
  -p "BindPaths=$work/hosts:/etc/hosts" -p "BindReadOnlyPaths=$work/resolv.conf:/etc/resolv.conf" \
  "$(command -v dockerd)" --config-file "$work/daemon.json" --host "$socket" \
  --pidfile "$work/docker.pid" --exec-root "$work/exec" --data-root "$work/data"
for _ in {1..60}; do
  if docker --host "$socket" info >/dev/null 2>&1; then break; fi
  sudo systemctl is-active --quiet "$name-docker" || exit 1
  sleep .5
done
test "$(docker --host "$socket" info --format '{{.DockerRootDir}}')" = "$work/data"
pid=$(sudo systemctl show -p MainPID --value "$name-docker")
engine_net=$(sudo readlink "/proc/$pid/ns/net")
test "$(readlink /proc/self/ns/net)" != "$engine_net"
sudo nsenter --target "$pid" --mount --net runuser -u "$(id -un)" -- env -C "$PWD" "PATH=$PATH" "HOME=$HOME" \
  "DOCKER_HOST=$socket" "LIFECYCLE_NATIVE=${LIFECYCLE_NATIVE:-}" \
  "GITHUB_RUN_ID=$GITHUB_RUN_ID" "$@"
