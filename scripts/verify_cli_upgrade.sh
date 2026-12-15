#!/usr/bin/env bash
# Exercise the real published launcher. No Docker or business database is needed.
set -euo pipefail
umask 077
stage=$(mktemp -d)
cleanup() {
  if mountpoint -q "$stage/limited"; then sudo umount "$stage/limited"; fi
  rm -rf "$stage"
}
trap cleanup EXIT
export XDG_CONFIG_HOME="$stage/xdg"
root="$stage/instance"
mkdir -p "$root/bin" "$root/config" "$root/state"
native=$stage/candidate
cp "$1" "$native"
chmod 700 "$native"
bytes=$(stat -c %s "$native")
echo "Native candidate size: $bytes bytes"
test "$bytes" -le $((64*1024*1024))
# Reject oversized inputs before checksum comparison or candidate execution.

sha256sum "$native" > "$stage/new.sha256"
case $(uname -m) in
  x86_64) arch=amd64; expected=01d1c986403018076b6fbf3c7e9bd91f7bf274ebe5938e9eb682483962619bd0 ;;
  aarch64) arch=arm64; expected=a7b16194e714642c197a4dcb4f99c67fee419db96e1d5e58c72e16aaeaf162c4 ;;
  *) exit 1 ;;
esac
old="$stage/old"
curl --retry 3 --proto '=https' -fsSL "https://github.com/wd-fz/Banira/releases/download/v0.5.1/banira-linux-$arch" -o "$old"
echo "$expected  $old" | sha256sum -c -
installed="$root/bin/banira"
install -m 0700 "$old" "$installed"
project="banira-cli-test-$$"
jq -n --arg name "$project" '{instanceId:"1234567890abcdef1234567890abcdef",project:$name,requireAttestation:false,origins:{},volumes:{},database:"sqlite"}' > "$root/config/instance.json"
check() {
  local code=$1
  shift
  if "$@" > "$stage/result"; then exit 1; fi
  jq -e --arg code "$code" '.errorCode==$code' "$stage/result" || { cat "$stage/result"; exit 1; }
}
upgrade=("$native" --json --root "$root" upgrade-cli --network-policy offline)
local_args=(--from "$native" --checksum "$stage/new.sha256")
sha256sum "$old" > "$stage/bad.sha256"
truncate -s $((64*1024*1024+1)) "$stage/oversized"
check UNSAFE_FILE "${upgrade[@]}" --from "$stage/oversized" --checksum "$stage/bad.sha256" --yes
cmp "$old" "$installed"
check CLI_DIGEST_MISMATCH "${upgrade[@]}" --from "$native" --checksum "$stage/bad.sha256" --yes
check CLI_ATTESTED_VERSION_REQUIRED "${upgrade[@]}" "${local_args[@]}" --require-attestation --yes
cp "$native" "$stage/wrong"
printf '\000\000' | dd of="$stage/wrong" bs=1 seek=18 conv=notrunc status=none
sha256sum "$stage/wrong" > "$stage/wrong.sha256"
check CLI_PLATFORM "${upgrade[@]}" --from "$stage/wrong" --checksum "$stage/wrong.sha256" --yes
check CLI_VERSION_MISMATCH "${upgrade[@]}" "${local_args[@]}" --version v12.0.0 --yes
check INSTANCE_LOCKED flock "/tmp/banira-compose-$project.lock" "${upgrade[@]}" "${local_args[@]}" --yes
echo '{"phase":"MIGRATING"}' > "$root/state/transaction.json"
check TRANSACTION_ACTIVE "${upgrade[@]}" "${local_args[@]}" --yes
rm "$root/state/transaction.json"
"${upgrade[@]}" "${local_args[@]}" --dry-run | jq -e '.available and (.updated|not) and .current=="v0.5.1"'
cmp "$old" "$installed"
if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
  mkdir "$stage/limited"
  bytes=$(( $(stat -c %s "$native") + $(stat -c %s "$old") + 524288 ))
  sudo mount -t tmpfs -o "size=$bytes,uid=$(id -u),mode=0700" tmpfs "$stage/limited"
  cp -r "$root" "$stage/limited/instance"
  check DISK_SPACE "$native" --json --root "$stage/limited/instance" upgrade-cli --network-policy offline "${local_args[@]}" --yes
  cmp "$old" "$stage/limited/instance/bin/banira"
  sudo umount "$stage/limited"
fi
"${upgrade[@]}" --checksum "$stage/new.sha256" --yes | jq -e '.updated and .source=="external"'
cmp "$native" "$installed"
installed_cmd=("$installed" --json upgrade-cli --network-policy offline)
check NETWORK_POLICY_LOCAL_ONLY "${installed_cmd[@]}" --check
"${installed_cmd[@]}" "${local_args[@]}" --yes | jq -e '.available==false and .updated==false'
cmp "$old" "$root/bin/previous-cli/banira"
cp "$native" "$stage/wrong"
echo collision >> "$stage/wrong"
sha256sum "$stage/wrong" > "$stage/wrong.sha256"
check CLI_VERSION_COLLISION "${installed_cmd[@]}" --from "$stage/wrong" --checksum "$stage/wrong.sha256" --yes
check CLI_DOWNGRADE "${installed_cmd[@]}" --from "$old" --checksum "$stage/bad.sha256" --yes
"${installed_cmd[@]}" --restore-previous --yes | jq -e '.updated'
cmp "$installed" "$old"
# Kill during the durable cutover, then restart the trusted external program.
python3 - "$root" "${upgrade[@]}" "${local_args[@]}" --yes <<'PY'
import os, pathlib, subprocess, sys, time
root = pathlib.Path(sys.argv[1])
initial = (root/"bin/banira").stat().st_ino
with subprocess.Popen(sys.argv[2:]) as proc:
    end=time.monotonic()+90
    while proc.poll() is None and time.monotonic()<end:
        if (root/"bin/banira").stat().st_ino != initial:
            proc.kill()
            break
        time.sleep(.001)
    assert proc.wait() == -9
assert (root/"bin/.cli-transaction/change.json").is_file()
PY
check CLI_RECOVERY_REQUIRED "${upgrade[@]}" "${local_args[@]}" --yes
"${upgrade[@]}" --resume --yes | jq -e '.phase=="RECOVERED"'
cmp "$installed" "$old"
test ! -e "$root/bin/.cli-transaction"
"${upgrade[@]}" "${local_args[@]}" --yes | jq -e '.source=="file" and .updated'
cmp "$native" "$installed"
echo "Verified $arch CLI upgrade, interruption and restoration"
