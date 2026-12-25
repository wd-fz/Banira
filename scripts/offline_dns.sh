#!/usr/bin/env bash
# Sourced by verify_experience_offline.sh. netns runs only in the disposable
# target namespace. The resolver is real: missing hosts must hit these rules.
declare -a netns offline
: "${netns[0]:?missing target namespace command}" "${offline[0]:?missing target user command}"

offline_dns_check() {
  local phase=$1 table family routes
  for family in -4 -6; do
    routes=$("${netns[@]}" ip "$family" route show default) || return 1
    if [[ -n $routes ]]; then
      echo "Unexpected default route at $phase ($family)" >&2
      return 1
    fi
  done
  for table in iptables ip6tables; do
    "${netns[@]}" "$table" -nvxL OUTPUT | awk -v phase="$phase" -v table="$table" '
      $3 == "DROP" && /dpt:53( |$)/ { rules[$4]++; packets[$4]+=$1 }
      END {
        if (rules["udp"]!=1 || rules["tcp"]!=1 || packets["udp"] || packets["tcp"]) {
          printf "Offline DNS failure at %s (%s): rules=%d udp=%d tcp=%d\n", phase, table,
                 rules["udp"]+rules["tcp"], packets["udp"], packets["tcp"] > "/dev/stderr"
          exit 1
        }
      }' || return 1
  done
}

offline_dns_start() {
  local table transport
  for table in iptables ip6tables; do
    for transport in udp tcp; do
      "${netns[@]}" "$table" -I OUTPUT -p "$transport" --dport 53 -j DROP
    done
  done
  # Prove the NSS path and both transports are observable before measuring.
  # No product command runs until the controls have been verified and cleared.
  "${offline[@]}" python3 - <<'PY'
import errno
import socket
try:
    socket.getaddrinfo("dns-control.banira.test.", 443, socket.AF_INET)
except socket.gaierror:
    pass
else:
    raise SystemExit("Unexpected DNS resolution inside the offline namespace")
for family, address in [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")]:
    with socket.socket(family, socket.SOCK_STREAM) as client:
        client.settimeout(0.2)
        if client.connect_ex((address, 53)) == 0:
            raise SystemExit("Unexpected DNS listener")
with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as client:
    try:
        client.sendto(b"control", ("::1", 53))
    except PermissionError as error:
        if error.errno != errno.EPERM:
            raise
PY
  for table in iptables ip6tables; do
    "${netns[@]}" "$table" -nvxL OUTPUT | awk '
      $3 == "DROP" && /dpt:53( |$)/ && $1 > 0 { seen[$4]++ }
      END { exit !(seen["tcp"] == 1 && seen["udp"] == 1) }' || {
        echo "Offline DNS control was not detected by $table" >&2
        "${netns[@]}" "$table" -nvxL OUTPUT >&2
        return 1
      }
    "${netns[@]}" "$table" -Z OUTPUT
  done
  offline_dns_check controls
  echo 'Offline DNS controls detected and blocked IPv4/IPv6 UDP and TCP'
}
