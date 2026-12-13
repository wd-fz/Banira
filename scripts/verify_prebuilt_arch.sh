#!/usr/bin/env bash
# One disposable Arch Linux VM on GitHub's x86_64 KVM runner. No host trust changes.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
test -c /dev/kvm
sudo setfacl -m "u:$(id -un):rw" /dev/kvm
cp /usr/share/OVMF/OVMF_VARS_4M.fd "$work/vars.fd"
genisoimage -quiet -R -J -V BANIRA -o "$work/media.iso" dist-offline/
cd "$work"
# Update the official image and its signed SHA256 together.
version=20261201.633489
url=https://geo.mirror.pkgbuild.com/images/v$version/Arch-Linux-x86_64-cloudimg-$version.qcow2
curl -fsSL --retry 3 --proto '=https' --max-time 240 -o disk.qcow2 "$url"
echo '5f4797b16fa8a3eb8a0fcb1bb14ba779e5f229122a23c605715ad43a4d57f361  disk.qcow2' | sha256sum -c -
qemu-img resize disk.qcow2 18G
cat > meta <<'EOF'
instance-id: banira-arch
local-hostname: banira-arch
EOF
cat > user <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
exec >/dev/ttyS0 2>&1
trap 'echo "Arch acceptance exited with $?" ; systemctl poweroff --no-block' EXIT
source /etc/os-release
[[ "$ID" == arch ]]
echo "Provisioning $PRETTY_NAME, kernel $(uname -r)"
# Keep the booted kernel's modules available across the rolling upgrade.
cp -a "/usr/lib/modules/$(uname -r)" /root/booted
echo 'Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch' > /etc/pacman.d/mirrorlist
pacman -Syu --noconfirm --needed docker docker-compose ca-certificates p11-kit
if [[ ! -d /usr/lib/modules/$(uname -r) ]]; then mv /root/booted "/usr/lib/modules/$(uname -r)"; fi
systemctl start docker
docker version
docker compose version
test -z "$(docker images -q)"
mount -o ro LABEL=BANIRA /mnt
dev=$(ip -4 route show default | awk 'NR==1{print $5}')
# A socket can reactivate systemd-networkd. Detach only this guest's
# explicitly identified virtio NIC so neither DHCP nor IPv6 can return.
test "$(cat "/sys/class/net/$dev/address")" = 52:54:00:ba:51:01
device=$(readlink -f "/sys/class/net/$dev/device")
test "$(basename "$(readlink -f "$device/driver")")" = virtio_net
basename "$device" > "$device/driver/unbind"
disconnected() {
  ip -brief link
  ip -4 route show default
  ip -6 route show default
  test ! -e "/sys/class/net/$dev"
  test -z "$(ip -4 route show default)"
  test -z "$(ip -6 route show default)"
}
disconnected
echo '127.0.0.1 app.arch.test files.arch.test' >> /etc/hosts
cd /mnt
sha256sum -c ./*.tar.gz.sha256
mkdir /root/offline
tar xzf ./*.tar.gz -C /root/offline
cd /root
bash /root/offline/*/install.sh app.arch.test files.arch.test --listen-address 127.0.0.1 \
  --directory /root/banira --yes
# cloud-init may omit HOME. The installed CLI must resolve its own instance.
env -u HOME /root/banira/bin/banira doctor
env -u HOME /root/banira/bin/banira tls export-ca
set -x
untrusted=0
curl -sS --max-time 5 https://app.arch.test >/dev/null || untrusted=$?
test "$untrusted" = 60
install -Dm0644 /root/banira/config/ca.pem /etc/ca-certificates/trust-source/anchors/banira-test.crt
update-ca-trust
curl --fail -sS --max-time 10 https://app.arch.test/ -o /dev/null
curl -sS --max-time 10 https://files.arch.test/ -o /dev/null
disconnected
set +x
echo BANIRA_ARCH_OFFLINE_PASSED
EOF
cloud-localds seed.img user meta
timeout 16m qemu-system-x86_64 -machine q35,accel=kvm -cpu host -smp 2 -m 4096 \
  -display none -no-reboot -monitor none -serial stdio \
  -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
  -drive if=pflash,format=raw,file=vars.fd \
  -drive if=virtio,file=disk.qcow2,format=qcow2 \
  -drive if=virtio,file=seed.img,format=raw,readonly=on \
  -drive if=virtio,file=media.iso,format=raw,readonly=on \
  -nic user,model=virtio-net-pci,mac=52:54:00:ba:51:01 | tee vm.log
grep -q '^BANIRA_ARCH_OFFLINE_PASSED' vm.log
