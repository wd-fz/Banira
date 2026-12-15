# Debian 13 + Docker 校园网部署指南

> 适用版本：Banira v0.5.1（2026-12-15 核对正式发行版）。本文从安装操作系统开始，直到完成 HTTPS、教学验收、备份与日常维护。面向学校授权的服务器维护人员；所有域名、IP、账号及网络规则均应由校方确认。示例不是实际生产网络配置。命令未在目标学校服务器上执行验证。

## 0. 部署架构与准备清单

推荐使用 Debian 13 (Trixie)、Docker CE、Compose 插件、默认 SQLite 数据库与 Banira 自带的 DNS-01 Caddy 代理。KDE Plasma 或 Xfce 可选，服务器无需桌面环境也能运行。

```mermaid
graph TD
    Client[校园网浏览器] -->|DNS 查询| DNS[Cloudflare 权威 DNS / 校内 DNS]
    Client -->|内网 HTTPS| Caddy[Caddy 容器]
    Caddy --> App[主站 app]
    Caddy --> Res[独立资源站 resources]
    App --> Data[持久化数据库与附件]
    Worker[后台 worker] --> Data
    Res --> Public[只读公开资源]
    Caddy -->|DNS-01 临时 TXT| API[Cloudflare API]
    Caddy -->|签发与续期| CA[ACME 证书机构]
```

| 项目 | 推荐配置 |
|---|---|
| 系统 | Debian 13 amd64 或 arm64 |
| 硬件 | 2 核、2 GiB RAM、20 GiB 磁盘为项目基础参考；正式使用按负载增加，优先 SSD，并预留备份空间 |
| Docker | Engine ≥ 26.0.0；Compose ≥ 2.40.3 |
| 主站 | `banira.example.org` |
| 资源站 | `banira-res.example.org`（最好使用独立站点域名；至少不同主机名） |
| 服务器地址 | 校方分配的内网 IPv4；优先 DHCP 保留地址 |
| 端口 | HTTP 80，HTTPS 443；冲突时使用批准的非标准端口 |
| DNS | Cloudflare DNS only 或校内 split DNS |
| TLS | Caddy DNS-01 自动签发和续期 |
| 数据库 | SQLite；已有专用 PostgreSQL 18 时可另行配置 |

所有 `example.org`、`192.168.50.20`、`192.168.50.0/24`、`enp1s0` 都是示例。不要直接照抄 IP、网段或网卡名称。先获得学校对域名管理、服务器接入、数据处理和网络边界的授权。不要在公开 Wiki 中记录真实内网拓扑、密钥、学生信息或生产账号。

## 1. 安装 Debian 13

1. 从 [Debian 官网](https://www.debian.org/distrib/) 下载相应架构的安装镜像，核验官方校验文件和签名；使用可信工具写入 U 盘。写盘会清除目标设备，务必核对盘符和备份。
2. 从 U 盘以 UEFI 模式启动，选择 Graphical install，配置语言、键盘、时区和网络。没有额外要求时采用 DHCP。
3. 设置主机名（例如 `banira-server`）、维护账号及强密码。学校有既定分区、加密或备份规范时优先遵循；安装前确认目标磁盘，避免擦除已有数据。
4. 配置 APT 镜像。可选择国内镜像或输入 `mirrors.hust.edu.cn`、目录 `/debian/`；HTTP 代理仅在学校提供授权代理时填写。
5. 软件选择：可只选 SSH server 和 standard system utilities；需要图形界面时额外选择 KDE Plasma 或 Xfce 之一。不要为 Banira 勾选 web server（Apache 可能占用端口）。
6. 安装 GRUB 引导器，按安装器提示拔出 U 盘并重启。GRUB 是引导程序，systemd 是启动后的服务管理器；无需为了 Docker 改成 systemd-boot。

图形安装器通常可用 `Ctrl+Alt+F2` 打开 Shell，`Ctrl+Alt+F5` 返回图形安装界面（以实际虚拟终端为准）。KDE 会话可用 `echo "$XDG_SESSION_TYPE"` 查看 X11/Wayland，二者均不影响 Docker。

## 2. 配置管理员权限

若普通用户没有 sudo 权限，且你持有校方授予的 root 管理权限：

```bash
whoami
su -
apt update
apt install sudo
usermod -aG sudo YOUR_ADMIN_USERNAME
exit
```

将 `YOUR_ADMIN_USERNAME` 改为授权的维护用户名。注销并重新登录，再检查：

```bash
id
sudo whoami
```

应输出 `root`。不要向学生或普通教师授予系统管理权限。

## 3. 配置华科 APT 软件源

先确认系统和当前源：

```bash
cat /etc/os-release
ls /etc/apt/sources.list.d/
```

备份原配置后，使用 [HUST 官方换源工具](https://mirrors.hust.edu.cn/docs/)（优先查看脚本再执行）：

```bash
sudo apt install ca-certificates curl
sudo cp -a /etc/apt "/root/apt-before-mirror-$(date +%Y%m%d-%H%M%S)"
curl -fsSLo hustmirror-cli https://mirrors.hust.edu.cn/get
less hustmirror-cli
sudo sh hustmirror-cli -i
```

选择 Debian；自动生成配置可选 Y；保留官方安全更新源选 Y；不需要源码仓库时 `Use source code?` 选 N。菜单随工具版本变化，以实际帮助为准。也可按照 [Debian 镜像帮助](https://mirrors.hust.edu.cn/docs/debian/) 手动修改 DEB822 格式的 `debian.sources`，仅替换常规仓库 URI，保留安全仓库 `trixie-security` 和签名配置。不要同时保留重复的旧条目。

```bash
sudo apt update
```

若出现签名错误、Release 文件缺失或网络失败，停止并核对镜像站、系统时间和原配置；不要关闭签名验证。若镜像不可用，恢复备份或使用 Debian 官方源。

## 4. 更新系统与检查时间

```bash
sudo apt update
sudo apt full-upgrade
sudo reboot
```

重启后：

```bash
uname -r
free -h
df -h
lsblk
timedatectl status
```

确认时间同步（证书验证依赖正确时钟）；若需要时区，由学校管理员设置，例如 `sudo timedatectl set-timezone Asia/Shanghai`。更新失败时先解决 APT 问题再继续。

## 5. 确认校园网与地址分配

```bash
ip -br addr
ip route
nmcli device status
nmcli -f IP4,DHCP4 device show enp1s0
```

用实际网卡名称替换 `enp1s0`。检查 IPv4、前缀长度、网关、DNS、DHCP 服务器与租期。测试解析与 HTTPS 出站：

```bash
getent ahostsv4 mirrors.hust.edu.cn
curl -I --max-time 15 https://github.com
```

推荐由校方 DHCP 管理员保留地址；DHCP 租约续期通常不换 IP，但不保证。不要未经确认自行占用 DHCP 池内的地址。若批准手动静态配置，可在 KDE 网络设置中填写校方提供的 IP、前缀、网关、DNS，并在本机控制台操作，以免断开 SSH 后无法恢复。没有固定地址时看第 11 节 DDNS。

RFC 1918 私有 IPv4 范围：`10.0.0.0/8`、`172.16.0.0/12`、`192.168.0.0/16`。`100.64.0.0/10` 是 CGNAT 共享地址，不属于 RFC 1918。Docker 默认桥接网络常用 172.17.0.0/16；若与校园路由重叠，先请网管选择无冲突的 Docker 地址池，避免直接改动已有生产网络。

## 6. 添加 Docker CE 软件源

建议使用 Docker 官方软件包，而不是可能较旧的发行版 Compose。新机先检查是否已经安装冲突的 Docker/Containerd 包：

```bash
dpkg -l | grep -E 'docker|containerd|runc|podman' || true
sudo apt install ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
```

存在旧容器或数据时，不要盲目卸载或删除 `/var/lib/docker`；按 [Docker Debian 安装指南](https://docs.docker.com/engine/install/debian/) 制订迁移方案。

使用官方源（如果华科 Docker CE 镜像已确认有 Trixie 仓库，也可以仅将下面的 URI 改成 `https://mirrors.hust.edu.cn/docker-ce/linux/debian`）：

```bash
sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF2
Types: deb
URIs: https://download.docker.com/linux/debian
Suites: trixie
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF2
sudo apt update
apt-cache policy docker-ce docker-compose-plugin
```

两个包应都有有效候选版本。华科镜像的 Trixie 目录未能在编写本文时直接验证，因此以 `apt update` 的实际结果为准，不要用其他 Debian 版本仓库凑数。

## 7. 安装 Docker Engine 和 Compose

```bash
sudo apt install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker containerd
sudo docker version
sudo docker compose version
sudo systemctl is-active docker
```

Docker Engine 至少 26.0.0，Compose 至少 2.40.3，Docker 服务为 `active`。Banira 的原生安装器需要调用 Docker；由学校授权的专用维护账号获得 Docker 使用权限后，才能以普通用户运行安装器：

```bash
sudo usermod -aG docker YOUR_ADMIN_USERNAME
```

注销重新登录，运行 `docker info`。**docker 组在常规 rootful Docker 中等价于 root 级权限。** 不得授予普通用户；若学校不允许加入该组，应由已有授权的管理员按其运维制度执行。不要将 Docker socket 改成所有人可写。

## 8. 测试容器与发行网络

```bash
docker run --rm hello-world
curl -I --max-time 15 https://ghcr.io/v2/
curl -I --max-time 15 https://github.com/wd-fz/Banira/releases/latest
```

出现 `Hello from Docker!` 说明基本运行正常。GHCR `/v2/` 返回 401 是 Registry 的认证挑战，不一定是网络故障；最终要以 Banira 实际摘要镜像拉取为准。Docker CE APT 镜像和 Docker Hub/GHCR 容器镜像服务是不同的。

检查 `docker info` 中的 cgroup、内存限制及 CPU/PID 支持；正式环境不应为安装成功而关闭判分 worker 的资源约束。若网络受限，请学校配置批准的代理或使用第 14 节离线包。不要关闭 TLS 验证或使用来源不明的公共镜像代理。

## 9. 端口、防火墙和 SSH

```bash
sudo ss -lntp '( sport = :80 or sport = :443 or sport = :22 )'
sudo systemctl status ssh --no-pager
```

- 80/443 无占用并经批准：使用标准端口。若已有 Caddy/Nginx，交给现有管理员协调，按 [外部 Caddy 接入](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/ingress/external-caddy.md) 配置，或选用获准端口，不要停止其他学校服务。
- 8080/8443 等端口同样支持 HTTPS 与跳转。浏览器访问非标准 HTTPS 端口时需要 `:8443`；证书不绑定端口。普通 A/CNAME 不负责端口映射。
- SSH 仅允许维护网段；未安装时 `sudo apt install openssh-server`。使用授权密钥登录，先在第二个终端确认密钥有效，再按学校规范关闭密码登录和直接 root 登录。修改前 `sudo sshd -t` 检查配置，确认有本地控制台回退渠道，再 reload。
- 不向公网开放 SSH、Docker API、数据库、业务上游和管理接口；校园用户只需获准的 HTTP/HTTPS 端口。无需公网入站 80/443 就能通过 DNS-01 签发。

**Docker 发布端口可能绕过普通 UFW INPUT 规则。** 上游防火墙/校内 ACL 应限制来源到实际批准网段；宿主机还须根据 Docker 的 firewall backend 配置相应转发规则（iptables 后端使用 DOCKER-USER 链；nftables 后端使用专用兼容策略）。参见 [Docker 防火墙说明](https://docs.docker.com/engine/network/packet-filtering-firewalls/)。不要简单执行 `ufw deny` 就认为容器已隔离，也不要关闭 Docker 的防火墙管理。具体规则必须由维护者根据实际网卡、端口、路由和既有策略制定，验证允许网段可访问、其他网段不可访问，并保留恢复方式。

## 10. 域名与 Cloudflare DNS

使用学校授权管理的真实域名，并确保 Cloudflare zone 已激活、权威 NS 已正确委托。域名注册和续费通常收费；免费 DNS、API 和 Let's Encrypt 证书一般无需额外付费。不要开启不需要的付费订阅。

Cloudflare → DNS → Records，创建两条 A 记录：

| 类型 | 名称 | 内容（示例） | 代理 | TTL |
|---|---|---|---|---|
| A | banira | 192.168.50.20 | DNS only（灰云） | Auto 或 60 秒 |
| A | banira-res | 192.168.50.20 | DNS only（灰云） | Auto 或 60 秒 |

对固定 IP，默认 TTL 即可；DDNS 采用 60 秒可缩短缓存时间。若公开 DNS 发布内网地址不符合校方策略或被 DNS rebinding 防护过滤，应使用学校 split DNS（仅校内返回内网 A 记录），公网权威 DNS 仍处理 ACME TXT 验证；不要全局关闭 DNS 安全防护。删除或修正冲突的 A/AAAA/CNAME 记录需经过管理员核对。

```bash
sudo apt install dnsutils
getent ahostsv4 banira.example.org
getent ahostsv4 banira-res.example.org
dig +short A banira.example.org
dig +short A banira-res.example.org
```

两站必须能从服务器和目标校园客户端解析并路由到服务器。公网解析私有 IP 不代表外部可访问，也不是访问控制手段。Cloudflare Universal SSL 证书安装在其代理边缘，Origin CA 证书不被普通浏览器直接信任；本方案使用 Caddy DNS-01 签发的公开可信证书，流量不通过 Cloudflare 代理。

## 11. 可选：DHCP + 内网 DDNS

优先使用静态 DHCP 保留地址。只有校方批准动态发布内网 IP 时才采用 DDNS。若使用校内 split DNS，应更新校内解析系统而非公网 A 记录。

DDNS 与 DNS-01 不同：前者更新两个 A 记录，后者增删 ACME TXT。证书与主机名绑定，IP 改变不必重新签发。选择已审计的 DDNS 工具或由网管维护如下实现：

1. 预先创建两个 DNS-only A 记录；为 DDNS 单独创建 zone 限定的 DNS 编辑令牌，不要复用 ACME 凭据。记录 ID 和 zone ID 由维护者从 Cloudflare API/控制台确认。
2. 将凭据和配置放入 root 专用、权限 0600 的文件。程序只读取指定校园网卡的有效 RFC 1918 IPv4（例如通过 `ip -j -4 addr show dev enp1s0 scope global`）；没有地址、多地址歧义、接口异常时退出，不要获取公网出口 IP。
3. 通过 [DNS Records API](https://developers.cloudflare.com/api/dns/records/) 查询两个已知记录，确认名称和类型无误，仅当 IP 改变时 `PATCH /zones/{zone_id}/dns_records/{dns_record_id}` 更新 `content`；保持 `proxied=false`，TTL 60。检查 HTTP 状态和 JSON `success`。不得修改 ACME TXT 或其他 DNS 记录，不记录令牌。
4. 由管理员配置 systemd timer 每分钟检查一次，或使用 NetworkManager dispatcher 的 `up`、`dhcp4-change` 事件触发同一个受保护的服务；增加互斥、网络超时、有限重试。只发布在校方明确批准的网段内的地址。两条更新可能短时间不同步，需校验两站并报警。
5. 使用通配监听 `--listen-address 0.0.0.0`，否则地址改变后 Docker 可能无法绑定；同时必须按第 9 节落实网段访问控制。若不能安全使用通配监听，改回固定 IP。
6. 在非教学时段以测试域名验证首次同步、续租、网络断开、API 错误和重新启动。DNS TTL 不是恢复时限保证，客户端可能缓存旧地址。DDNS 不是 Banira v0.5.1 安装器内置功能，本文仅给出独立运维实现契约，尚未提供经实机验收的 DDNS 程序。

## 12. 创建 Cloudflare DNS-01 API Token

打开 [API Tokens](https://dash.cloudflare.com/profile/api-tokens) → Create Token，自定义权限：

- Zone → DNS → Edit（DNS Write）
- Zone → Zone → Read
- Zone Resources：Include → Specific zone → 只选择学校授权的域名。

有效期与来源 IP 限制按学校安全规范选择；过期前应提前轮换。若出口 IP 变化，需避免误锁定自动续期。不要使用 Global API Key 或授予所有 zone 权限。

在执行 Banira 安装的维护账号下建立私有文件（仅首次创建；已有文件不要覆盖）：

```bash
mkdir -p "$HOME/.config/banira"
chmod 700 "$HOME/.config/banira"
(umask 077; set -C; : > "$HOME/.config/banira/cloudflare.env")
chmod 600 "$HOME/.config/banira/cloudflare.env"
nano "$HOME/.config/banira/cloudflare.env"
```

写入一行：

```ini
CF_API_TOKEN=REPLACE_WITH_YOUR_TOKEN
```

不要把真实 Token 粘贴进命令行参数、聊天、截图、公开 Wiki 或 Git 仓库。凭据文件必须是普通文件且权限 0600。DNS-01 不依赖公网入站端口，但需要访问权威 DNS、Cloudflare API 和 ACME 服务。Caddy 自行创建 `_acme-challenge` TXT，完成验证后清理并自动续期。

## 13. 在线安装 Banira（推荐）

先核对 [正式 Release](https://github.com/wd-fz/Banira/releases/tag/v0.5.1)，本例固定应用和 CLI 到同一版；后续版本需重新核对最低版本、命令与清单。安装器会校验 CLI 摘要；高保证环境应按照项目发行说明另行验证来源证明（`--require-attestation` 与可信 GitHub CLI/信任根）。

```bash
curl -fsSLo banira-install.sh https://raw.githubusercontent.com/wd-fz/Banira/v0.5.1/deploy/install.sh
less banira-install.sh
```

### A. 中文向导

```bash
bash banira-install.sh --tui --cli-version v0.5.1 --version v0.5.1
```

选择 DNS-01、Cloudflare、两个主机名、凭据文件路径、SQLite、实例目录 `~/banira`、端口、首个教师账号。不要把协议、路径或端口填进主机名。默认保留 HTTP 跳转。选择检查配置并预览，确认后再正式安装。

### B. 参数安装

下面为固定地址示例。若经批准使用 DDNS，可按第 11 节改为通配监听。

```bash
bash banira-install.sh \
  banira.example.org banira-res.example.org \
  --version v0.5.1 --cli-version v0.5.1 \
  --directory "$HOME/banira" \
  --tls-mode dns --dns-provider cloudflare \
  --dns-credentials "$HOME/.config/banira/cloudflare.env" \
  --listen-address 192.168.50.20 \
  --http-port 80 --https-port 443 \
  --teacher teacher01 \
  --dry-run
```

预览应显示正确的两个 HTTPS URL、版本、目录、接入方式和监听端口。预览通过后将末尾 `--dry-run` 改成 `--yes`，在交互终端安装并按提示设置教师姓名和密码。实际安装仍可能因镜像、证书或网络失败而中止。

若只能用非标准端口，将 `--http-port 80 --https-port 443` 改为 `--http-port 8080 --https-port 8443`。只允许 HTTPS 时改为 `--disable-http --https-port 8443`，不要同时指定 HTTP 端口。两个 URL 的 HTTPS 端口必须一致。DNS-01 不要求关闭 HTTP；HTTP 只作跳转，不用于登录或提交数据。

不要再在宿主机安装第二个 Caddy、Certbot、Apache、Node.js 或 Python 运行时来部署容器。生产模式需要两个不同 HTTPS Origin，禁止跳过证书验证。真实 Cloudflare 生产签发尚未见项目的验收记录；v0.5.1 使用模拟 DNS 服务商和测试 CA 验证签发/续期，因此首次上线须做真实测试，必要时先用 `--dns-staging` 和经核验的测试 CA 在隔离环境演练。

## 14. 网络受限时的离线包与混合部署

如果服务器无法访问 GitHub/GHCR，但能访问 DNS API 和 ACME，可在联网准备机下载完整预制包，校验后搬运。`uname -m` 输出 x86_64 选择 amd64，aarch64 选择 arm64。默认 SQLite，不选择 pg18 后缀。

[下载 v0.5.1](https://github.com/wd-fz/Banira/releases/tag/v0.5.1)，同时取得对应 `.sha256`。以 amd64 为例：

```bash
pkg=banira-offline-v0.5.1-amd64
sha256sum -c "$pkg.tar.gz.sha256" && tar -xzf "$pkg.tar.gz"
cd "$pkg"
```

校验失败立即停止；生产应独立验证发行来源证明。离线向导默认内网 CA；不能在完全断网时申请公网证书。

```bash
bash install.sh --import-only --ingress-mode dns --directory "$HOME/banira"
```

该命令只预置 DNS 接入镜像，不代表完成 DNS-01 安装。对于仍有 ACME/DNS 出站的服务器，按项目[接入配置契约](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/network-ingress-contract.md#接入镜像离线包和回退)及[离线安装说明](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/offline-install.md)使用对应版本 CLI、已核验的归档与 manifest、已导入的镜像，并先预览 `install --offline` 路径；不要假定在线引导一定能在 GitHub 不通时成功。v0.5.1 的预制包向导没有直接完成公网 DNS-01 签发的完整流程，混合部署需要实测，不能把镜像预置视为已上线。完全无外网时，使用内网 CA 或学校自有证书，并通过授权流程分发信任根。

## 15. 验证 HTTPS 与容器

```bash
BANIRA="$HOME/banira/bin/banira"
"$BANIRA" status
"$BANIRA" ingress show
"$BANIRA" doctor
docker ps
curl -fsS https://banira.example.org/api/v1/health
curl -fsSI https://banira-res.example.org/sdk/banira.js
curl -sSI http://banira.example.org/
```

非标准端口的 URL 必须添加相应端口。HTTP 响应应重定向至 HTTPS（禁用 HTTP 时此项不适用）。不要使用 `curl -k` 掩盖证书错误。可检查证书颁发者、SAN 和有效期：

```bash
openssl s_client -connect banira.example.org:443 -servername banira.example.org -verify_return_error </dev/null
```

再对资源站执行同样检查。Caddy 容器日志通过 `docker ps` 确认容器名称后执行 `docker logs --tail 100 CONTAINER_NAME`，分享日志前删除 Token、请求路径中可能存在的访问令牌以及个人数据。

`banira doctor` 应核对证书、DNS、应用与 worker 等状态。两站必须分别通过；不要仅以首页打开作为验收依据。

## 16. 创建账号与教学验收

安装时的 `--teacher teacher01` 用于创建首位教师。额外账号和管理员可使用主站容器中的维护脚本。先确定正确实例的 app 容器（多实例时不能任选）：

```bash
docker ps --filter label=com.docker.compose.service=app --format '{{.ID}} {{.Names}}'
```

将 `APP_CONTAINER` 替换为上一步确认的本实例容器名：

```bash
docker exec -it APP_CONTAINER python /opt/banira/scripts/manage.py admin create admin01
docker exec -it APP_CONTAINER python /opt/banira/scripts/manage.py teacher create teacher02
docker exec -it APP_CONTAINER python /opt/banira/scripts/manage.py check-data
```

按交互提示输入密码；禁止在命令行写明文密码。首次登录修改临时密码。管理员与教师账号分开，学生不具有教师或系统权限。

用合成数据开展验收：

- [ ] 在另一台校园电脑访问主站、资源站，证书均无警告。
- [ ] 教师新建测试班级，创建测试学生、导入测试题、发布作业。
- [ ] 学生登录、保存草稿、提交答案，教师可查看成绩。
- [ ] 测试 HTML 作业通过独立资源站加载，学生无法访问其他学生或教师的非授权内容。
- [ ] Python 题试运行、交卷及后台判分正常，worker 心跳健康。
- [ ] 校园内不同授权网段可访问；非授权网段无法访问；无公网直连。
- [ ] 禁用或未批准的 AI、WebDAV、Operations 不对外开放。
- [ ] 学校批准隐私、留存、账号分发、事故处理和备份流程后才导入真实学生数据。

## 17. 备份、恢复与更新

### 手动备份

```bash
"$HOME/banira/bin/banira" backup
"$HOME/banira/bin/banira" doctor
```

CLI 维护备份位于实例 `backups/`；管理后台另有受管备份，两者保留策略不同。CLI 默认 90 天保留策略，后台备份默认 30 天，仍以实例配置为准。备份需涵盖数据库、附件、实例配置、密钥和恢复所需发行清单；后者应单独加密托管。不要只复制运行中的 SQLite 文件，也不要把数据库、Token 或证书私钥放到 GitHub。定期保留异地受控副本，避免所有副本同一磁盘故障。参阅[安全加固](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/security/HARDENING.md)的认证加密备份方法。

### 自动备份（由管理员设置）

下例使用拥有实例及 Docker 权限的维护账号的 systemd 用户服务。确认 `~/banira` 是真实实例目录，先手动备份成功。仅使用授权账户，不应让系统服务以未知用户运行。

```bash
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/banira-backup.service <<'UNIT'
[Unit]
Description=Banira instance backup

[Service]
Type=oneshot
UMask=0077
ExecStart=%h/banira/bin/banira backup
UNIT
cat > ~/.config/systemd/user/banira-backup.timer <<'UNIT'
[Unit]
Description=Daily Banira backup

[Timer]
OnCalendar=*-*-* 02:30:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now banira-backup.timer
systemctl --user start banira-backup.service
systemctl --user list-timers banira-backup.timer
journalctl --user -u banira-backup.service -n 30 --no-pager
```

如需注销后仍运行，由系统管理员为专用维护账号执行 `sudo loginctl enable-linger YOUR_ADMIN_USERNAME`。这是附加运维示例，不是 Banira 已内置的 Docker 定时器。学校已有调度系统时可使用其替代。验证定时触发、任务失败告警、异地副本及容量；安排在非教学时段。

### 恢复演练与升级

```bash
BANIRA="$HOME/banira/bin/banira"
"$BANIRA" check-update
"$BANIRA" update --dry-run
```

无新版时 `check-update` 返回 2 属正常。实际升级前确保备份可读且已演练、同步草稿、安排维护窗口，再按发行说明执行 `update --yes`。业务更新与 CLI 更新不同，不能假定 CLI 会自我更新；按 [部署指南](https://github.com/wd-fz/Banira/blob/v0.5.1/deploy/README.md) 使用可信同架构二进制和 `upgrade-cli`。

中断时先 `status` 再 `resume`；若需要回退，按状态中核对的备份编号，在独立卷先执行 `rollback --backup 编号` 试恢复。只有管理员确认恢复后的班级、成绩、附件、版本和数据损失范围后，才按官方说明使用 `--apply --yes` 切换。不要删除原实例和卷。备份同一数据库类型恢复；PG18 要另备空目标库。

## 18. 开机恢复与日常维护

安排维护窗口后重启服务器，确认：

```bash
systemctl is-active docker
systemctl is-enabled docker
docker ps -a
"$HOME/banira/bin/banira" status
"$HOME/banira/bin/banira" doctor
```

若服务没有恢复，先确认网络、镜像及卷状态，检查容器重启策略和日志。已经留下完整实例记录的安装可在修正原因后使用 `banira restart --yes`。不要重新执行新装覆盖已有实例。确认两个域名、HTTPS、worker、备份定时器在重启后正常，DHCP + DDNS 场景还须验证地址变化后恢复。

日常检查磁盘、备份、证书有效期、Docker 安全更新、系统日志、教师账户状态、网络 ACL。Caddy 的证书与 ACME 账户保存在持久卷中，不能随意删除。DNS 凭据轮换时，先用 `banira tls dns-credentials --credentials-file /安全路径/new.env --zone example.org --yes` 验证并切换，确认两站健康后再撤销旧令牌。

## 常见错误

| 现象 | 处理 |
|---|---|
| sudo 无权限 | 由授权 root 管理员添加 sudo 组，重新登录 |
| `TOOLS_TOO_OLD` | 检查实际 `docker compose version`，安装官方 Compose 插件 |
| Docker permission denied | 核对维护账号授权；不使用 chmod 666 docker.sock |
| GHCR 拉取失败 | 核对 DNS、系统时间、出站 HTTPS、代理、发行摘要，必要时离线预置 |
| `INGRESS_ADDRESS_NOT_ASSIGNED` | 监听 IP 必须为本机已有地址；核对 `ip -br addr` |
| 80/443 已占用 | 与现有代理管理员协调或选批准的端口 |
| 两个域名不通 | 检查 A/AAAA、灰云、校内 DNS、路由、ACL 和缓存 |
| DNS-01 失败 | 检查 zone 授权、Token 有效期、DNS API、权威 NS、ACME、时间及 CAA；不要重复盲目签发 |
| TLS 错误 | 检查证书 SAN、信任链、系统时间及实际端口；禁止跳过验证 |
| 登录循环、资源加载失败 | 检查完整 HTTPS Origin、两个不同主机名与代理配置 |
| worker 不健康 | 查看容器日志、判分沙箱、资源限制和队列，不关闭隔离 |
| `INSTANCE_EXISTS` | 检查已有实例，使用维护命令而非新装 |
| `DOCKER_COMMAND_FAILED` | 查看 `docker ps -a`、相应容器日志和 `journalctl -u docker`；避免删除卷或放宽安全约束 |

## 官方参考

- [Banira v0.5.1 发布页](https://github.com/wd-fz/Banira/releases/tag/v0.5.1)
- [Banira 部署与运维](https://github.com/wd-fz/Banira/blob/v0.5.1/deploy/README.md)
- [DNS-01 内网部署](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/ingress/private-ip-dns01.md)
- [接入契约](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/network-ingress-contract.md)
- [离线部署](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/offline-install.md)
- [安全加固](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/security/HARDENING.md)
- [师生使用指南](https://github.com/wd-fz/Banira/blob/v0.5.1/docs/usage.md)
- [HUST Debian 镜像](https://mirrors.hust.edu.cn/docs/debian/)、[Docker CE 镜像](https://mirrors.hust.edu.cn/docs/docker-ce/)
- [Docker Debian 安装](https://docs.docker.com/engine/install/debian/)、[防火墙](https://docs.docker.com/engine/network/packet-filtering-firewalls/)
- [Cloudflare API Token](https://developers.cloudflare.com/fundamentals/api/get-started/create-token/)、[DNS 记录](https://developers.cloudflare.com/dns/manage-dns-records/)、[TTL](https://developers.cloudflare.com/dns/manage-dns-records/reference/ttl/)
