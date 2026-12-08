#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
bash install.sh 主站域名 资源站域名 [选项]

  --directory 路径   安装目录，默认 $HOME/banira
  --version 版本     GitHub Release 标签，默认最新正式版本
  --teacher 账号     启动后交互式创建首位教师
  -h, --help         显示帮助
EOF
}

fail() {
  printf 'Banira 安装失败。%s\n' "$1" >&2
  exit 1
}

valid_hostname() {
  local LC_ALL=C
  local label='[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
  local hostname="^($label\.)+$label$"
  [[ ${#1} -le 253 && $1 =~ $hostname && ${1##*.} =~ [a-z] ]]
}

case ${1:-} in
  -h|--help) usage; exit 0 ;;
esac
if (( $# < 2 )); then
  usage >&2
  exit 2
fi

app_host=${1,,}
resource_host=${2,,}
shift 2
directory=$HOME/banira
version=''
teacher=''
while (( $# )); do
  value=${2:-}
  case $1 in
    --directory) directory=$value ;;
    --version) version=$value ;;
    --teacher) teacher=$value ;;
    *) fail "未知参数 $1。使用 --help 查看用法。" ;;
  esac
  [[ -n $value && $value != --* ]] || fail "$1 缺少参数。"
  shift 2
done

valid_hostname "$app_host" && valid_hostname "$resource_host" && [[ $app_host != "$resource_host" ]] \
  || fail '请提供两个不同的域名，仅填写主机名。'
version_pattern='^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?$'
[[ -z $version || $version =~ $version_pattern ]] || fail '版本标签格式应为 v0.1.0 或 v0.1.0-rc.1。'
[[ -z $teacher || ( -t 0 && -t 1 ) ]] || fail '请在交互式终端中使用 --teacher，以便输入姓名和初始密码。'

for command in curl docker flock openssl sha256sum tar; do
  command -v "$command" >/dev/null || fail "找不到 $command。"
done
docker compose version >/dev/null || fail '请安装支持 volume.subpath 和 up --wait 的 Docker Compose 插件。'
engine=$(docker version --format '{{.Server.Version}}') || fail '无法连接 Docker Engine，请检查服务和当前用户权限。'
[[ $engine =~ ^([0-9]+)\. ]] && (( BASH_REMATCH[1] >= 26 )) || fail '需要 Docker Engine 26 或更新版本。'

umask 077
exec 9>>"${XDG_RUNTIME_DIR:-$HOME}/.banira-install.lock"
flock -n 9 || fail '当前用户已有一个 Banira 安装正在运行。'

directory=${directory%/}
[[ -n $directory && ! -e $directory && ! -L $directory ]] || fail '安装目录已存在，请按部署文档继续启动或升级。'
containers=$(docker ps -aq --filter label=com.docker.compose.project=banira)
volumes=$(docker volume ls --format '{{.Name}}')
if [[ -n $containers ]] || grep -Eq '^banira_(data|caddy-data|caddy-config)$' <<< "$volumes"; then
  fail 'Docker 已有 Banira 容器或数据卷，请按部署文档管理已有实例。'
fi

releases=https://github.com/wd-fz/Banira/releases
fetch=(curl --fail --silent --show-error --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 300 --retry 2)
if [[ -z $version ]]; then
  redirect=$("${fetch[@]}" --output /dev/null --write-out '%{redirect_url}' "$releases/latest") \
    || fail '无法查询 GitHub 上的最新版本。'
  version=${redirect#"$releases/tag/"}
  [[ $version =~ $version_pattern ]] || fail '无法识别 GitHub 上的最新版本，请用 --version 指定标签。'
fi

parent=$(dirname -- "$directory")
mkdir -p -- "$parent"
staging=$(mktemp -d -- "$parent/.banira-install.XXXXXX")
trap 'rm -rf -- "$staging"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

archive=banira-$version.tar.gz
printf '正在下载 Banira %s 并校验安装包。\n' "$version"
for asset in "$archive" "$archive.sha256"; do
  "${fetch[@]}" --location --output "$staging/$asset" "$releases/download/$version/$asset" \
    || fail "无法下载 $asset。"
done
read -r checksum filename < "$staging/$archive.sha256" || fail '校验文件格式错误。'
[[ $checksum =~ ^[[:xdigit:]]{64}$ && $filename == "$archive" ]] || fail '校验文件与安装包不匹配。'
(cd -- "$staging" && printf '%s  %s\n' "$checksum" "$archive" | sha256sum --check --strict --status -) \
  || fail '安装包 SHA-256 校验失败。'

tar -xzf "$staging/$archive" --no-same-owner --same-permissions -C "$staging"
bundle=$staging/banira-$version
[[ -f $bundle/release-version && $(< "$bundle/release-version") == "$version" && -f $bundle/deploy/compose.yaml ]] \
  || fail '安装包的版本或部署文件不完整。'
if [[ -f $bundle/deploy/banira ]]; then
  command -v python3 >/dev/null || fail '新版部署需要 Python 3.12 或更新版本。'
  "${fetch[@]}" --location --output "$staging/release-manifest.json" "$releases/download/$version/release-manifest.json" \
    || fail '无法下载发布清单。'
  install=(python3 "$bundle/deploy/banira" --root "$directory" install --app-host "$app_host" --resource-host "$resource_host"
    --version "$version" --manifest "$staging/release-manifest.json" --archive "$staging/$archive")
  if [[ -n $teacher ]]; then install+=(--teacher "$teacher"); fi
  "${install[@]}"
  exit
fi
secret_key=$(openssl rand -hex 32)
resource_key=$(openssl rand -hex 32)
(set -o noclobber
 printf 'BANIRA_APP_HOST=%s\nBANIRA_RESOURCE_HOST=%s\nBANIRA_SECRET_KEY=%s\nBANIRA_RESOURCE_KEY=%s\n' \
   "$app_host" "$resource_host" "$secret_key" "$resource_key" > "$bundle/deploy/.env")
mv --no-clobber --no-target-directory -- "$bundle" "$directory"
[[ ! -e $bundle ]] || fail '安装目录在下载期间已创建，请检查该目录。'

cd -- "$directory/deploy"
unset BANIRA_APP_HOST BANIRA_RESOURCE_HOST BANIRA_SECRET_KEY BANIRA_RESOURCE_KEY BANIRA_DATABASE_URL BANIRA_PG_MAJOR
compose=(docker compose --project-name banira --env-file .env -f compose.yaml)
if ! "${compose[@]}" up -d --build --wait; then
  printf '修正启动错误后可保留当前配置继续安装。\n  cd %q && docker compose up -d --build --wait\n' "$PWD" >&2
  exit 1
fi

printf 'Banira %s 已启动。证书签发后打开 https://%s\n' "$version" "$app_host"
create_teacher=(python /opt/banira/scripts/manage.py teacher create)
if [[ -n $teacher ]]; then
  "${compose[@]}" exec app "${create_teacher[@]}" -- "$teacher" && exit 0
fi
printf '在安装目录创建教师账号。\n  cd %q && docker compose exec app %s -- %q\n' \
  "$PWD" "${create_teacher[*]}" "${teacher:-teacher}"
[[ -z $teacher ]]
