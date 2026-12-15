#!/usr/bin/env bash
# CI guest only. Never run these trust or network changes on a deployment host.
set -euo pipefail
trap 'echo "Debian guest failed at line $LINENO, status $?" >&2' ERR
test "$(cat /var/lib/cloud/data/instance-id)" = banira-debian
case "$(systemd-detect-virt)" in kvm|qemu) ;; *) exit 2 ;; esac
test "$(cat /etc/debian_version | cut -d. -f1)" = 13
dev=$(ip -4 route show default | awk 'NR==1{print $5}')
test "$(cat "/sys/class/net/$dev/address")" = 52:54:00:ba:52:01
export DEBIAN_FRONTEND=noninteractive
echo 'Installing trusted guest packages'
apt-get -o Acquire::Retries=3 update -qq
apt-get -o Acquire::Retries=3 install -y -qq ca-certificates curl jq openssl gnupg
install -m 0755 -d /etc/apt/keyrings
curl -fsSL --retry 3 --proto '=https' https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
test "$(gpg --show-keys --with-colons /etc/apt/keyrings/docker.asc | awk -F: '/^fpr:/{print $10;exit}')" = 9DC858229FC7DD38854AE2D88D81803C0EBFCD88
chmod 644 /etc/apt/keyrings/docker.asc
echo 'deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian trixie stable' >/etc/apt/sources.list.d/docker.list
apt-get -o Acquire::Retries=3 update -qq
apt-get -o Acquire::Retries=3 install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin
systemctl start docker
docker version
docker compose version
test -z "$(docker images -q)"
echo 'Disconnecting the guest'
device=$(readlink -f "/sys/class/net/$dev/device")
test "$(basename "$(readlink -f "$device/driver")")" = virtio_net
basename "$device" > "$device/driver/unbind"
disconnected() {
  test ! -e "/sys/class/net/$dev"
  test -z "$(ip -4 route show default)"
  test -z "$(ip -6 route show default)"
}
disconnected
export HOME=/root
umask 077
mkdir /root/lab
cd /root/lab
echo 'Checking both offline media'
for version in old new; do
  (cd "/mnt/$version" && sha256sum -c ./*.sha256)
  mkdir "$version"
  tar xzf /mnt/"$version"/*.tar.gz -C "$version" --strip-components=1
done
cli=$PWD/new/managed/banira-linux-amd64
"$cli" offline verify "$PWD/old" | jq -e '.verified and .version=="v0.5.1"'
"$cli" offline verify "$PWD/new" | jq -e '.verified'
# These isolated addresses are reachable from the two Caddy test containers.
ip addr add 10.203.0.1/32 dev lo
ip addr add 10.203.0.2/32 dev lo
cat >> /etc/hosts <<'EOF'
10.203.0.1 acme-staging-v02.api.letsencrypt.org acme-v02.api.letsencrypt.org ns.ingress.test
10.203.0.2 api.cloudflare.com
127.0.0.1 app.ingress.test files.ingress.test
EOF
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 1 -subj /CN=Fixture-Root \
  -addext 'basicConstraints=critical,CA:TRUE' -out ca.crt -keyout ca.key
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=Fixture -out server.csr -keyout server.key
echo 'subjectAltName=IP:127.0.0.1,DNS:acme-v02.api.letsencrypt.org,DNS:acme-staging-v02.api.letsencrypt.org,DNS:api.cloudflare.com' > extensions
openssl x509 -req -in server.csr -days 1 -CA ca.crt -CAkey ca.key -CAcreateserial -extfile extensions -out server.pem
install -m 0644 ca.crt /usr/local/share/ca-certificates/fixture.crt
update-ca-certificates
cat > pebble.json <<'EOF'
{"pebble":{"listenAddress":"127.0.0.1:14000","managementListenAddress":"127.0.0.1:15000",
"certificate":"/root/lab/server.pem","privateKey":"/root/lab/server.key","httpPort":80,"tlsPort":443}}
EOF
echo 'Starting isolated DNS and ACME'
BANIRA_DISCONNECTED_GUEST=1 /mnt/lab.test -test.run '^TestRestrictedGuest$' -test.timeout 20m >fixture.log 2>&1 &
server=$!
PEBBLE_VA_NOSLEEP=1 PEBBLE_WFE_NONCEREJECT=0 PEBBLE_AUTHZREUSE=0 /mnt/pebble -config pebble.json -dnsserver 10.203.0.1:53 >pebble.log 2>&1 &
curl -fsS --retry 12 --retry-connrefused https://127.0.0.1:15000/roots/0 -o root.pem
install -m 0644 root.pem /usr/local/share/ca-certificates/pebble.crt
update-ca-certificates
curl -fsS https://acme-staging-v02.api.letsencrypt.org/directory | jq -e '.newOrder|startswith("https://acme-staging-v02.api.letsencrypt.org/")'
# Trust the guest CA only in the test proxy. No change to production images, templates or CLI.
cat > test.yaml <<'EOF'
services:
  caddy:
    extra_hosts:
      - "api.cloudflare.com=10.203.0.2"
      - "acme-staging-v02.api.letsencrypt.org=10.203.0.1"
      - "acme-v02.api.letsencrypt.org=10.203.0.1"
      - "ns.ingress.test=10.203.0.1"
    dns: [10.203.0.1]
    environment:
      SSL_CERT_FILE: /test/ca.crt
    volumes:
      - /root/lab/ca.crt:/test/ca.crt:ro
EOF
chmod 644 ca.crt
mkdir tools
cat > tools/docker <<'WRAPPER'
#!/bin/bash
set -eu
for arg in "$@"; do
  case "$arg" in build|buildx|pull) touch /root/lab/forbidden; exit 87 ;; esac
done
if [[ $1 == compose && $2 == --project-name ]]; then
  shift
  options=()
  while [[ $1 == -f || $1 == --project-name || $1 == --project-directory || $1 == --env-file ]]; do
    options+=("$1" "$2")
    shift 2
  done
  exec /usr/bin/docker compose "${options[@]}" -f /root/lab/test.yaml "$@"
fi
exec /usr/bin/docker "$@"
WRAPPER
chmod +x tools/docker
export PATH="$PWD/tools:$PATH"
printf 'CF_API_TOKEN=synthetic-credential-without-external-access\n' > private.env
root=$PWD/instance
run=("$cli" --root "$root" --network-policy restricted)
args=(offline install "$PWD/old" --app-host app.ingress.test --resource-host files.ingress.test --project banira-mixed \
  --tls-mode dns --dns-provider cloudflare --dns-credentials "$PWD/private.env" --dns-staging --ca-file "$PWD/root.pem" \
  --dns-resolver 10.203.0.1 --dns-app-challenge-domain validation.ingress.test --dns-resource-challenge-domain validation.ingress.test \
  --disable-http --listen-address 127.0.0.1 --https-port 19443)
echo 'Testing restricted v0.5.1 installation'
# Explicit authorization for the isolated validation only.
"${run[@]}" "${args[@]}" --dry-run | jq -e '.tlsMode=="dns"'
test ! -e "$root/config/instance.json"
"${run[@]}" "${args[@]}" --yes > install.json
jq -e '.certificateReady and .runningVersion=="v0.5.1"' install.json
identity() {
  for host in app files; do
    openssl s_client -connect 127.0.0.1:19443 -servername "$host.ingress.test" -verify_hostname "$host.ingress.test" \
      -verify_return_error -CAfile root.pem </dev/null 2>/dev/null | openssl x509 -fingerprint -sha256 -noout
  done
  sha256sum "$root/config/dns/credentials.env" "$root/config/.env" "$root/config/ingress.json"
  docker volume ls --filter label=com.docker.compose.project=banira-mixed -q | sort
  local accounts
  accounts=$(docker exec banira-mixed-caddy-1 sh -c 'find /data/caddy/acme -name "*.key" -exec sha256sum {} \;' | sort)
  test -n "$accounts"
  printf '%s\n' "$accounts"
}
identity > before
if "$cli" --root "$root" --network-policy offline offline upgrade "$PWD/new" --dry-run > rejected; then exit 1; fi
jq -e '.errorCode=="OFFLINE_ACME_UNAVAILABLE"' rejected
echo 'Testing restricted upgrade and continuity'
bash new/install.sh --directory "$root" --network-policy restricted --upgrade --dry-run | jq -e '.phase=="PREFLIGHT"'
bash new/install.sh --directory "$root" --network-policy restricted --upgrade --yes | jq -e '.phase=="SUCCEEDED"'
"${run[@]}" doctor > health.json
jq -e '.ok and .checks.tls.ok and .ingressReadiness.state=="verified"' health.json
identity > after
cmp before after
if grep -q 'synthetic-credential' install.json health.json; then exit 1; fi
test ! -f forbidden
disconnected
# Exercise the public ACME path in the same disconnected lab after the DNS migration.
# A distinct project and empty volume require new ACME accounts and certificates.
docker ps -aq --filter label=com.docker.compose.project=banira-mixed | xargs -r docker rm -f
echo 'Testing default public ACME ports'
bash new/install.sh app.ingress.test files.ingress.test --directory "$PWD/public" --project banira-http \
  --listen-address 127.0.0.1 --network-policy restricted --tls-mode public --yes > public.json
jq -e '.certificateReady' public.json
"$cli" --root "$PWD/public" --network-policy restricted doctor | jq -e '.ok and .checks.tls.ok'
test ! -f forbidden
disconnected
touch finish
wait "$server"
echo BANIRA_DEBIAN_RESTRICTED_PASSED
