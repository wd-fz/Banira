#!/usr/bin/env bash
# The test CA, provider and ACME directory exist only in a disposable guest.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
test -c /dev/kvm
sudo setfacl -m "u:$(id -un):rw" /dev/kvm
mkdir -p "$work/media/new" "$work/media/old"
cp dist-offline/*.tar.gz* "$work/media/new/"
name=banira-offline-v0.5.1-amd64.tar.gz
awk -v n="$name" '$2==n' deploy/rust/tests/fixtures/v0.5.1-offline.sha256 > "$work/media/old/$name.sha256"
curl -fsSL --proto '=https' --retry 3 --max-time 300 "https://github.com/wd-fz/Banira/releases/download/v0.5.1/$name" -o "$work/media/old/$name"
(cd "$work/media/old" && sha256sum -c ./*.sha256)
(cd deploy/caddy-dns
 export CGO_ENABLED=0 GOTOOLCHAIN=local
 go test -mod=readonly -c -o "$work/media/lab.test" .
 GOBIN="$work/media" go install github.com/letsencrypt/pebble/v2/cmd/pebble@v2.10.1)
cp scripts/verify_restricted_guest.sh "$work/media/guest.sh"
cd "$work"
genisoimage -quiet -R -J -V BANIRA -o media.iso media/
build=20261209-2687
curl -fsSL --proto '=https' --max-time 240 --retry 3 -o disk.qcow2 \
  "https://cloud.debian.org/images/cloud/trixie/$build/debian-13-genericcloud-amd64-$build.qcow2"
echo '5edd7292735159fc16780bd3a4316e35a3efd1cfd0bf4f8696ebb59142c764d793a4b274bbae704c7cf63b8de8dc8bff03ac8ec2c4f6e1d5e7bd0d13607afb9b  disk.qcow2' | sha512sum -c -
qemu-img resize disk.qcow2 18G
printf 'instance-id: banira-debian\nlocal-hostname: banira-debian\n' > meta
cat > user <<'GUEST'
#!/usr/bin/env bash
set -euo pipefail
# Keep package installation outside cloud-final and off the serial getty's tty.
cat >/root/verify-guest <<'VERIFY'
#!/usr/bin/env bash
set -euo pipefail
exec </dev/null >/dev/ttyS1 2>&1
echo 'Starting isolated Debian acceptance'
mount -o ro LABEL=BANIRA /mnt
exec bash /mnt/guest.sh
VERIFY
systemd-run --unit=banira-acceptance --no-block --property=After=cloud-final.service \
  --property=SuccessAction=poweroff --property=FailureAction=poweroff \
  --property=RuntimeMaxSec=20min /bin/bash /root/verify-guest
GUEST
cloud-localds seed.img user meta
timeout 24m qemu-system-x86_64 -machine q35,accel=kvm -cpu host -smp 2 -m 4096 \
  -display none -no-reboot -monitor none -serial file:boot.log -serial stdio \
  -drive if=virtio,file=disk.qcow2,format=qcow2 \
  -drive if=virtio,file=seed.img,format=raw,readonly=on \
  -drive if=virtio,file=media.iso,format=raw,readonly=on \
  -nic user,model=virtio-net-pci,mac=52:54:00:ba:52:01 | tee vm.log
grep -q '^BANIRA_DEBIAN_RESTRICTED_PASSED' vm.log
