#!/usr/bin/env bash
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
cli=$(realpath "${1:?Rust CLI}")
caddy=$(realpath "${2:?pinned DNS Caddy}")
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
providers=(alidns cloudflare huaweicloud tencentcloud)
"$caddy" list-modules | sed -n 's/^dns\.providers\.//p' > "$work/modules"
diff -u <(printf '%s\n' "${providers[@]}" banira_huaweicloud | sort) "$work/modules"
candidate=('app.ingress.test' 'files.ingress.test')
arguments=(--root "$work/instance" install --app-host "${candidate[0]}" --resource-host "${candidate[1]}"
  --listen-address 127.0.0.1 --https-port 18443 --disable-http --tls-mode dns
  --dns-resolver 1.1.1.1 --dns-staging --dns-propagation-timeout 45 --dry-run)

for provider in "${providers[@]}"; do
  case $provider in
    cloudflare) fields=(CF_API_TOKEN) ;;
    alidns) fields=(ALIYUN_ACCESS_KEY_ID ALIYUN_ACCESS_KEY_SECRET) ;;
    huaweicloud) fields=(HUAWEICLOUD_ACCESS_KEY_ID HUAWEICLOUD_SECRET_ACCESS_KEY) ;;
    tencentcloud) fields=(TENCENTCLOUD_SECRET_ID TENCENTCLOUD_SECRET_KEY) ;;
  esac
  : > "$work/credentials.env"
  for field in "${fields[@]}"; do
    printf '%s=synthetic-credential-without-external-access\n' "$field" >> "$work/credentials.env"
  done
  chmod 0600 "$work/credentials.env"
  options=("${arguments[@]}" --dns-provider "$provider" --dns-credentials "$work/credentials.env")
  "$cli" "${options[@]}" > "$work/plan.json"
  module=$provider
  if [[ $provider == huaweicloud ]]; then module=banira_huaweicloud; fi
  jq -e --arg provider "$provider" '
    .ingress.dns.provider == $provider and .ingress.dns.staging and
    .ingress.endpoint.httpPort == null and .localPorts["18443"] != null' "$work/plan.json"
  if grep -Fq 'synthetic-credential-without-external-access' "$work/plan.json"; then exit 1; fi
  jq -er .caddyfile "$work/plan.json" > "$work/Caddyfile"
  "$caddy" validate --config "$work/Caddyfile" --adapter caddyfile --envfile "$work/credentials.env"
  "$caddy" adapt --config "$work/Caddyfile" --adapter caddyfile > "$work/adapted.json"
  jq -e --arg provider "$module" '
    .apps.tls.automation.policies | length >= 1 and
    all(.[].issuers[]; .module=="acme" and
      .ca=="https://acme-staging-v02.api.letsencrypt.org/directory" and
      .challenges.http.disabled and .challenges["tls-alpn"].disabled and
      .challenges.dns.provider.name==$provider and .challenges.dns.resolvers==["1.1.1.1:53"])' "$work/adapted.json"
  test ! -e "$work/instance"
  chmod 0644 "$work/credentials.env"
  if "$cli" "${options[@]}" > "$work/rejected.json"; then exit 1; fi
  jq -e '.errorCode=="DNS_CREDENTIAL_PERMISSIONS"' "$work/rejected.json"
  chmod 0600 "$work/credentials.env"
  printf '%s=duplicate-credential\n' "${fields[0]}" >> "$work/credentials.env"
  if "$cli" "${options[@]}" > "$work/rejected.json"; then exit 1; fi
  jq -e '.errorCode=="INVALID_DNS_CREDENTIALS"' "$work/rejected.json"
done
