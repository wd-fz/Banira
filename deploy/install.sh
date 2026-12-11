#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
bash install.sh [主站域名 资源站域名] [选项]

  --directory 路径    安装目录（默认 ~/banira）
  --version 版本      要安装的 Banira 版本
  --cli-version 版本  要引导的原生 CLI（默认最新正式发布）
  --cli 文件          使用已经下载的原生 CLI，须同时提供 --cli-checksum
  --cli-checksum 文件 可信发行版提供的同名 SHA-256 文件
  --require-attestation  使用 gh 校验引导程序和发行物的来源证明
  --help             显示引导参数
  其他参数传递给 banira install，可指定 --tls-mode、--listen-address、--http-port、
  --https-port、--disable-http、--app-port、--resource-port、--dns-provider、
  --dns-credentials、--dry-run、--teacher 等。
EOF
}

fail() {
  printf 'Banira 安装失败。%s\n' "$1" >&2
  exit 3
}

release=https://github.com/wd-fz/Banira/releases
version_pattern='^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?$'
cli_version=
local_cli=
local_checksum=
attestation=false
args=()
if [[ ${1:-} != -* && -n ${1:-} ]]; then
  [[ ${2:-} != -* && -n ${2:-} ]] || fail '请提供两个不同的主机名。'
  args=(--app-host "$1" --resource-host "$2")
  shift 2
fi
while (( $# )); do
  case $1 in
    -h|--help) usage; exit 0 ;;
    --directory|--cli-version|--cli|--cli-checksum)
      [[ -n ${2:-} && $2 != --* ]] || fail "$1 缺少参数。"
      case $1 in
        --directory) args+=(--root "$2") ;;
        --cli-version) cli_version=$2 ;;
        --cli) local_cli=$2 ;;
        --cli-checksum) local_checksum=$2 ;;
      esac
      shift
      ;;
    --require-attestation) attestation=true; args+=("$1") ;;
    *) args+=("$1") ;;
  esac
  shift
done

[[ $(uname -s) == Linux ]] || fail '当前安装引导支持 Linux。'
case $(uname -m) in
  x86_64) arch=amd64 ;;
  aarch64) arch=arm64 ;;
  *) fail '当前 CPU 架构没有已发布的 Banira CLI。' ;;
esac
asset=banira-linux-$arch
[[ -z $cli_version || ( ${#cli_version} -le 80 && $cli_version =~ $version_pattern ) ]] || fail 'CLI 标签格式无效。'
if [[ $attestation == true ]]; then
  command -v gh >/dev/null || fail '启用证明校验需要 GitHub CLI。'
fi
command -v docker >/dev/null || fail '请先安装 Docker Engine 和 Compose。'
command -v sha256sum >/dev/null || fail '找不到 sha256sum。'

umask 077
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [[ -n $local_cli || -n $local_checksum ]]; then
  [[ -f $local_cli && -f $local_checksum ]] || fail '--cli 和 --cli-checksum 须同时指定。'
  [[ $(wc -c < "$local_cli") -le 67108864 && $(wc -c < "$local_checksum") -le 1024 ]] || fail '引导文件过大。'
  if [[ $attestation == true && -z $cli_version ]]; then
    fail '校验本地 CLI 的证明需要明确指定 --cli-version。'
  fi
  cp -- "$local_cli" "$scratch/$asset"
  cp -- "$local_checksum" "$scratch/$asset.sha256"
else
  command -v curl >/dev/null || fail '找不到 curl。'
  fetch=(curl --fail --silent --show-error --proto '=https' --connect-timeout 10 --max-time 90 --retry 2 --retry-max-time 120)
  if [[ -z $cli_version ]]; then
    redirect=$("${fetch[@]}" --output /dev/null --write-out '%{redirect_url}' "$release/latest") ||
      fail '无法查询最新正式发行版。'
    cli_version=${redirect#"$release/tag/"}
    [[ ${#cli_version} -le 80 && $cli_version =~ $version_pattern && $cli_version != *-* ]] ||
      fail '无法识别最新正式发行标签。'
  fi
  download() {
    local name=$1 limit=$2 url="$release/download/$cli_version/$1"
    local result status next count
    for count in {1..5}; do
      result=$("${fetch[@]}" --max-filesize "$limit" --output "$scratch/$name" \
        --write-out '%{http_code} %{redirect_url}' "$url") || return 1
      read -r status next <<< "$result"
      case $status in
        200) return 0 ;;
        301|302|303|307|308)
          case $next in
            https://release-assets.githubusercontent.com/*|https://objects.githubusercontent.com/*) url=$next ;;
            *) return 1 ;;
          esac ;;
        *) return 1 ;;
      esac
    done
    return 1
  }
  download "$asset.sha256" 1024 || fail '发行版没有 CLI 校验文件。请选用提供 Rust CLI 的发行标签。'
  download "$asset" 67108864 || fail '下载原生 CLI 失败。'
fi

read -r checksum filename < "$scratch/$asset.sha256" || fail 'CLI 校验文件格式错误。'
[[ $checksum =~ ^[0-9a-f]{64}$ && $filename == "$asset" ]] || fail 'CLI 校验文件与当前架构不匹配。'
(cd "$scratch" && printf '%s  %s\n' "$checksum" "$asset" | sha256sum --check --strict --status -) ||
  fail 'CLI SHA-256 校验失败。'
if [[ $attestation == true ]]; then
  gh attestation verify "$scratch/$asset" --repo wd-fz/Banira \
    --signer-workflow wd-fz/Banira/.github/workflows/release.yml --source-ref "refs/tags/$cli_version" >/dev/null ||
    fail 'CLI 来源证明校验失败。'
fi
chmod 700 "$scratch/$asset"
"$scratch/$asset" install "${args[@]}"
