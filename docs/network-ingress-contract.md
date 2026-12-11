# 接入配置契约

`banira ingress show --json` 读取宿主配置 `config/ingress.json`。文件采用 UTF-8 JSON，版本由 `schemaVersion` 标记。Rust 拒绝重复字段、未知字段、未知版本、不安全的文件权限和符号链接。配置写入以同目录原子替换完成，并同步文件及目录。升级事务将接入配置纳入摘要。没有该文件的历史实例沿用原配置摘要和 journal 格式。

管理式接入示例：

```json
{
  "schemaVersion": 1,
  "appOrigin": "https://app.school.test",
  "resourceOrigin": "https://files.school.test",
  "endpoint": {
    "mode": "managed",
    "listenAddress": "0.0.0.0",
    "httpPort": 80,
    "httpsPort": 443
  },
  "tlsMode": "internal"
}
```

两个公开 URL 均为完整 HTTPS Origin，使用不同 DNS 主机名和同一个公开 HTTPS 端口。主机名规范化为小写，默认 443 不写入 Origin。非默认端口保留在 Origin 中，证书 SAN 只包含主机名。IP 字面量、凭据、非根路径、查询和片段均被拒绝。

监听地址为 IPv4，`0.0.0.0` 表示通配地址。端口取值 1–65535，HTTPS 端口必须和公开 Origin 一致。`httpPort` 为 `null` 或省略时关闭 HTTP。旧版内置公开证书模式要求 HTTP 80 和 HTTPS 443。外部接入分支描述独立的 `appPort`、`resourcePort`，公开 HTTPS 端口仍从 Origin 读取。

## 历史实例

v0.4.0 和 v0.3.0 没有接入配置文件。命令展示推导的 80/443、原证书模式及 `legacyInferred: true`。示例中的 `internal` 对应内置 CA，也可能保留旧版的 `public`、`custom` 或管理员维护的 `site`。管理员维护的 Compose 或 Caddy override 需要按原文件核对监听。读取过程保留原配置、卷名和 CA。此阶段的命令仅供读取。

`scripts/verify_ingress_baseline.sh` 使用固定摘要的 v0.4.0 正式 CLI、应用清单和发行包。它启动真实 Docker Compose 实例，对比新旧状态 JSON 和备份字段，检查 doctor、双站 HTTPS、原 CA、卷名与配置。部署 CI 同时用 v0.3.0 发行包验收旧 JSON、SQLite/PostgreSQL 备份、历史任务及维护代理记录。

## 管理式监听

新安装由 `banira install` 写入接入配置。命令推导 Compose 和 Caddy 配置，也接受管理员已维护的历史 override。自定义端口要求 Compose 2.40.3 或更新版本。

```sh
banira install --app-host app.school.test --resource-host files.school.test \
  --tls-mode internal --listen-address 192.168.10.20 --http-port 8080 --https-port 8443 --dry-run
```

移除 `--dry-run` 后安装。DNS 应将两个主机名解析到指定的服务器地址。客户端信任 `banira tls export-ca` 报告的公共根证书后，可访问 `https://app.school.test:8443`。HTTP 8080 重定向到该 HTTPS 端口，保留请求路径及查询。需要只提供 HTTPS 时用 `--disable-http`，并省略 `--http-port`。管理式 Caddy 使用 TCP 上的 HTTP/1.1 和 HTTP/2，未发布 HTTP/3 UDP 端口。Docker 监听地址约束宿主机接口，访问网段由主机防火墙另行控制。

`banira ingress configure --https-port 8443 --disable-http --dry-run` 展示现有实例切换后的监听和 URL。实际执行须交互确认或加 `--yes`。请安排维护窗口，先同步浏览器草稿。新的 Origin 有独立的离线存储和 PWA 安装，用户需要重新登录并更新书签。CLI 会验证数据库版本、业务进程和两站 TLS，保留服务端数据及原 CA。切换失败后恢复旧监听。进程中断时，使用 `banira resume` 完成接入恢复。持有手工 Compose/Caddy override 的实例继续由管理员维护。

`scripts/verify_ingress_managed.sh` 检查真实 Compose 的监听、重定向、TLS、CSRF、CSP、SDK、判分和切换后的数据一致性。CI 还以可信根证书在 Chromium 验证四套界面的教师、学生会话及双站资源隔离。

## 同机外部 Nginx 或 Caddy

外部模式适用于与 Docker 服务同机部署的学校代理，要求业务版本 v0.4.1 或更新。使用不同 DNS 主机名配置两站。代理负责证书、DNS、HTTP 跳转与公开 HTTPS 端口。示例中 8443 由学校代理监听。

```sh
banira install --app-host app.school.test --resource-host files.school.test \
  --tls-mode external --https-port 8443 --app-port 15000 --resource-port 15001 \
  --ca-file /etc/school-ca/root.pem --dry-run
```

移除 `--dry-run` 后启动两个仅发布到 127.0.0.1 的上游。公有证书可省略 `--ca-file`。资源站仍使用内部 Docker 网络和只读公开卷，独立的 TCP 转发容器负责发布资源端口。Banira 无需内置 Caddy 镜像或容器。旧实例的 CA 和卷由原部署保管。

```sh
banira ingress export --format nginx --cert-file /etc/school-tls/chain.pem \
  --key-file /etc/school-tls/key.pem > /tmp/banira-nginx.conf
```

将导出的两个 `server` 加到 Nginx 的 `http` 配置，执行 `nginx -t`，再按学校流程重载。Caddy 将 `--format` 改为 `caddy`，把生成站点加入现有 Caddyfile，先执行 `caddy validate --config /etc/caddy/Caddyfile`。两个示例均由管理员选择合适的 socket 和信任策略。主站和资源站分别使用 `app-*` 和 `resources-*` 受保护认证片段，上游只接受本站的令牌。由其他系统账户运行的 Caddy 可由管理员复制对应私有片段并调整其引用，权限只授予代理账户。不要把片段写入公开配置仓库。

模板固定 Host、SNI、公开协议和端口，覆盖转发头，并从资源站请求删除 Cookie 和 Authorization。后端验证代理认证、公开 Host 和协议。外部代理容器自己的 127.0.0.1 指向该容器。上述配置供宿主进程使用，跨宿主接入和通用容器网络不在验收范围。

运行 `banira doctor` 检查两站、证书到期时间和 SDK 的父 Origin。状态 `pending` 表示代理端到端验收未通过，维护代理会阻止批准更新。Banira 更新和回退不改动外部代理的配置、证书或进程。

## DNS-01 自动 HTTPS

管理式 DNS-01 可用于真实 DNS 域名解析到内网 IP 的场景。Caddy 使用 DNS API 创建临时 TXT 记录并向 Let's Encrypt 验证。两站可以关闭 HTTP 或使用非默认 HTTPS 端口，Caddy 会自动管理签发和续期。客户端仍须能通过 DNS 和 HTTPS 到达两站。

```sh
banira install --app-host app.school.example --resource-host files.school.example \
  --tls-mode dns --dns-provider cloudflare --dns-credentials /run/user/1000/banira-dns.env \
  --https-port 8443 --disable-http --dry-run
```

凭据文件须为普通文件并设置权限 `0600`。用每行一项的 `名称=值` 格式填写所选 provider 的必要字段，令牌授权限于相关 zone。正式签发前可用 `--dns-staging` 和验证过的 staging 根证书练习。移除 `--dry-run` 后 Caddy 自动申请证书。

| 服务商 | `--dns-provider` | 文件字段 |
| --- | --- | --- |
| Cloudflare | `cloudflare` | `CF_API_TOKEN` |
| 腾讯云 DNSPod | `tencentcloud` | `TENCENTCLOUD_SECRET_ID`、`TENCENTCLOUD_SECRET_KEY` |
| 阿里云 | `alidns` | `ALIYUN_ACCESS_KEY_ID`、`ALIYUN_ACCESS_KEY_SECRET` |
| 华为云 | `huaweicloud` | `HUAWEICLOUD_ACCESS_KEY_ID`、`HUAWEICLOUD_SECRET_ACCESS_KEY` |

为证书申请创建专用身份，并将授权限定到两个 `_acme-challenge` 所在的 zone。依服务商的授权粒度，可先将两个验证名称分别委托到专用公网 DNS zone。

- **Cloudflare** 在 API Tokens 创建自定义令牌，授予目标 zone 的 `Zone:Read` 和 `DNS:Edit`，在 Include 里只选需要的 zone。将令牌写入 `CF_API_TOKEN`。 [Cloudflare API Tokens](https://developers.cloudflare.com/fundamentals/api/get-started/create-token/)
- **腾讯云 DNSPod** 在 CAM 建立专用 API 子用户，授予目标域名的 `dnspod:DescribeRecordList`、`dnspod:CreateRecord` 和 `dnspod:DeleteRecord`，将该用户的 SecretId 和 SecretKey 填入表中字段。
- **阿里云** 用 RAM 用户的 AccessKey，为目标域名授权 `alidns:DescribeDomainRecords`、`alidns:AddDomainRecord` 和 `alidns:DeleteDomainRecord`。若账号的授权配置无法将修改操作限制在指定域名，使用完成公网委托的独立 zone 和专用账号。
- **华为云** 用 IAM 用户的 AK/SK，为公开验证 zone 授予列出 zone、查询记录集以及创建、更新、删除记录集的权限。多值 TXT 的写入依赖记录集更新权限。

`--dns-resolver` 可指定用于传播检查的解析器 IP，最多四个。`--dns-propagation-timeout` 接受 15–600 秒。若学校使用 CNAME 委托，分别给 `--dns-app-challenge-domain` 和 `--dns-resource-challenge-domain` 对应的 TXT 目标，同时配置好两个原始 `_acme-challenge` 的 CNAME。Zone 写权限授给目标 DNS 服务商账户。华为云适配器按 TXT 值增减，保留同一记录集的其他值和 TTL。多个独立控制端使用各自的委托目标。

`banira doctor` 显示证书有效期、插件加载、ACME 与服务商 API 连通性，以及两站的公网权威 zone 确认和最近可见的续期事件。公网解析诊断通过阿里云或 Google 的公共 DNS over HTTPS 检查 SOA 与 CNAME，遵循宿主 HTTPS 代理设置。各站的续期状态来自 Caddy 当前保留的日志，尚无事件显示 `unknown`。在 staging 签发期间，可用 `dig TXT <验证目标> @<该-zone-的权威服务器>` 检查两个临时挑战值，完成后核对签发所用 TXT 已清理。

`banira tls dns-credentials --credentials-file /secure/new.env --zone school.example --yes` 用新权限验证指定 zone 的读取能力，然后切换 Caddy 的凭据文件。轮换通过且两站验证成功后，在服务商后台撤销旧凭据。轮换中断可运行 `banira resume` 恢复。离线时使用已有未过期的证书。证书和账户持久化在 Caddy 卷，DNS API 凭据通过受保护的文件挂载给 Caddy。宿主机 Docker 管理员能访问这些文件和进程。

DNS 镜像使用锁定 Go 模块构建，可核对 Caddy、四插件和 Huawei TXT 适配器。CI 模拟四个服务商的 zone 请求，并用独立 Pebble CA 和模拟 DNS 验证签发与续期。四家生产服务需要各自的测试 zone 和凭据，当前未接入真实云服务签发测试。

## 接入镜像、离线包和回退

正式发布按应用和 DNS 镜像各自的 OCI index 摘要固定镜像。DNS 镜像在公开 GHCR 包使用独立版本标签，例如 `ghcr.io/wd-fz/banira:v0.4.1-caddy-dns`。与发行版同 commit 的 `ingress-manifest.json` 记录 DNS 镜像的双架构摘要、Caddy 和插件版本。正式发行页同时提供 `ingress-provenance.jsonl`、SBOM 和漏洞/许可证扫描。配置了 `--require-attestation` 的离线目标还须用独立可信 Sigstore 根验证证明。

已安装实例的 `prefetch` 和 `bundle create` 会从当前接入模式选择所需镜像。在准备机上也可显式指定：

```sh
banira bundle create --version v0.4.1 --arch amd64 --ingress-mode external --output /media/banira-external
banira bundle create --version v0.4.1 --arch arm64 --pg-major 18 --ingress-mode dns --output /media/banira-dns
banira prefetch --version v0.4.1 --ingress-mode dns
```

目标机用 `bundle verify`、`bundle import` 验证并加载，再按对应模式执行 `install --offline --version v0.4.1` 或复用现有配置执行 `update --offline --version v0.4.1`。历史管理式 v1 离线包仍使用原命令。外部模式的包只携带业务镜像。DNS 模式使用已验证的 DNS-capable 镜像，主动申请和续期仍需要 DNS API 和 ACME 网络。生产数据库、证书私钥和 DNS 凭据由学校分开管理。

升级前核对当前监听、双站、证书及镜像，与代理审批绑定的 DNS 镜像须保持同一摘要。回退演练在独立卷或空 PostgreSQL 目标运行恢复。实际切换要求目标版本可继续当前接入模式。有新接入配置的实例须保留识别该配置的维护 CLI。旧版本的备份仍可试恢复以检查历史数据。

## 结构定义

版本化 JSON Schema 描述主机监听、公开 Origin、证书模式和 DNS 委托字段。Rust 也验证同一实例内的端口冲突和双主机名的隔离。 [接入配置 v1](../specifications/ingress-v1.schema.json) · [v0.4.1 验收与发行说明](network-ingress-release.md)
