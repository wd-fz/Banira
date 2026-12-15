#!/usr/bin/env bash
set -euo pipefail

pack_arch='' pack_variant='' pack_version='' pack_sha256=''
packaged=false
package='' trusted_root='' subcommand=install
usage() {
  if [[ $packaged == true ]]; then
    cat <<'HELP'
bash install.sh [主站域名 资源站域名] [--directory 目录] [--dry-run | --yes]
  直接运行进入中文向导。默认使用校内 CA，PG18 另需私有 --env-file。
  --tls-mode internal|custom|external    受限联网另支持 dns 和 public
  --network-policy online|restricted|offline  预制包默认严格断网
  --upgrade             按现有配置离线升级（--dry-run 暂存并预检，--yes 确认）
  --import-only         只导入镜像和归档，可加 --ingress-mode managed|dns|external
  --require-attestation --trusted-root 文件    使用本地 gh 和独立可信根核验证明
  --teacher 账号        启动后交互式创建教师
HELP
    return
  fi
  cat <<'EOF'
bash install.sh [主站域名 资源站域名] [选项]

  不带参数时在终端打开中文向导，按 ↑/↓ 或数字选择，回车确认，q 退出。
  --tui              打开中文向导（可预填双域名）
  --network-policy online|restricted|offline  本地策略需提供本地 CLI 与摘要
  --no-tui           直接使用原生 CLI 的参数或问答
  --dry-run          仅预览配置，不安装
  --yes / --json     使用原生 CLI，不打开菜单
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
policy='' legacy_offline=false
cli_version=
local_cli=
local_checksum=
attestation=false
ui=auto
args=()
if [[ ${1:-} != -* && -n ${1:-} ]]; then
  [[ ${2:-} != -* && -n ${2:-} ]] || fail '请提供两个不同的主机名。'
  args=(--app-host "$1" --resource-host "$2")
  shift 2
fi
while (( $# )); do
  case $1 in
    -h|--help) usage; exit 0 ;;
    --upgrade|--import-only)
      [[ $packaged == true && $subcommand == install ]] || fail '只能在预制包中选择一种运维操作。'
      if [[ $1 == --upgrade ]]; then subcommand=upgrade; else subcommand=import; fi
      ui=off ;;
    --trusted-root)
      [[ -n ${2:-} && $2 != --* ]] || fail '请指定独立获取的可信根文件。'
      trusted_root=$2
      if [[ $packaged == false ]]; then args+=("$1" "$2"); fi
      shift ;;
    --network-policy|--network-policy=*)
      [[ -z $policy ]] || fail '请只指定一次 --network-policy。'
      if [[ $1 == --network-policy ]]; then shift; policy=${1:-}; else policy=${1#*=}; fi
      case $policy in online|restricted|offline) ;; *) fail '未知网络策略。' ;; esac ;;
    --offline) legacy_offline=true; args+=("$1") ;;
    --tui) ui=on ;;
    --no-tui) ui=off ;;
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

if [[ $legacy_offline == true && -n $policy && $policy != offline ]]; then fail 'NETWORK_POLICY_CONFLICT'; fi
if [[ $packaged == false && ( $legacy_offline == true || $policy == offline || $policy == restricted ) ]]; then
  [[ -n $local_cli && -n $local_checksum ]] || fail '此网络策略需要预制包或本地 --cli 和 --cli-checksum。'
  [[ $attestation == false ]] || fail '请使用含离线证明的预制包。'
fi
# Only edit options the menu can represent. Preserve the original argv for
# automation, older CLI versions and advanced native options.
root=${HOME:-}/banira
project=banira
app='' resource='' teacher='' version='' mode='' archive='' manifest=''
preview=false offline=false
seed_menu() {
  while (( $# )); do
    case $1 in
      --dry-run) preview=true ;;
      --offline) offline=true ;;
      --require-attestation) ;;
      --app-host|--resource-host|--root|--project|--teacher|--version|--tls-mode|--archive|--manifest)
        [[ -n ${2:-} && $2 != -* && $2 != *[[:cntrl:]]* ]] || return 1
        case $1 in
          --app-host) app=$2 ;;
          --resource-host) resource=$2 ;;
          --root) root=$2 ;;
          --project) project=$2 ;;
          --teacher) teacher=$2 ;;
          --version) version=$2 ;;
          --tls-mode) mode=$2 ;;
          --archive) archive=$2 ;;
          --manifest) manifest=$2 ;;
        esac
        shift ;;
      *) return 1 ;;
    esac
    shift
  done
  [[ -n ${HOME:-} && $root != *[[:cntrl:]]* ]] || return 1
  [[ -z $archive && -z $manifest || -n $archive && -n $manifest ]]
}

if [[ $packaged == true ]]; then
  [[ -z $local_cli && -z $local_checksum && -z $cli_version ]] || fail '预制包使用固定的本地 CLI。'
  [[ $subcommand == install || $ui == off ]] || fail '升级与导入不接受 --tui。'
  package=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
  cli_version=$pack_version
  version=$pack_version
  offline=true
  mode=internal
  if [[ $attestation == true ]]; then
    [[ -s $trusted_root ]] || fail '离线证明校验需要 --trusted-root 和独立获取的可信根。'
  fi
fi
requested_ui=$ui
if [[ $ui != off ]]; then
  if [[ ! -t 0 || ! -t 1 || ! -t 2 ]]; then
    [[ $ui != on ]] || fail '--tui 需要交互终端。自动部署请提供两个域名和所需参数。'
    ui=off
  elif ! seed_menu "${args[@]}"; then
    [[ $ui != on ]] || fail '这些参数需要直接交给原生 CLI，请去掉 --tui。'
    ui=off
  elif [[ $ui == auto && -n $app && -n $resource ]]; then
    ui=off
  else
    ui=on
  fi
fi

progress() {
  if [[ $ui == on ]]; then printf '  · %s\n' "$1" >&2; fi
}

[[ $(uname -s) == Linux ]] || fail '当前安装引导支持 Linux。'
case $(uname -m) in
  x86_64) arch=amd64 ;;
  aarch64) arch=arm64 ;;
  *) fail '当前 CPU 架构没有已发布的 Banira CLI。' ;;
esac
asset=banira-linux-$arch
if [[ $packaged == true ]]; then
  [[ $arch == "$pack_arch" ]] || fail "架构不匹配，当前主机需要 $arch 包。"
  local_cli=$package/managed/$asset
  local_checksum=$package/$asset.sha256
  [[ -f $local_cli && ! -L $local_cli && -f $local_checksum && ! -L $local_checksum ]] ||
    fail '缺少离线 CLI 或校验文件，请重新核对压缩包。'
fi
[[ -z $cli_version || ( ${#cli_version} -le 80 && $cli_version =~ $version_pattern ) ]] || fail 'CLI 标签格式无效。'
if [[ $attestation == true ]]; then
  command -v gh >/dev/null || fail '启用证明校验需要 GitHub CLI。'
  gh attestation verify --help >/dev/null 2>&1 ||
    fail '当前 gh 不支持发布证明校验，请更新 GitHub CLI。'
fi
if [[ $packaged == true || $ui != on || $preview != true ]]; then
  command -v docker >/dev/null || fail '请先安装 Docker Engine 和 Compose。'
fi
if [[ $packaged == true || ( $ui == on && $preview == false ) ]]; then
  progress '检查 Docker Engine 和 Compose…'
  docker compose version --short >/dev/null 2>&1 || fail '请安装 Docker Compose 2.40.3 或更新版本。'
  docker version --format '{{.Server.Version}}' >/dev/null 2>&1 ||
    fail '无法连接 Docker。请确认服务已启动且当前账号有访问权限。可先用 --dry-run 预览。'
fi
command -v sha256sum >/dev/null || fail '找不到 sha256sum。'

umask 077
scratch=$(mktemp -d)
in_menu=false
leave_menu() {
  if [[ $in_menu == true ]]; then
    printf '\033[0m\033[?1049l' >&2
    in_menu=false
  fi
}
trap 'leave_menu; rm -rf -- "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [[ -n $local_cli || -n $local_checksum ]]; then
  progress "正在读取本地 CLI · Linux $arch"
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
    progress '正在查询最新稳定版…'
    redirect=$("${fetch[@]}" --output /dev/null --write-out '%{redirect_url}' "$release/latest") ||
      fail '无法查询最新正式发行版。'
    cli_version=${redirect#"$release/tag/"}
    [[ ${#cli_version} -le 80 && $cli_version =~ $version_pattern && $cli_version != *-* ]] ||
      fail '无法识别最新正式发行标签。'
  fi
  download() {
    local name=$1 limit=$2 url="$release/download/$cli_version/$1"
    local result status next count
    for ((count=0; count<5; count++)); do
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
  progress "正在下载 Banira CLI $cli_version · Linux $arch"
  download "$asset.sha256" 1024 || fail '发行版没有 CLI 校验文件。请选用提供 Rust CLI 的发行标签。'
  download "$asset" 67108864 || fail '下载原生 CLI 失败。'
fi

read -r checksum filename < "$scratch/$asset.sha256" || fail 'CLI 校验文件格式错误。'
[[ $checksum =~ ^[0-9a-f]{64}$ && $filename == "$asset" ]] || fail 'CLI 校验文件与当前架构不匹配。'
(cd "$scratch" && printf '%s  %s\n' "$checksum" "$asset" | sha256sum --check --strict --status -) ||
  fail 'CLI SHA-256 校验失败。'
if [[ $attestation == true ]]; then
  progress '正在核对 GitHub 发布证明…'
  proof_args=()
  if [[ $packaged == true ]]; then
    proof_args=(--bundle "$package/managed/release-provenance.jsonl" --custom-trusted-root "$trusted_root")
  fi
  gh attestation verify "$scratch/$asset" "${proof_args[@]}" --repo wd-fz/Banira \
    --signer-workflow wd-fz/Banira/.github/workflows/release.yml --source-ref "refs/tags/$cli_version" >/dev/null 2>&1 ||
    fail 'CLI 来源证明校验失败，未执行安装程序。请检查版本标签、gh 登录状态和证明下载网络。'
fi
if [[ $packaged == true && $checksum != "$pack_sha256" ]]; then fail '离线 CLI 与此安装器锁定的摘要不同。'; fi
chmod 700 "$scratch/$asset"
cli=$scratch/$asset
runner=("$cli" install)
if [[ $packaged == true ]]; then
  runner=("$cli" offline "$subcommand" "$package")
  if [[ -n $trusted_root ]]; then runner+=("--trusted-root=$trusted_root"); fi
  fi
if [[ -n $policy ]]; then runner+=("--network-policy=$policy"); fi
if [[ $packaged == true ]]; then
  if [[ $subcommand == upgrade && -t 0 && -t 1 && -t 2 ]]; then
    automatic=false
    for arg in "${args[@]}"; do
      case $arg in --yes|--dry-run|--json) automatic=true ;; esac
    done
    if [[ $automatic == false ]]; then
      "${runner[@]}" "${args[@]}" --dry-run
      printf '确认在维护时段备份并升级至 %s？输入 y 确认 > ' "$pack_version" >&2
      IFS= read -r answer && [[ $answer == y ]] || exit 130
      args+=(--yes)
    fi
  fi
fi
if [[ $ui == on ]]; then
  # Older native installers (including v0.4.0) do not accept listener options.
  capabilities=$("$cli" install --help) || fail '无法读取安装程序支持的选项。'
  if [[ $capabilities != *--https-port* ]]; then
    [[ $requested_ui == auto ]] || fail '此版本 CLI 不支持菜单中的端口设置，请使用 --no-tui 或新版 CLI。'
    progress '此版本不支持自定义端口，正在打开原生安装问答。'
    ui=off
  fi
fi
if [[ $ui == off ]]; then
  "${runner[@]}" "${args[@]}"
  exit 0
fi
progress '已通过 CLI 校验'

# Terminal front end only. The verified CLI owns planning, validation and writes.
accent='' bold='' reset='' warn=''
if [[ ${TERM:-dumb} != dumb ]]; then
  in_menu=true
  printf '\033[?1049h' >&2
  if [[ ! -v NO_COLOR ]]; then
    accent=$'\033[1;36m' bold=$'\033[1m' warn=$'\033[1;33m' reset=$'\033[0m'
  fi
fi
label=新建实例
if [[ $preview == true ]]; then label=仅预览; fi

cancel() {
  leave_menu
  printf '\n已退出向导，未开始安装。\n' >&2
  exit 130
}
trap cancel INT

page() {
  if [[ $in_menu == true ]]; then printf '\033[H\033[2J' >&2; fi
  printf '\n  %sBanira%s   /   %s   ·   Linux %s\n\n  %s%s%s\n' \
    "$accent" "$reset" "$label" "$arch" "$bold" "$1" "$reset" >&2
  if [[ -n ${2:-} ]]; then printf '  %s\n' "$2" >&2; fi
  printf '\n' >&2
}

notice() {
  printf '  %s! %s%s\n' "$warn" "$1" "$reset" >&2
}

# The selected row is one-based. A digit moves focus, never submits an action.
menu() {
  local title=$1 hint=$2 key rest row entry
  choice=$3
  shift 3
  while :; do
    page "$title" "$hint"
    row=0
    for entry do
      row=$((row+1))
      if (( row == choice )); then
        printf '  %s› %s  %s%s\n' "$accent" "$row" "$entry" "$reset" >&2
      else
        printf '    %s  %s\n' "$row" "$entry" >&2
      fi
    done
    if [[ $in_menu == false ]]; then
      printf '\n  输入序号，回车沿用选中项，q 退出 > ' >&2
      IFS= read -r key || cancel
      case $key in
        q|Q) cancel ;;
        '') return ;;
        [1-9]) if (( key <= $# )); then choice=$key; return; fi ;;
      esac
      continue
    fi
    printf '\n  ↑ ↓ 或数字选择    Enter 确认    q 退出\n' >&2
    IFS= read -rsn1 key || cancel
    if [[ $key == $'\e' ]]; then
      IFS= read -rsn2 -t 0.3 rest || continue
      case $rest in '[A'|OA) key=k ;; '[B'|OB) key=j ;; *) continue ;; esac
    fi
    case $key in
      q|Q|$'\004') cancel ;;
      # Readline can leave a queued Return as CR when switching back to a menu.
      ''|$'\r') return ;;
      k) choice=$(( (choice + $# - 2) % $# + 1 )) ;;
      j) choice=$(( choice % $# + 1 )) ;;
      [1-9]) if (( key <= $# )); then choice=$key; fi ;;
    esac
  done
}

ask() {
  local field=$1 prompt=$2 value
  if [[ -n ${!field} ]]; then
    prompt+=" [${!field}]"
    if [[ ${3:-} == optional ]]; then prompt+='（输入 - 清空）'; fi
  fi
  while :; do
    IFS= read -erp "  $prompt > " value || cancel
    [[ $value != :q ]] || cancel
    if [[ $value == :b && ${3:-} == file ]]; then return 1; fi
    if [[ -z $value ]]; then value=${!field}; fi
    if [[ $value == - && ${3:-} == optional ]]; then value=''; fi
    if [[ $value == *[[:cntrl:]]* ]]; then notice '请勿输入控制字符。'; continue; fi
    if [[ -z $value && ${3:-} != optional ]]; then notice '请填写此项。'; continue; fi
    case $field in
      app|resource)
        if [[ ! $value =~ ^[a-zA-Z0-9.-]+\.[a-zA-Z0-9-]+\.?$ ]]; then
          notice '只填域名，例如 banira.school.test。不要附带 https://、端口或路径。'
          continue
        fi
        value=${value%.}
        value=${value,,}
        if [[ $field == resource && $value == "$app" ]]; then
          notice '资源站需要独立域名，不能与主站相同。'
          continue
        fi ;;
      listen)
        if [[ ! $value =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
          notice '请填写本机的 IPv4 地址，例如 192.168.1.20。'
          continue
        fi ;;
      http|https|up_app|up_resource)
        if [[ $field != http || $value != off ]]; then
          if [[ ! $value =~ ^[1-9][0-9]{0,4}$ ]] || (( value > 65535 )); then
            notice '端口范围为 1 到 65535。'
            continue
          fi
        fi ;;
      root|cert|key_file|ca|credentials|env_file)
        if [[ $value == \~/* ]]; then value=$HOME/${value:2}; fi
        if [[ $field != root && -n $value && ( ! -f $value || ! -r $value ) ]]; then
          notice '找不到可读文件，请核对路径和权限。'
          continue
        fi ;;
      version)
        if [[ -n $value && ! $value =~ $version_pattern ]]; then
          notice '请填写完整版本标签，例如 v0.5.0。'
          continue
        fi ;;
    esac
    printf -v "$field" '%s' "$value"
    return
  done
}

modes=(public internal custom external dns)
names=('公网自动证书' '校园内网证书' '自有证书' '外部反向代理' 'DNS-01 自动证书')
providers=(cloudflare tencentcloud alidns huaweicloud)
provider=1 cert='' key_file='' ca='' credentials='' env_file=''
listen=0.0.0.0 http=80 https=443 up_app=15000 up_resource=15001
database=SQLite
if [[ $packaged == true ]]; then
  if [[ $pack_variant == pg18 ]]; then database='PostgreSQL 18'; fi
fi
if [[ $packaged == true && ( -z $policy || $policy == offline ) ]]; then
  modes=(internal custom external)
  names=('校园内网证书' '自有证书' '外部反向代理')
fi
mode_id=1
if [[ -n $mode ]]; then
  for i in "${!modes[@]}"; do
    if [[ ${modes[i]} == "$mode" ]]; then mode_id=$((i+1)); fi
  done
  if [[ ${modes[mode_id-1]} != "$mode" ]]; then leave_menu; fail '无法识别 --tls-mode。'; fi
fi

choose_mode() {
  until mode_page; do :; done
}

mode_page() {
  if [[ $packaged == true && ( -z $policy || $policy == offline ) ]]; then
    menu '01 / 03    怎样访问 Banira？' "离线包 $pack_version · $database · 不发起公网证书申请" "$mode_id" \
      '校园内网证书    推荐，给设备分发根证书' \
      '自有证书        已备好证书链和私钥文件' \
      '外部反向代理    同机已有 Nginx 或 Caddy'
  else
  menu '01 / 03    怎样访问 Banira？' "HTTPS · 网络策略 ${policy:-默认} · DNS-01 不需要公网入站，签发及续期需联网。" "$mode_id" \
    '公网自动证书      两个公网域名，开放 80 和 443' \
    '校园内网证书      由学校给设备分发根证书' \
    '自有证书          已备好证书链和私钥文件' \
    '外部反向代理      同机已有 Nginx 或 Caddy' \
    'DNS-01 自动证书   通过 DNS 服务商验证域名'
  fi
  if (( choice != mode_id )); then
    ca='' http=80 https=443
  fi
  mode_id=$choice
  mode=${modes[mode_id-1]}
  case $mode in
    custom)
      page '学校证书' '只填文件路径，证书须覆盖两个域名。输入 :b 返回接入方式。'
      ask cert '证书链 PEM' file || return 1
      ask key_file '私钥 PEM' file || return 1
      ask ca '学校根证书 PEM（可留空）' optional ;;
    dns)
      menu '域名托管商' '将访问凭据存入权限为 0600 的文件。请勿在向导中粘贴密钥。' \
        "$provider" Cloudflare 腾讯云 阿里云 华为云
      provider=$choice
      ask credentials 'DNS 凭据文件路径（:b 返回）' file || return 1 ;;
    external)
      page '外部反向代理' '仅向本机暴露两个上游端口。安装后还需导出并启用代理配置。'
      ask ca '私有根证书 PEM（可留空）' optional ;;
  esac
}

domains() {
  page '02 / 03    设置两个域名' '主站供师生登录，资源站隔离 HTML 作业。请将两个域名解析到服务器。'
  ask app '主站域名（如 banira.school.test）'
  ask resource '资源站域名（如 files.school.test）'
}

ports() {
  if [[ $mode == external ]]; then
    page '外部反向代理' '两个上游仅监听 127.0.0.1，三个端口必须不同。'
    ask https '对外 HTTPS 端口'
    ask up_app '主站上游端口'
    ask up_resource '资源站上游端口'
  else
    page '监听设置' '0.0.0.0 监听所有网卡。只在内网使用时，可指定本机的内网 IPv4。'
    ask listen '监听 IPv4'
    if [[ $mode != public ]]; then
      ask https 'HTTPS 端口'
      ask http 'HTTP 端口（输入 off 仅启用 HTTPS）'
    fi
  fi
}

storage() {
  if [[ $packaged == true ]]; then
    page '数据库由离线包固定' "当前包使用 $database，切换数据库需下载对应的离线包。"
    if [[ $pack_variant == pg18 ]]; then
      ask env_file '含 BANIRA_DATABASE_URL 的私有配置文件路径（权限 0600）'
    else
      printf '  回车返回 > ' >&2
      IFS= read -r || cancel
    fi
    return
  fi
  local selected=1
  if [[ $database != SQLite ]]; then selected=2; fi
  menu '数据存放在哪里？' '已有 PostgreSQL 18 时才需准备连接配置。' "$selected" \
    'SQLite          推荐，数据保存在本机 Docker 卷' \
    'PostgreSQL 18   连接已有数据库'
  if (( choice == 2 )); then
    ask env_file '含 BANIRA_DATABASE_URL 的私有配置文件路径（:b 返回）' file || return 0
    database='PostgreSQL 18'
  else
    database=SQLite
  fi
}

source_locked=$offline
release_source() {
  if [[ $packaged == true ]]; then
    page '本地离线包' "$pack_version · $pack_arch · $database。版本与来源已锁定。"
    printf '  回车返回 > ' >&2
    IFS= read -r || cancel
    return
  fi
  local selected=1
  if [[ -n $manifest ]]; then
    page '已指定归档与清单' '要更换文件，请重新指定 --archive 和 --manifest。'
    printf '  %s\n  %s\n\n  回车返回 > ' "$archive" "$manifest" >&2
    IFS= read -r || cancel
    return
  fi
  if [[ $offline == true ]]; then selected=2; fi
  if [[ $source_locked == false ]]; then
    menu '安装来源' '离线安装前需用 bundle import 将离线包导入所选实例目录。' "$selected" \
      '在线下载    GitHub Releases 与 GHCR' '离线安装    使用已导入的版本'
    if (( choice == 2 )); then offline=true; else offline=false; fi
  fi
  if [[ $offline == true ]]; then
    ask version '已导入的版本（如 v0.5.0）'
  else
    ask version '版本（留空使用最新稳定版）' optional
  fi
}

build_options() {
  options=("--app-host=$app" "--resource-host=$resource" "--root=$root"
           "--project=$project" "--tls-mode=$mode" "--https-port=$https")
  if [[ $mode == external ]]; then
    options+=("--app-port=$up_app" "--resource-port=$up_resource")
  else
    options+=("--listen-address=$listen")
    if [[ $http == off ]]; then options+=(--disable-http); else options+=("--http-port=$http"); fi
  fi
  case $mode in
    custom) options+=("--cert-file=$cert" "--key-file=$key_file") ;;
    dns) options+=("--dns-provider=${providers[provider-1]}" "--dns-credentials=$credentials") ;;
  esac
  if [[ -n $ca ]]; then options+=("--ca-file=$ca"); fi
  if [[ -n $manifest ]]; then options+=("--archive=$archive" "--manifest=$manifest"); fi
  if [[ -n $version ]]; then options+=("--version=$version"); fi
  if [[ -n $teacher ]]; then options+=("--teacher=$teacher"); fi
  if [[ $database != SQLite ]]; then options+=(--pg-major=18 "--env-file=$env_file"); fi
  if [[ $offline == true && $packaged == false ]]; then options+=(--offline); fi
  if [[ $attestation == true ]]; then options+=(--require-attestation); fi
}

# Only display diagnostics from the CLI. No part of its output becomes an option.
explain() {
  local code=UNKNOWN pattern='"errorCode":"([A-Z0-9_]+)"'
  if [[ $1 =~ $pattern ]]; then code=${BASH_REMATCH[1]}; fi
  notice "${2:-检查未通过} · $code"
  case $code in
    INVALID_DOMAIN|INVALID_ORIGINS|SAME_ORIGIN) notice '请检查两个独立域名，不要填写 IP、协议、端口或路径。' ;;
    INGRESS_PORT_*|HTTPS_PORT_*|INGRESS_*ADDRESS*|INVALID_PORT) notice '请检查监听 IP 是否属于本机，各端口是否可用且互不相同。' ;;
    PUBLIC_DNS_UNAVAILABLE) notice '主站和资源站都需配置公网 DNS。仅在校内使用可选校园内网证书。' ;;
    OFFLINE_ACME_UNAVAILABLE) notice '断网禁止自动签发及续期。使用内网 CA 或显式选择 --network-policy restricted。' ;;
    ACME_UNREACHABLE|DNS_API_UNREACHABLE) notice '请检查 ACME 与 DNS 服务商的 HTTPS 出口和受信根。' ;;
    ACME_NOT_READY) notice '服务已启动但两站 HTTPS 尚未就绪。请检查域名、端口、DNS 授权及 doctor，勿重复安装。' ;;
    DNS_*|INVALID_DNS_CREDENTIALS) notice '请核对 DNS 服务商与凭据文件，并将权限设为 0600。' ;;
    TLS_*|*CERT*) notice '请核对证书链、私钥、根证书与两个域名。' ;;
    INSTANCE_EXISTS|COMPOSE_PROJECT_EXISTS) notice '此目录或项目已有实例，请使用原实例的维护命令或另选目录和项目名。' ;;
    TOOLS_TOO_OLD) notice '请检查 Docker Engine 26+ 与 Docker Compose 2.40.3+。' ;;
    OFFLINE_DNS_UNAVAILABLE) notice '两个域名必须能在本机解析，请检查校园 DNS 或 hosts 文件。' ;;
    DISK_SPACE) notice '磁盘空间不足，请检查安装目录和 Docker 存储卷。' ;;
    OFFLINE_DIGEST_MISMATCH|BUNDLE_DIGEST_MISMATCH) notice '离线文件摘要不符，请重新验证原始压缩包。' ;;
    OFFLINE_VARIANT_MISMATCH) notice '数据库规格不匹配，请换用对应的 SQLite 或 PG18 包。' ;;
    TRANSACTION_ACTIVE) notice '请用原实例的 banira status 检查事务，再按说明运行 resume。' ;;
    *OFFLINE*|*BUNDLE*) notice '请检查离线包导入目录、版本、数据库与代理模式。' ;;
    *) printf '%s\n' "$1" >&2 ;;
  esac
}

summary() {
  local suffix=:$https dns_pattern='"dns":\{"app":\[([^]]*)\],"resource":\[([^]]*)\]\}'
  local ports_pattern='"localPorts":\{([^}]*)\}' addresses result
  local backup_pattern='"backupPolicy":\{[^}]*"retainDays":([0-9]+)[^}]*"warnAfterDays":([0-9]+)'
  if [[ $https == 443 ]]; then suffix=''; fi
  printf '  主站      https://%s%s\n  资源站    https://%s%s\n' "$app" "$suffix" "$resource" "$suffix"
  printf '  接入      %s · %s\n  存储      %s · %s\n  安装      %s · %s\n' \
    "$access" "$network" "$database" "$root" "$project" "$source"
  if [[ -n $teacher ]]; then printf '  教师      %s（服务启动后设置密码）\n' "$teacher"; fi
  if [[ $attestation == true ]]; then printf '  校验      要求 GitHub 发布证明\n'; fi
  if [[ -n $manifest ]]; then printf '  归档      %s\n  清单      %s\n' "$archive" "$manifest"; fi
  # v1 plan details are informational. Authorization and preflight stay in Rust.
  if [[ $plan =~ $dns_pattern ]]; then
    addresses=${BASH_REMATCH[1]//\"/}
    printf '  主站 DNS  %s\n' "${addresses:-尚未解析}"
    addresses=${BASH_REMATCH[2]//\"/}
    printf '  资源 DNS  %s\n' "${addresses:-尚未解析}"
  fi
  if [[ $plan =~ $ports_pattern ]]; then
    result=${BASH_REMATCH[1]//\"/}
    result=${result//unavailable/不可用}
    result=${result//available/可用}
    result=${result//in-use/已占用}
    result=${result//address-not-assigned/地址未分配}
    result=${result//permission-denied/需核对 Docker 权限}
    printf '  本机端口  %s\n' "${result//,/, }"
  fi
  if [[ $plan =~ $backup_pattern ]]; then
    printf '  备份策略  保留 %s 天，超过 %s 天未备份时提醒\n' "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
  fi
  if [[ $mode == internal ]]; then notice '仅在校园网内使用时请限制防火墙访问，并向设备分发根证书。'; fi
  if [[ $mode == external ]]; then notice '部署后请配置反向代理，再检查两个 HTTPS 入口。'; fi
  if [[ $mode == public ]]; then notice '请先确认两个域名均能从公网解析，且 80、443 端口对外开放。'; fi
}

choose_mode
domains
if [[ $packaged == true && $pack_variant == pg18 ]]; then storage; fi
if [[ $offline == true && -z $version && -z $manifest ]]; then release_source; fi
while :; do
  access=${names[mode_id-1]}
  if [[ $mode == dns ]]; then access+=" · ${providers[provider-1]}"; fi
  network="$listen · HTTPS $https · HTTP $http"
  if [[ $http == off ]]; then network="$listen · 仅 HTTPS $https"; fi
  if [[ $mode == external ]]; then network="HTTPS $https · 本机上游 $up_app / $up_resource"; fi
  source=在线
  if [[ $offline == true ]]; then source=离线; fi
  if [[ $packaged == true && -n $policy ]]; then source="本地预制包 · ${policy}"; fi
  if [[ -n $manifest ]]; then source+=" · 指定归档与清单"; else source+=" · ${version:-最新稳定版}"; fi
  menu '03 / 03    核对安装配置' '选择任意一项修改。检查配置不会写入实例目录。' 1 \
    '检查配置并预览' \
    "域名      $app / $resource" "接入      $access" "端口      $network" \
    "数据库    $database" "来源      $source" "实例      $root · $project · ${teacher:-暂不建教师}"
  case $choice in
    2) domains; continue ;;
    3) choose_mode; continue ;;
    4) ports; continue ;;
    5) storage; continue ;;
    6) release_source; continue ;;
    7)
      page '实例与教师' '新建实例请使用独立目录和项目名。教师密码只在服务启动后输入。'
      ask root '安装目录'
      ask project 'Compose 项目名'
      ask teacher '首位教师账号（可留空）' optional
      continue ;;
  esac
  build_options
  progress '正在检查域名、证书配置和端口…'
  if ! plan=$("${runner[@]}" "${options[@]}" --dry-run --json); then
    explain "$plan"
    printf '  按回车返回修改，输入 q 退出 > ' >&2
    IFS= read -r answer || cancel
    if [[ $answer == q ]]; then cancel; fi
    continue
  fi
  if [[ $preview == true ]]; then
    leave_menu
    printf '\n  Banira · 配置预览（未安装）\n\n'
    summary
    exit 0
  fi
  page '安装前确认' '请核对域名解析与端口。安装时将继续检查 Docker 和发行文件。'
  summary
  printf '\n  输入 y 开始安装，回车返回修改，q 退出 > ' >&2
  IFS= read -r answer || cancel
  case $answer in
    y|Y) break ;;
    q|Q) cancel ;;
  esac
done

leave_menu
trap 'exit 130' INT
printf '\n  Banira · 正在安装\n\n'
summary
progress '正在准备发行文件和镜像、启动服务并检查健康状态，请稍候…'
if [[ -n $teacher ]]; then
  # Docker Compose needs the original terminal for interactive account setup.
  "${runner[@]}" "${options[@]}" --yes
else
  report=$("${runner[@]}" "${options[@]}" --yes --json) || {
    status=$?
    explain "$report" '安装未完成'
    if [[ -f $root/config/instance.json ]]; then
      printf '  已有实例记录，请先运行 %q doctor 检查状态。\n' "$root/bin/banira" >&2
    fi
    exit "$status"
  }
fi
printf '\n  %s安装完成%s\n  检查服务    %q doctor\n' "$accent" "$reset" "$root/bin/banira"
printf '  创建管理员  %q create-admin admin\n' "$root/bin/banira"
case $mode in
  internal)
    if [[ $packaged == true ]]; then "$cli" --root "$root" tls export-ca; fi
    printf '  核对校内根证书及指纹  %q tls export-ca\n' "$root/bin/banira" ;;
  external) printf '  导出代理配置  %q ingress export --help\n' "$root/bin/banira" ;;
  dns) if [[ $packaged == true ]]; then
         printf '  已通过双站 HTTPS 检查。自动续期需要保持证书服务联网。\n'
       else printf '  DNS 验证和证书签发可能还需几分钟，请用 doctor 确认两个入口就绪。\n'; fi ;;
esac
