# 部署 Banira

从 GitHub Releases 下载 `banira-vX.Y.Z.tar.gz` 及同名的 `.sha256` 校验文件。发布包包含已构建的正式版网页、HTML SDK 和已校验的判分沙箱，可用于 Docker Compose 或 systemd 部署。 [GitHub Releases](https://github.com/wd-fz/Banira/releases)

新版本另附 `release-manifest.json`，记录源码提交、数据库修订、归档摘要与升级范围。部署配置已包含在同一归档中。SHA-256 用于核对下载内容。 [生命周期契约与验收](../docs/deployment-lifecycle-report.md)

## 一键离线部署

v0.6.0 候选的 CLI 策略与历史命令兼容性见[版本说明](../docs/lifecycle-052.md)。

从 v0.5.1 起，[下载对应架构的预制包和校验文件](../README.md#下载预制离线包)即可在已装好 Docker 和 Compose 的服务器上安装。优先选 SQLite。核验后解压，运行包内 `bash install.sh`。离线包自带已校验的原生程序与三套入口所需的镜像，默认内网 HTTPS，不查询最新版。新建可指定 `--directory`、`--teacher`、`--dry-run`。已有实例用 `--upgrade` 预览和升级。详见[离线安装与排错](../docs/offline-install.md)。

## GHCR 镜像部署

新版本发布后，从正式 Release 读取清单。SQLite 使用 `images.base.digest`，PostgreSQL 18 使用 `images.postgres["18"].digest`。使用同一个摘要启动三个业务服务。当前 Dockerfile 仅接受 PostgreSQL 18，不能将其他主版本直接交给该客户端。SQLite 专用镜像不包含 PostgreSQL 驱动。见[运行镜像清单](../docs/security/RUNTIME_IMAGE.md)。Caddy 固定到经过验证的镜像索引。

从 v0.5.0 起，标准代理使用项目在 GHCR 构建的 Caddy，镜像名为 `ghcr.io/wd-fz/banira:proxy-运行编号-尝试次数`，同时固定 SHA-256。只包含 Caddy 标准模块。部署及升级时请保留已有的 Caddy 数据卷和本地 CA。镜像站需同步归档中 `deploy/compose.yaml` 指定的代理摘要及对应平台层。历史归档继续从 Docker Hub 获取当时的 `library/caddy`。

从旧版切换时，先在联网中转机和目标机更新并校验 v0.5.0 的原生 CLI，再执行预取、离线打包或导入。准备回退时一并保留旧版归档、镜像、校验材料和数据库备份。已有离线目录继续按原清单校验，不要手动替换其中的代理层。宿主机无需安装 Python。容器内的 Python 3.13 与学生判题用的 CPython 3.12 WASI 相互独立。

```sh
export BANIRA_IMAGE=ghcr.io/wd-fz/banira@sha256:替换为版本清单中的摘要
docker pull "$BANIRA_IMAGE"
docker compose -f compose.yaml -f compose.image.yaml up -d --no-build --wait
```

客户端再用 `gh attestation verify release-manifest.json --repo wd-fz/Banira --signer-workflow wd-fz/Banira/.github/workflows/release.yml --source-ref refs/tags/版本` 验证清单来源。隔离网络可预先下载并校验归档，再在目标服务器使用同版本文件。

## 一键部署

[README 中的安装命令](../README.md#部署正式服务)适用于 Linux amd64 和 arm64。默认使用 SQLite，数据保存在 Compose 命名卷中。在线引导需要 Docker Engine 26+、Compose 2.40.3+、Bash、curl 和 `sha256sum`。启用 `--require-attestation` 时另需 GitHub CLI。

首次引导信任 GitHub 的 HTTPS 连接和固定的 `wd-fz/Banira` 发行路径。脚本核对原生 CLI 的 SHA-256。启用证明策略后同时校验发行工作流与标签。可以用 `--cli-version` 固定 CLI 版本，`--version` 选择应用版本。离线主机使用介质上已验证的 `banira-linux-amd64` 或 `banira-linux-arm64`，直接执行 `bundle verify`、`bundle import` 和 `install --offline`。

### 中文终端向导

下载 `banira-install.sh` 后，在 SSH 或本机终端运行 `bash banira-install.sh`。使用方向键或数字选中一项，回车确认。方括号内是默认值，直接回车保留。菜单按 `q` 退出，输入框中可输入 `:q` 退出。在要求提供凭据、证书链或私钥文件时，输入 `:b` 可返回重新选择。设置 `NO_COLOR=1` 可关闭配色，`TERM=dumb` 使用纯文本编号菜单。

1. 选择接入方式。公网自动证书使用 80/443，校园内网证书需要给终端分发可信根证书。也可以使用学校自有证书、已有反向代理或 DNS-01。只填写凭据文件的路径，不在菜单中粘贴任何密钥。
2. 填写主站和资源站的两个不同域名，例如 `banira.school.test` 和 `files.school.test`。不要填协议、路径或端口。
3. 核对配置。默认在线安装最新版、使用 SQLite。选「端口」修改监听 IPv4 和可配置的端口。内网、自有证书和 DNS-01 模式下，HTTP 端口填 `off` 可只开放 HTTPS。选「实例」设置目录、Compose 项目名和首位教师账号。教师密码在服务启动后单独设置。
4. 选择「检查配置并预览」。原生 CLI 会校验配置并检测 DNS 和本机端口。端口已占用或域名尚未解析时，请先修正。在线向导的预览不检查离线包内容、数据库连通性和公网可达性。正式安装需在确认页输入 `y`，直接回车返回配置菜单。

```sh
# 只预览，既不写入实例目录，也不启动容器
bash banira-install.sh --dry-run

# 带着已知的域名进入菜单
bash banira-install.sh banira.school.test files.school.test --tui --tls-mode internal

# 离线主机先将对应版本的包导入同一实例目录。arm64 请替换两个文件名。
bash banira-install.sh --cli ./banira-linux-amd64 --cli-checksum ./banira-linux-amd64.sha256 \
  --offline --version v0.5.0 --directory "$HOME/banira"
```

传入完整双域名、`--yes`、`--json`、`--no-tui`、高级 CLI 参数或重定向输入输出时，脚本默认沿用原生 CLI 行为。需要 JSON 预览时显式提供双域名和 `--dry-run --json`。强制打开 `--tui` 需要交互终端，且只接受向导可展示的选项。已指定的离线模式和发布证明要求会保留。直接调用 `banira install` 仍可使用原生问答。

向导可搭配 v0.5.0 发布的 CLI 使用。固定 v0.4.0 等缺少端口参数的旧 CLI 时，脚本自动沿用旧版问答。显式指定 `--tui` 会提示升级 CLI 或改用 `--no-tui`。

## 宿主机维护命令

已安装 v0.6.0 或更高版本时，可用 `banira upgrade-cli --check` 查新版，`banira upgrade-cli --dry-run` 验证，`banira upgrade-cli --yes` 安装。此命令与应用更新独立。[离线更新和故障恢复](../docs/lifecycle-052.md#p2cli-自更新)

运行 `banira check-update --all` 查看应用、CLI 和维护代理的版本，运行 `banira update --all --dry-run` 预览组合变更。详见[更新顺序和恢复](../docs/lifecycle-052.md#p4-统一版本和组合更新)。

从 v0.3.0 或 v0.5.1 迁移时，下载并校验发行版的独立二进制。运行 `./banira-linux-amd64 --root "$HOME/banira" upgrade-cli --checksum ./banira-linux-amd64.sha256 --yes`。arm64 使用对应产物。`--restore-previous` 可恢复同一实例以前的启动器和代理单元。业务数据的恢复由 `rollback` 实施。 [部署体验实施记录](../docs/deployment-experience-report.md)

安装后的 Rust CLI 位于 `~/banira/bin/banira`，用 `--root` 可指定其他实例。`config/` 只对宿主机维护者开放，`state/`、`backups/` 和 `releases/` 存放事务记录、已验证备份和部署文件。

```sh
./banira-linux-amd64 --root "$HOME/banira" adopt --dry-run
./banira-linux-amd64 --root "$HOME/banira" adopt
~/banira/bin/banira status --json
~/banira/bin/banira check-update
~/banira/bin/banira doctor
~/banira/bin/banira backup
```

接管要求旧实例已运行，并沿用原项目名、卷、配置、Caddy 文件和密钥。实际接管前先生成备份。`--require-attestation` 可在安装时启用发布证明检查。`check-update` 无可用新版时返回 2。预检失败返回 3，运维命令执行失败返回 4。指定 PostgreSQL 时用 `--env-file` 提供连接配置并用 `--pg-major` 指定对应主版本。

| 参数 | 用途 |
|---|---|
| `--directory 路径` | 指定新建的安装目录，默认 `~/banira` |
| `--version vX.Y.Z` | 指定 GitHub Release，默认最新正式版本 |
| `--teacher 账号` | 启动后交互式创建教师。省略时跳过教师创建 |

新版安装若留下实例记录，用 `banira doctor` 查看状态，修正配置后运行 `banira restart --yes`。旧版安装可以在安装目录的 `deploy/` 下重新执行 `docker compose up -d --build --wait`。校内证书、PostgreSQL 和 WebDAV 的设置见手动部署步骤。

### 网络接入

Rust CLI 从 `config/ingress.json` 派生公开 HTTPS Origin、监听和 Compose 配置。默认仍使用 HTTP 80 和 HTTPS 443。通过 `banira ingress show` 查看有效配置，使用 `banira ingress configure --dry-run` 预览管理式监听变更。 [配置契约](../docs/network-ingress-contract.md)

- 校园 DNS 与设备信任分发。 [内网 CA 部署](../docs/ingress/lan-internal-ca.md)
- 可用端口与指定 IPv4。 [80/443 被占用时部署](../docs/ingress/custom-ports.md)
- 现有代理与同机 loopback 上游。 [Nginx 接入](../docs/ingress/external-nginx.md) · [Caddy 接入](../docs/ingress/external-caddy.md)
- Cloudflare、腾讯云、阿里云或华为云托管 DNS。 [公网域名与内网 IP](../docs/ingress/private-ip-dns01.md)

### 更新和恢复

`banira update --dry-run` 下载并校验候选包，检查当前服务、数据库、剩余空间、证书和教学活动。选择维护时段后运行 `banira update --yes`。旧安装首次切换期间，升级页面可能短暂不可达。内部 CA 放在实例的 `config/ca.pem`，实例沿用原 Caddy 配置和证书卷。

使用自制目录或旧版 CLI 离线更新时，先准备 `release-manifest.json`、对应归档和固定摘要镜像。传入 `--manifest 文件 --archive 文件 --offline`，需要证明时同时传入 `--proof 文件`。离线 Docker 需已具备接入模式对应的镜像。使用 `bundle create --ingress-mode external` 准备外部代理部署，或用 `--ingress-mode dns` 预置 DNS 镜像。已加载的本地构建另加 `--local-build`。

### 高级运维与自制历史离线目录

`banira doctor --network` 检查 GitHub Releases、GHCR、DNS、TLS 及 Docker daemon 的代理配置。CLI 默认读取 `HTTPS_PROXY`、`HTTP_PROXY`、`NO_PROXY`，可用宿主机 `config/network.json` 覆盖，权限设置为 `0600`。Docker daemon 的镜像拉取代理由运维账号单独配置。

| 可选字段 | 作用 |
|---|---|
| `proxy`、`noProxy` | HTTP/HTTPS 正向代理和绕过规则 |
| `caFile` | 通过受控渠道取得的学校代理 CA PEM |
| `releaseCache` | HTTPS 静态归档目录，目录中按 `版本/归档名` 保存发行包 |
| `imageMirror` | 可信 HTTPS OCI 镜像站，保留 `wd-fz/banira` 仓库路径 |
| `mirrorUser`、`mirrorPassword` | 镜像站 Basic Auth，仅发送到配置的镜像站 |
| `releaseCaches`、`imageMirrors`、`fallbackToOfficial`、`retry` | [按序缓存、镜像路径映射和限流退避](../docs/lifecycle-052.md#p3-下载源和诊断)，用 `doctor --network --details` 匿名诊断 |

发行版与摘要由 GitHub 官方清单确定。`banira prefetch --version vX.Y.Z` 会核对归档并预置镜像。联网中转机使用 `banira bundle create --version vX.Y.Z --arch amd64 --output ./offline` 生成离线目录，arm64 使用 `--arch arm64`，PG18 另外指定 `--pg-major 18`。

将目录传到学校主机，先运行 `banira bundle verify ./offline`，再运行 `banira bundle import ./offline`。导入后可用 `banira install --offline --version vX.Y.Z` 或 `banira update --offline --version vX.Y.Z`，保留原有域名及数据库参数。开启证明策略时，为校验和导入分别提供来自可信渠道的 `--trusted-root 文件`，在直接使用旧式离线参数时还需 `--proof 文件`。备份、代理密码和学校私钥保存在各自的宿主机受限目录。

### 校园 HTTPS 向导

在交互终端运行 `banira install` 可选择主站与资源站域名、HTTPS 模式、数据库与发行来源。用 `banira install --dry-run --app-host banira.school.example --resource-host res.school.example --tls-mode internal` 预览 DNS、监听端口、目录和备份策略。自动化可显式传入两个域名和所需参数。PG18 另传入 `--pg-major 18 --env-file 私有环境文件`，在文件中配置 `BANIRA_DATABASE_URL`。

| 模式 | 部署方式 |
| --- | --- |
| `public`（默认） | 为两个不同主机名配置公网 DNS 并开放 TCP 80、443。Caddy 使用 ACME 签发并续期。CLI 预检宿主的解析与端口，启动后核对两个 HTTPS 入口。 |
| `internal` | 配置校园 DNS 指向 Compose 主机。Caddy 使用持久化内部 CA。CLI 输出 `config/ca.pem` 和 DER SHA-256 指纹。管理员核验后通过学校信任管理流程分发根证书。`banira tls export-ca` 可再次获取指纹。 |
| `custom` | 提供 `--cert-file 完整证书链.pem --key-file 私钥.pem`。私有 CA 可以通过 `--ca-file 根证书.pem` 指定。CLI 校验证书有效期、两个域名的 SAN、密钥匹配、完整链，将密钥存入权限受限的目录并仅向 Caddy 提供只读挂载。 |

更换学校证书时运行 `banira tls renew --cert-file 新证书链.pem --key-file 新私钥.pem --yes`。需要更换受信根时同时指定 `--ca-file`。CLI 重新载入 Caddy 并检查两个入口，保留 Compose 数据卷。`banira doctor` 会报告证书链、信任、有效期和域名问题。报表中的 `site` 表示实例保留管理员维护的 `config/compose.Caddyfile`，证书由原流程管理。

正式部署需要双 Origin HTTPS。合成数据演示仍由静态 Pages 提供，可体验四套界面。 [Banira 演示](https://wd-fz.github.io/Banira/)

遇到中断先查看 `banira status`，再运行 `banira resume`。若返回 `RECOVERY_REQUIRED`，记录事务和备份编号。`banira rollback --backup 编号` 在独立卷试恢复。核对快照时间和受影响的数据后，用 `--apply --yes` 切换。PostgreSQL 额外需要 `--postgres-target 文件`，文件权限为 `0600`，内容为专用空数据库的连接 URL。每次试恢复需使用独立空库，试恢复后的库留给运维员复核。原生产卷和旧库保留。若故障库无法备份，在确认原库、卷和日志保全后可明确使用 `--retain-unhealthy`。

检查备份容量时，`banira doctor` 默认使用 2 GiB 可用空间及 30 天备份年龄阈值。可在宿主机 `config/instance.json` 的 `backupPolicy` 中配置 `minimumFreeBytes` 和 `warnAfterDays`。升级前还会根据当前数据库及附件大小估算额外空间。

`banira prune-backups` 预览超龄备份，默认保留期限为 90 天，可用 `backupPolicy.retainDays` 覆盖。用 `--apply --yes` 执行清理。保留最近的有效备份、当前与上一版本各自最近的有效备份，以及事务关联的备份。`banira resume` 返回退出码 5 时需要宿主机恢复。

### 宿主机维护代理

默认部署只需 CLI。启用 Web 申请时，在持有该实例与 Docker 权限的专用运维账号下执行 `banira agent install --yes` 和 `banira agent enable --yes`。Linux 用户服务需要有效的 systemd 用户会话。需要开机后台运行时由宿主机管理员为该账号执行 `loginctl enable-linger 运维账号`。安装后的 Web 申请默认等待 `banira approve 申请编号 --yes`。可在宿主机安装时显式选择 `--auto-approve-stable`，代理仍会检查镜像摘要、当前版本、维护期和教学状态。

状态与请求是两个独立的文件目录，只有主站容器看到它们，状态目录只读。从旧版接管的实例先由宿主机 CLI 完成一次升级，再启用代理。代理用户日志通过 `journalctl --user -u 单元名` 查看。CLI 独立升级由可信发行的原生二进制执行 `upgrade-cli`，并在切换时验证同一用户单元的心跳。

Web 管理员可从「管理后台 → 系统更新」检查发行版、选择学校时区下的维护时段并输入当前密码。申请与审计先提交到业务数据库，由主站的持久队列补送。批准后仍需等到维护窗口。切换期间主站可能离线，重新连接后页面会读取代理记录。在代理开始停写之前可撤销，遇到修订冲突时以最新代理状态为准。现有一键部署、手动 Compose 和独立 systemd 部署均可照常使用。

离线校园可在宿主机用 `banira agent install --offline-manifest 文件 --offline-archive 文件 --yes` 指定批准源。相应镜像须已加载。若预先构建了 `banira-server:版本`，再加 `--offline-local-build`。审批记录会固定归档 SHA-256，并在停写前再次检查维护截止时间。

## Docker Compose 手动部署

服务器需要 Docker Engine 26 或更新版本，以及支持卷子路径挂载的 Docker Compose v2。准备两个不同的域名并解析到服务器，开放 TCP 80 和 443 供 Caddy 申请证书。首次构建需要访问基础镜像仓库和 Python 软件包仓库。

将示例版本换成已下载的版本。解压后复制环境模板，编辑两个域名，并用 `openssl rand -hex 32` 分别生成两个密钥填写进去。

```sh
sha256sum -c banira-vX.Y.Z.tar.gz.sha256 && tar -xzf banira-vX.Y.Z.tar.gz
cd banira-vX.Y.Z/deploy
umask 077
cp compose.env.example .env
${EDITOR:-nano} .env
docker compose up -d --build --wait
docker compose exec app python /opt/banira/scripts/manage.py teacher create teacher
```

启动时会自动执行数据库迁移，迁移完成后启动后台 worker。默认使用 SQLite，数据和 HTTPS 证书保存在 Docker 命名卷中。主站和独立资源站各有一个容器，资源站只读挂载公开作业目录。创建老师时按提示输入姓名和临时密码，再通过主站域名登录。

```sh
curl -fsS https://banira.example.edu.cn/api/v1/health
curl -fsSI https://banira-res.example.net/sdk/banira.js
```

- 已有 PostgreSQL 时，在 `.env` 填写 `BANIRA_DATABASE_URL`，并设置 `BANIRA_PG_MAJOR` 为服务器的主版本，镜像会安装对应的备份工具。可选 WebDAV 等主站参数放在 `.env.app`。 [数据库和 WebDAV 设置](../docs/deployment.md#存储与-webdav)
- 仅在校园网内使用时，可在 `compose.Caddyfile` 两个站点块内加入 `tls internal` 并在终端信任 Caddy 的 CA，或配置学校已有的证书。

### Compose 升级与备份

在旧版本的 `deploy/` 中停止写入，再把备份保存到宿主机。备份成功后继续升级。

```sh
umask 077
docker compose stop
docker compose run --rm --no-deps -T app /bin/sh -ec \
  'python /opt/banira/scripts/manage.py backup /tmp/banira.zip >&2
   cat /tmp/banira.zip' > "$HOME/banira-before-upgrade-$(date +%Y%m%d-%H%M%S).zip"
```

校验并解压新版本，把原来的 `.env`、可选的 `.env.app` 和自定义证书配置复制到新版 `deploy/`。进入该目录执行 `docker compose up -d --build --wait`。Compose 项目名为 `banira`，新旧版本共用持久卷。保留升级前的发布包和数据备份。

确认要用指定的备份替换当前数据后，在备份对应版本的 `deploy/` 执行恢复。`--yes` 用于从标准输入传入 ZIP 时确认恢复。

```sh
docker compose stop worker app resources
docker compose run --rm --no-deps -T app /bin/sh -ec \
  'cat > /tmp/banira.zip
   umask 027
   python /opt/banira/scripts/manage.py restore --yes /tmp/banira.zip' < /path/to/banira-backup.zip
docker compose up -d --build --wait
docker compose exec app python /opt/banira/scripts/manage.py check-data
```

跨版本回退时，用升级前的发布包把备份恢复到独立数据目录和空库。检查后再为旧版本切换生产配置。PostgreSQL 可新建目标库并在旧版 `.env` 指向它。SQLite 的试恢复可以使用单独的 Compose 项目名，以建立独立数据卷。 [升级和恢复说明](../docs/deployment.md#备份恢复与账号维护)

## 发布新版本

维护者在验收全部通过后推送版本标签。Actions 验证两个原生静态二进制、两个数据库变体、断网升级与独立恢复，发布归档、镜像索引、CLI、SHA-256、SPDX SBOM 和来源证明。`cli-manifest.json` 记录同一标签及提交的 CLI 资产和摘要。历史客户端沿用原 `release-manifest.json` v1。

从 v0.5.1 起，标签工作流先锁定已扫描的镜像、归档和原生 CLI，签发内部证明。四份离线包必须分别完成解压、断网安装、历史升级与回退，x86_64 的 SQLite 包还会在 Arch Linux 虚拟机中安装。随后签发 `offline-provenance.jsonl`，按 `offline-index.json` 和完整资产列表核对草稿后才公开。失败时检查对应 job 并重跑失败项。勿改写公开附件，已发布字节与重跑不符时需调查。详见[实施与验收记录](../docs/offline-release-report.md)。

```sh
git tag -a v0.1.0 -m "Banira v0.1.0"
git push origin v0.1.0
```

带 `-rc.1` 的标签发布为预发行版。手动运行 **Publish Banira release** 可在 Actions 下载试打包产物。 [发布工作流](../.github/workflows/release.yml)

## systemd 部署

以下步骤直接在 Ubuntu 24.04 或 Debian 12 上运行 Flask 应用，因此应用进程需要 Python。Compose 的宿主机运维使用前述 Rust CLI。配置原理和维护命令见 [部署与运维](../docs/deployment.md)。

| 文件 | 放到哪里 | 作用 |
|---|---|---|
| [banira.env.example](banira.env.example) | `/etc/banira/banira.env` | 主站配置 |
| [resource.env.example](resource.env.example) | `/etc/banira/resource.env` | 资源站配置 |
| [banira.service](banira.service) | `/etc/systemd/system/` | 主站服务 |
| [banira-resource.service](banira-resource.service) | `/etc/systemd/system/` | 资源站服务 |
| [banira-worker.service](banira-worker.service) | `/etc/systemd/system/` | 后台任务 |
| [banira-backup.service](banira-backup.service)、[banira-backup.timer](banira-backup.timer) | `/etc/systemd/system/` | 每日自动备份 |
| [Caddyfile](Caddyfile) | `/etc/caddy/Caddyfile` | HTTPS 反向代理 |

## 0. 准备

- 一台 Linux 服务器：2 核 CPU、2 GB 内存、20 GB 磁盘足够一个年级使用。
- **两个主机名**，都解析到这台服务器的 IP：
  - 主站，例如 `banira.example.edu.cn`：老师和学生登录、答题的地方。
  - 资源站，例如 `banira-res.example.net`：运行老师上传的 HTML 互动作业。它必须和主站不是同一个主机名，最好是另一个域名，这样作业里的脚本碰不到主站的登录状态。
- 服务器的 80 和 443 端口对外开放，Caddy 用它们自动申请 HTTPS 证书。只在校园网内使用时，见第 7 步末尾的说明。

下文中把 `banira.example.edu.cn` 和 `banira-res.example.net` 换成你自己的域名。

## 1. 安装系统软件

```sh
sudo apt update
sudo apt install -y curl ca-certificates gnupg debian-keyring debian-archive-keyring apt-transport-https

# uv（管理 Python 和后端依赖）
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin sh

# Caddy（HTTPS 反向代理，自动申请证书）
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
```

用 `uv --version` 和 `caddy version` 检查工具是否安装成功。

## 2. 建账号和目录

主站和资源站用两个不同的系统账号运行：资源站账号只能读公开的作业文件，读不到数据库和密钥。

```sh
sudo useradd --system --home /var/lib/banira --shell /usr/sbin/nologin banira
sudo useradd --system --no-create-home --shell /usr/sbin/nologin banira-res
sudo usermod -aG banira banira-res          # 让资源站能读公开作业

sudo install -d -o banira -g banira -m 750 /var/lib/banira
sudo install -d -o banira -g banira -m 700 /var/lib/banira/private   # 数据库只有主站能进
sudo install -d -o banira -g banira -m 700 /var/backups/banira
sudo install -d -o root -g root -m 755 /etc/banira
```

## 3. 安装发布包

```sh
sha256sum -c banira-vX.Y.Z.tar.gz.sha256
sudo install -d /opt/banira
sudo tar --strip-components=1 -xzf banira-vX.Y.Z.tar.gz -C /opt/banira
sudo chown -R banira:banira /opt/banira
sudo -u banira env UV_PYTHON_INSTALL_DIR=/opt/banira/.python uv sync --project /opt/banira/backend --locked --no-dev --python 3.12
```

最后一条会在 `/opt/banira/backend/.venv` 里装好后端和 Python 3.12，服务直接用这里的程序运行。

## 4. 写配置

生成两个随机密钥（运行两次，各用一个）：

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

```sh
sudo cp /opt/banira/deploy/banira.env.example /etc/banira/banira.env
sudo cp /opt/banira/deploy/resource.env.example /etc/banira/resource.env
sudo nano /etc/banira/banira.env       # 填 SECRET_KEY、RESOURCE_KEY 和两个域名
sudo nano /etc/banira/resource.env     # 填同一个 RESOURCE_KEY 和同样的两个域名

sudo chown banira:banira /etc/banira/banira.env && sudo chmod 600 /etc/banira/banira.env
sudo chown root:banira-res /etc/banira/resource.env && sudo chmod 640 /etc/banira/resource.env
```

注意：

- 两个文件里的 `BANIRA_RESOURCE_KEY` 必须相同；`BANIRA_SECRET_KEY` 只写在主站文件里。
- 两个 Origin 都以 `https://` 开头，结尾不带 `/`。
- 密钥一旦使用就不要再改：改了 `SECRET_KEY` 所有人需要重新登录。

### 选数据库：SQLite 还是 PostgreSQL

默认用 **SQLite**：数据库就是一个文件，不用另装服务，一所学校几百名学生同时交卷也够用（测试里 120 人同时交卷全部成功）。下面几种情况建议用 **PostgreSQL**：

- 学校已有 PostgreSQL 服务器和 DBA，希望统一管理和备份；
- 数据库要放在另一台机器上；
- 学生规模很大（上千人同时在线）。

用 SQLite 直接进入第 5 步。用 PostgreSQL 先做下面的「改用 PostgreSQL」。

### 改用 PostgreSQL（可选）

在同一台服务器上安装 PostgreSQL，建账号和数据库（`数据库密码` 换成你生成的随机密码）：

```sh
sudo apt install -y postgresql
sudo -u postgres psql -c "CREATE ROLE banira LOGIN PASSWORD '数据库密码'"
sudo -u postgres psql -c "CREATE DATABASE banira OWNER banira ENCODING 'UTF8' TEMPLATE template0"
```

然后在 `/etc/banira/banira.env` 里取消 `BANIRA_DATABASE_URL` 那一行的注释并填好：

```sh
BANIRA_DATABASE_URL=postgresql://banira:数据库密码@127.0.0.1:5432/banira
```

说明：

- 数据库在另一台机器上时，把 `127.0.0.1` 换成它的地址，并在 URL 末尾加 `?sslmode=require` 走加密连接。
- 密码里有 `@`、`/`、`:` 等符号时，要写成 URL 编码（如 `@` 写成 `%40`），或者干脆生成只含字母数字的密码。
- 备份和恢复用 `pg_dump` / `pg_restore`，服务器上要有**与数据库同一主版本**的 PostgreSQL 客户端（同机安装时已经有了；远程数据库装 `postgresql-client-16` 这类包）。版本不一致时命令会直接提示；装了多个版本时，在 `banira.env` 里用 `BANIRA_PG_BIN=/usr/lib/postgresql/16/bin` 指定。
- 资源站不连数据库，`resource.env` 不用改。
- 已有 SQLite 数据想迁到 PostgreSQL：本项目的备份只能恢复到同一种数据库。数据不多时，建议在新系统里重新建班导入；需要完整迁移可用 [pgloader](https://pgloader.io) 把 `db.sqlite3` 导入已执行过 `db upgrade` 的 PostgreSQL 库。

## 5. 初始化数据库、判分沙箱和第一位老师

下面定义一个小命令，以 `banira` 身份、带上主站配置运行维护脚本：

```sh
banira-manage() {
  sudo -u banira sh -c 'set -a; . /etc/banira/banira.env; set +a; cd /opt/banira && umask 027 && backend/.venv/bin/python scripts/manage.py "$@"' _ "$@"
}

banira-manage db upgrade                  # 建表（以后升级也用它）
banira-manage teacher create teacher      # 创建老师账号，按提示输入姓名和临时密码
```

发布包已包含判分沙箱。可运行 `banira-manage python install` 测试沙箱能否执行 Python。

## 6. 启动服务

```sh
sudo cp /opt/banira/deploy/banira.service /opt/banira/deploy/banira-resource.service \
        /opt/banira/deploy/banira-worker.service \
        /opt/banira/deploy/banira-backup.service /opt/banira/deploy/banira-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now banira banira-resource banira-worker banira-backup.timer
systemctl status banira banira-resource banira-worker --no-pager
```

三个服务都应显示 `active (running)`。Caddy 访问主站的 5000 端口和资源站的 5001 端口，worker 无需监听端口。

## 7. 配置 HTTPS

```sh
sudo cp /opt/banira/deploy/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile            # 把两个示例域名换成你的
sudo install -d -o caddy -g caddy /var/log/caddy
sudo systemctl reload caddy
```

几十秒后证书就签好了。打开 `https://你的主站域名`，用第 5 步创建的老师账号登录。第一次登录会要求修改密码。

**只在校园网内使用**（外网访问不到，Caddy 申请不到公网证书）：在 Caddyfile 每个站点块里加一行 `tls internal`，Caddy 会用自建 CA 签发证书。然后把 `/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt` 安装到学校电脑的受信任根证书里；或者用学校已有的证书，写成 `tls /path/cert.pem /path/key.pem`。

## 8. 检查是否正常

```sh
curl -sI https://banira.example.edu.cn | head -1                    # HTTP/2 200
curl -s https://banira.example.edu.cn/api/v1/auth/me                # {"viewer":null}
curl -sI https://banira-res.example.net/sdk/banira.js | head -1     # HTTP/2 200
banira-manage check-data                                            # 数据完整性检查
```

然后在网页里走一遍：老师建班级、建学生、导入 `examples/native-hwf.json`、发布；用学生账号答题、运行编程题、交卷。

## 日常维护

**升级到新版本**。下载并校验新发布包。在下载目录执行以下步骤，保留旧应用目录和迁移前备份。

```sh
sha256sum -c banira-vX.Y.Z.tar.gz.sha256
sudo systemctl stop banira banira-resource
stamp=$(date +%Y%m%d-%H%M%S)
banira-manage backup "/var/backups/banira/before-upgrade-$stamp.zip"
sudo mv /opt/banira "/opt/banira-before-$stamp"
sudo install -d /opt/banira
sudo tar --strip-components=1 -xzf banira-vX.Y.Z.tar.gz -C /opt/banira
sudo chown -R banira:banira /opt/banira
sudo -u banira env UV_PYTHON_INSTALL_DIR=/opt/banira/.python uv sync --project /opt/banira/backend --locked --no-dev --python 3.12
banira-manage db upgrade
sudo systemctl start banira banira-resource
sudo cp /opt/banira/deploy/banira-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now banira-worker
```

**备份**：`banira-backup.timer` 每天 02:30 把数据库和附件打包到 `/var/backups/banira/`，保留 30 天。SQLite 和 PostgreSQL 都用同一条命令：SQLite 打包数据库文件快照，PostgreSQL 打包 `pg_dump` 的导出；备份期间写操作会短暂等待，保证数据库和附件一致。请再把这个目录定期复制到另一台机器或学校的存储上。手动备份：`banira-manage backup /var/backups/banira/手动.zip`。

**恢复**：

```sh
sudo systemctl stop banira-worker banira banira-resource
banira-manage restore /var/backups/banira/banira-20261203-0230.zip
sudo systemctl start banira banira-resource banira-worker
banira-manage check-data
```

恢复前，当前的数据会先保存到 `/var/lib/banira/before-restore-时间/`（PostgreSQL 连同一份 `db.pgdump`），恢复出错时可以用它还原。

**账号**：

```sh
banira-manage teacher create 用户名        # 再加一位老师
banira-manage reset-password 用户名        # 忘记密码时重设临时密码
banira-manage teacher deactivate 用户名    # 停用离职老师
banira-manage prune-audit                  # 清理过期日志和会话
```

## 常见问题

| 现象 | 原因和处理 |
|---|---|
| `systemctl status banira` 显示 `Set BANIRA_SECRET_KEY ...` | 配置文件里没填密钥，或密钥短于 32 个字符。 |
| `Production origins require HTTPS` | 两个 Origin 必须是 `https://`。 |
| `... require different hostnames` | 主站和资源站用了同一个主机名，换一个。 |
| 打开网页显示 `Banira frontend has not been built.` | 请下载 Releases 中的版本安装包，确认 `/opt/banira/frontend/dist/index.html` 已解压。 |
| 登录后马上掉线、提示来源不正确 | Caddyfile 的域名和配置文件里的 Origin 不一致，或 `BANIRA_PROXY_HOPS` 不是 `1`。 |
| HTML 互动作业打不开 | 检查资源站域名的解析和证书；两个配置文件中的 `BANIRA_RESOURCE_KEY` 是否相同；`journalctl -u banira-resource`。 |
| 编程题一直“待批改” | 沙箱没装：运行 `banira-manage python install`。 |
| `BANIRA_DATABASE_URL must be a PostgreSQL URL` | URL 要以 `postgresql://` 开头。 |
| 启动报 `connection refused` / `password authentication failed` | PostgreSQL 没启动、地址端口不对，或密码与 `CREATE ROLE` 时不一致。 |
| 备份报 `找不到 pg_dump` 或版本不一致 | 安装与数据库同一主版本的 PostgreSQL 客户端，或用 `BANIRA_PG_BIN` 指向它的 `bin` 目录。 |
| 提示“作业服务繁忙” | 同时交卷的人很多时偶尔出现，稍后重试即可；频繁出现说明磁盘太慢，换 SSD。 |

查看日志：`journalctl -u banira -f`、`journalctl -u banira-resource -f`、`/var/log/caddy/banira.log`。
