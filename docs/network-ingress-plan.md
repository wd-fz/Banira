# Banira 灵活网络接入与 HTTPS 部署适配计划

> 数据库范围已更新。后续实现和验收仅面向 [SQLite](sqlite-only.md)，旧版本的验收结果仅供追溯。

> 建议仓库路径：`docs/network-ingress-plan.md`。面向 Codex Cloud 实施。建议版本 v0.4.1（最终版本号由维护者决定）。基线：v0.4.0 与 main `a9163e164c7ac08fd34cbb4464fd811145058f978febf132f1e5d96d8ae91b0c`。以下新增参数、文件与结构均为设计提案，不代表现有实现。

## 0. 目标与非目标

解决校园内网、共享服务器、云服务器上的网络接入限制：自定义 HTTP/HTTPS 端口、关闭 HTTP、自定义监听地址、外部 Nginx/Caddy、DNS-01 自动证书申请及续期（Cloudflare、腾讯云 DNSPod、阿里云、华为云）。保留默认部署的易用性及 v0.4.0 已验收的 Rust CLI、双架构发行、SQLite、离线安装、备份、事务升级、独立回退及受限维护代理。

非目标：更换 Flask/Vue；额外内置 Nginx；绕过浏览器证书验证；允许同一主机名仅靠端口隔离不可信 HTML；正式明文 HTTP；替学校配置 DNS/DHCP 或证书信任；自动修改外部代理配置、防火墙、路由或第三方 DNS A/AAAA 记录。没有受控公网域名时，继续支持学校内部 DNS/hosts 与内部 CA（由管理员批量分发信任根）。DNS-01 不是免费域名服务，也不能代替域名解析。

## 1. P0 — 契约与配置建模

### 1.1 现状核对

- `deploy/compose.yaml` 的主站/资源站 Origin 由 `https://${BANIRA_*_HOST}` 生成，Caddy 发布 `80:80` 和 `443:443`。
- `deploy/rust/src/operations.rs` 的 install/inspect 假定无端口 HTTPS Origin，预检固定 80/443；`host.rs` 的 hostname 校验只接受域名；`tls.rs` 的监听预检和证书更新沿用这一假设。
- `host.rs` 的 SERVICES、`operations.rs` 的 VOLUMES、镜像准备与健康检查、`bundle.rs` 的 Caddy OCI 导入，以及 `transaction.rs`、`agent.rs` 均需要核对无内置 Caddy 的部署情形。
- 现有 `config/compose.Caddyfile` 属于管理员维护的 site override，不能被新安装向导覆盖。正式生产仍要求双 HTTPS Origin、不同 hostname；现有手动部署也应保留。

### 1.2 单一事实来源

定义版本化宿主接入配置（建议 `config/ingress.json`，或向 instance schema 添加向后兼容的类型化字段，二选一），不与环境变量形成两套可独立编辑的配置。区分：`mode`（managed/external）、公开主站与资源站 Origin、监听地址、HTTP/HTTPS 宿主端口、内部代理端口、证书模式、证书信任文件、所需镜像标识。DNS 凭据只保存引用，不进入该公开摘要或 journal。配置由 Rust 严格校验、原子写入并 fsync；派生 Compose overlay、Caddyfile、探测目标均从此生成。纳入事务配置摘要，变更与更新/恢复共用项目锁。

域名校验与 Origin 校验分开：解析标准 URL，必须为 https、无用户名密码、查询、片段及非根路径；使用规范化 hostname 检查两站不同，默认端口 443 规范化省略，非默认端口保留；禁止 IP 字面量作为这次的生产双主机名替代。证书 SAN 只校验 hostname，不含端口。端口 1–65535，禁止同地址冲突；绑定 IP 用 IP 类型解析，不允许注入 shell/Caddyfile/Compose 字符串。首版明确 IPv4 支持，IPv6 若实现则须同时通过括号 URL、Docker 绑定及路由测试，否则拒绝并文档说明。

旧 v0.4.0/v0.3.0 实例缺少新字段时推导 managed/80/443/原 TLS 模式及原卷。未知自定义配置不猜测、不覆盖；展示 adopt/doctor 预览与迁移建议。冻结现有 JSON 字段、退出码、历史备份、CLI/agent 协议与原版 release-manifest v1；可增加字段但不能破坏旧客户端。测试真实历史实例。

## 2. P1 — 管理式 Caddy 自定义监听与 HTTPS-only

建议新增参数（`install.sh` 转发；向导和非交互共用校验）：

```sh
banira install --app-host banira.school.test --resource-host res.school.test \
  --tls-mode internal --https-port 8443 --disable-http --listen-address 192.168.10.20
banira install --app-host banira.school.test --resource-host res.school.test \
  --tls-mode internal --http-port 8080 --https-port 8443
```

默认仍为 HTTP 80、HTTPS 443，兼容原参数；`--disable-http` 与显式 `--http-port` 同时出现时报错。自定义监听地址默认遵循现有绑定行为；指定 LAN IP 时不能顺便暴露在所有接口。明确 Docker 端口发布与系统防火墙的关系，由管理员设置允许网段，不能仅凭绑定地址宣称已限制所有访问。

- 用受支持的 Compose 2.40.3+ overlay 替换（不是追加）默认 ports 列表；内置后端仍仅在容器网络监听。禁止无意同时保留 80/443。固定容器端口或同步生成内部监听配置，两者择一并测试；宿主映射与公开 Origin 明确区分。
- Caddy HTTP 重定向目标必须包含正确的外部 HTTPS 端口，不能丢失 `:8443`。HTTPS-only 关闭 HTTP 重定向监听/挑战入口，不只是不发布端口。核实 Docker 渲染结果与实际监听；TCP/UDP HTTP/3 行为文档明确，不额外暴露未声明端口。
- `internal/custom/dns` 允许 HTTPS-only。`public` 的 HTTP-01 必须有公网 80，TLS-ALPN-01 必须有公网 443；非标准宿主端口只有在明确公网端口映射的受支持配置下才允许，否则预检拒绝并建议 DNS-01/外部代理。首版可只允许原 public 80/443，避免隐式猜测 NAT。
- 更新 Flask 的 Origin/CSRF 检查、可信代理头、登录 Cookie、资源授权和 CSP、Vue/PWA/Service Worker、HTML SDK postMessage 目标、浏览器运行时 URL、健康探针，使用完整规范化 Origin 而非字符串拼接 hostname。Cookie 保持 Secure、host-only；资源端不能接收主站会话凭据。审计代码中默认 :443、`location.hostname` 等依赖。
- dry-run 显示实际监听地址/端口、两站 URL、证书模式及冲突。只检测实际需要的监听组合；区分地址未分配、权限、端口占用及通配地址冲突，不关闭已有服务；启动实际失败安全退出。
- 后续提供受控 `banira ingress show` 和 `banira ingress configure --dry-run`（拟议），实际变更须显式确认、先保存上次配置、原子切换、验证双站和判分，失败恢复上一套接入配置；不得借此修改数据库。已有浏览器书签、PWA 安装、Origin 隔离存储、草稿与会话受 URL 变更影响，迁移需维护窗口及用户提示，服务端数据不得丢失。不能保证浏览器端未同步草稿自动迁移。

## 3. P2 — 外部反向代理模式

```sh
banira install --app-host banira.school.test --resource-host res.school.test \
  --tls-mode external --app-port 15000 --resource-port 15001
```

公开 HTTPS Origin 默认 443，可用 `--https-port 8443` 表示外部代理的公开端口（此模式 Banira 不监听该端口）；`--http-port`/`--disable-http` 不属于本模式的控制范围，拒绝冲突参数。外部证书由学校负责，支持 `--ca-file` 供 CLI 验证外部私有 CA。首版限定与 Docker 宿主同机的代理，两个后端发布在 127.0.0.1（例如 15000/15001）。如果外部代理本身运行于容器，明确说明其 loopback 并非宿主；可单独设计显式受控 Docker 网络适配，未验收不声称支持。远程代理需要明确网络边界、来源认证或受保护上游链路，不作为默认。

- 不启动/拉取不必要的 Caddy；通过 profiles 或经测试的服务集合和 overlay 实现。`status/doctor/logs/restart/backup/update/resume/rollback/agent`、Compose up/down/health、镜像检查和离线包均以模式为准；不能因无 Caddy 误报故障。原 Caddy 卷和 CA 保留，禁止 down -v 或隐式清理。
- CLI 生成或打印最小 Nginx/Caddy 配置模板（拟 `banira ingress export --format nginx|caddy`），不安装/覆盖/重启第三方代理。说明 Host（含非标准端口）、X-Forwarded-Proto/Host/Port、可信代理跳数、请求体大小、超时、流式请求等要求。代理覆盖客户端伪造的转发头，不信任不受控代理；后端只接受受信任路径、明确允许的 Host，禁止公开直连绕过 TLS。不能仅靠关闭 Flask HTTPS 检查解决。
- 代理配置顺序：生成接入计划→学校管理员配置并验证外部代理语法→CLI 启动后端→端到端双 HTTPS 验收；代理未就绪时允许明确的待验收状态，不能宣称生产已就绪或让更新代理自动批准。TLS 信任、SNI、SDK parent Origin、真实交卷、资源端隔离都通过后才就绪。
- 外部代理配置只由管理员变更；升级保留上游端口、Origin、证书信任。证书续期及私钥不由 Banira 管理，`tls renew/export-ca` 返回明确的模式限制，doctor 可报告远端证书有效期及错误。代理在维护中断时不能绕过写入门禁。
- 测试两种真实代理同时服务一个无关站点，Banira 不占 80/443、不修改无关站点，更新和回退不会重启外部代理。

## 4. P3 — DNS-01 自动证书与四家 DNS 服务商

```sh
banira install --app-host banira.example.com --resource-host res.example.net \
  --tls-mode dns --dns-provider tencentcloud --dns-credentials /secure/dns.env \
  --https-port 8443 --disable-http
```

域名示例需要替换为管理员实际控制的公开域名。DNS-01 通过公开权威 DNS 的 TXT 证明域名控制，不要求公网入站 80/443 或公网 IP；实际客户端仍须解析域名并能访问服务端口。私有 IP A 记录、split DNS、学校 DNS 的私有 IP 过滤需分别测试。`.test`、私有 IP 等不可申请公开信任证书。CA 透明度日志可能公开域名，不能在域名中编码敏感学生信息。全离线服务器不能自行访问 ACME/DNS API：使用 custom + 联网签发/续换，或者内部 CA；不假装离线 DNS-01 可自动续期。

### 4.1 实现选择

优先使用 Caddy 原生 DNS challenge 与官方社区 `caddy-dns` 模块，不在 Rust 自行实现 ACME 或第三方 DNS 签名协议。使用 xcaddy 构建独立的 DNS-capable Caddy 镜像，保留默认普通 Caddy 镜像与既有模式，避免扩大默认运行时供应链；同一镜像内的四模块需通过兼容性审查。固定 Caddy、Go、xcaddy、各插件 commit/tag 与 go.sum，审核 libdns API 兼容性和许可证。不能默认相信第三方预构建镜像。若某模块不兼容，明确记录阻塞，不将其标为已支持；可另建经验证的 provider 变体或外部签发路径。

| CLI provider | 模块 | 凭据类型（具体字段核对所锁版本） |
|---|---|---|
| cloudflare | github.com/caddy-dns/cloudflare | 限定 Zone 的 DNS API Token |
| tencentcloud | github.com/caddy-dns/tencentcloud | 受限 CAM SecretId/SecretKey |
| alidns | github.com/caddy-dns/alidns | 受限 RAM AccessKey |
| huaweicloud | github.com/caddy-dns/huaweicloud | 受限 IAM AK/SK、项目/区域等必要参数 |

每家提供中文配置指南：如何创建最小权限凭据、配置两个域名、验证 TXT 传播、轮换与撤销。只允许管理必要 DNS zone/记录（若服务商粒度有限，采用独立子域/独立 zone 委托减少权限）。API 不能获得云服务器管理、账单等无关权限；不使用主账号全权限密钥。对真实账号操作必须由管理员授权。

### 4.2 签发、续期与凭据保护

- 采用 Caddy 证书自动管理；明确禁用 HTTP-01/TLS-ALPN-01 fallback，DNS-only 验证。配置受控 ACME staging/production（首版 Let's Encrypt），可设 DNS propagation 超时/解析器，禁止不受信的 ACME URL；使用 staging 或 Pebble 测试以免触发正式 CA 限流。
- 凭据从权限 0600 的宿主文件或受限安全输入读取，不放进命令行参数值、Compose 展开输出、Web API、日志、release、离线包或学生业务备份；只将必要凭据注入 Caddy，优先以文件 secret 挂载及受控入口读取（插件若必须用环境变量，文档说明拥有 Docker 管理权者仍可读取；绝不承诺对宿主管理员保密）。容器以尽量低权限运行，Caddy 不挂 Docker socket。
- 只操作 `_acme-challenge` 所需 TXT；不能覆盖用户 A/AAAA 或清理无关记录。支持并发两站 challenge、多 TXT 值、失败清理、超时与退避；测试委托场景及 DNS 缓存。保持 Caddy data/config 卷，续期不重建 CA/私钥。
- `doctor` 报告 DNS 公共权威解析、ACME/DNS API 可达性、插件是否存在、证书到期与最近续期状态；诊断默认不写 DNS。状态仅公开脱敏 provider/有效期/错误码；更新代理不能接受网页传入密钥或任意 URL/插件/命令。证书轮换通过宿主受限操作，旧凭据在验证新凭据后安全撤销。续期失败时保留仍有效的旧证书、告警，不回退到 HTTP 或跳过信任验证。
- 四 provider 分别进行请求契约/模拟 API 测试；真实 DNS 测试使用维护者自愿提供的专用测试 zone 和 CI secrets，不能在不可信 PR 中注入。若没有真实凭据，报告为模拟通过/真实服务待验收，不得伪称所有云服务实际签发已验证。

## 5. P4 — 生命周期、发布与离线集成

- 在当前 release-manifest v1 之外增加兼容的接入镜像清单（独立签名/证明或经过实际旧客户端兼容测试的版本化扩展），记录 DNS-capable Caddy 的固定 OCI index digest、平台摘要、模块版本及来源。默认 Caddy、业务镜像、Rust CLI 保持同一正式 tag/commit 可追溯。严格校验摘要、架构、来源证明及回滚适用范围。禁止运行时下载/编译任意插件。
- GHCR 新接入镜像双原生架构（amd64/arm64）构建、SBOM、漏洞/许可证扫描、模块清单及 `caddy validate`。CLI 验证预期 provider 模块存在。发布流水线真实候选 Compose 验收，正式 tag 才发布，禁止未验收候选覆盖 latest。
- `prefetch`/`bundle create` 根据接入模式选择镜像；默认/外部/内部 CA/自定义证书的离线安装、更新和回退全部可用；外部模式不依赖 Caddy 镜像，DNS 镜像可离线预置但签发/续期需联网。离线包不得携带私钥、API 凭据或生产数据库。历史离线包导入保持兼容，缺镜像明确失败，不隐式 pull。DNS 已签发证书在断网期间可继续使用至到期，不能保证无限期服务。
- 将接入配置、证书引用与镜像标识纳入事务状态和配置摘要，维护门禁、备份、恢复、健康验证按照有效模式运行。升级失败恢复旧配置和镜像；不回滚到不能识别当前非标准端口/外部接入的旧 CLI 组合。必要时拒绝不兼容降级并给出安全恢复路径。独立试恢复不占生产端口、不使用生产代理、不触发真实 DNS 签发。
- `agent`/Web 系统更新仍遵循宿主授权、原有审批与教学窗口；只展示脱敏接入信息，不开放修改监听、TLS、凭据的 Web API。私钥、CA 卷、代理配置保留策略写明，备份与迁移凭据单独由学校管理。

## 6. P5 — 端到端验收与文档

| 场景 | 验收标准 |
|---|---|
| 默认 80/443 | 原 v0.4.0 安装调用和内网 CA 兼容 |
| 8080/8443 | 两站完整 Origin、重定向端口、SDK、登录、交卷、PWA 正确 |
| HTTPS-only | 80 已被无关进程占用仍成功，实际无 HTTP 监听/映射 |
| 非默认监听 IP | 仅所配置地址发布，无意外通配绑定；检测真实冲突 |
| 外部 Nginx / Caddy | 各自真实 TLS，后端 loopback，原站不受影响；拒绝伪造转发头 |
| public 模式 | Pebble 正常验证；错误挑战端口明确拒绝 |
| DNS-01 | 无公网入站挑战；模拟权威 DNS/ACME 签发、自动续期、清理、失败恢复 |
| 四云 DNS | 各模块可构建加载，凭据隔离，API 测试；真实 zone 验收结果单列 |
| custom / internal | SAN 按域名不含端口验证，证书更新、CA 保留 |
| 业务隔离 | 两主机名，Secure Cookie、CSRF、CSP、资源隔离、SDK postMessage 四套 UI 回归 |
| 升级与恢复 | v0.4.0、v0.3.0、原 v0.2.0 历史测试保留；配置/账号/作业/答案/成绩/附件/审批记录不丢 |
| 断网 | 两架构、SQLite，内部 CA、自有证书和外部代理适用场景离线安装/升级/回退 |
| 故障 | 端口冲突、DNS 超时、证书过期/错 SAN、错误密钥、代理宕机、配置损坏、切换 SIGKILL 安全恢复 |
| 供应链 | SHA-256、签名/证明、OCI 平台、插件版本、SBOM 及负面测试通过 |

在两个架构（AMD64/ARM64 × SQLite）运行主要 managed 与 external 实际 Compose 路径。其余参数组合采用分层测试，至少两架构执行 DNS 模块 smoke，四套 UI 用真实浏览器覆盖非默认端口和外部代理。真实 ACME 凭据可选而模拟续期必测，不依赖公网 CI 稳定性。使用合成数据；不在学校生产实例做故障注入。现有测试全部保留。报告列出每一测试的命令、结果、CI 链接、未验证项，不以单元测试代替真实部署验收。

更新 README、`deploy/README.md`、`docs/deployment.md`、CLI help、网络配置 schema、release 验收报告；新增五份场景指南：无公网域名的内网 CA、自定义端口且 80/443 被占用、已有 Nginx、已有 Caddy、公网域名 + DNS-01 内网 IP。说明学校 DNS 与业务服务器可分离、证书信任分发、云端备案与学校授权/数据管理需要由部署者核实；不自动改变学校网络基础设施。

## 7. PR 依赖与最终交付

| PR | 实施内容 | 合并门槛 |
|---|---|---|
| P0 | 配置契约、Origin 类型、历史 fixture | 兼容性与负面测试 |
| P1 | 自定义端口/监听、HTTPS-only | 真实 Compose、端口冲突与四 UI 验收 |
| P2 | 外部代理及运维模式感知 | Nginx/Caddy 真实端到端及生命周期 |
| P3 | DNS-01、四模块、凭据保护 | 可复现构建、模拟签发/续期与错误路径 |
| P4 | GHCR/清单/离线/升级/回退 | 双架构 SQLite与故障恢复 |
| P5 | 全量回归、文档与发布 | 正式 Release 可用、未验收项如实标注 |

按依赖顺序开发、每阶段独立 PR。不要删旧兼容测试，不用空壳或假状态替代实现。所有变更通过审查后才推送正式版本 Tag，确认 Release、GHCR、原生 CLI、镜像和证明均可下载/验证。正式版本发布前仍需现场验证校园 DNS、端口、代理规则、终端证书信任、跨网段访问及数据备份恢复。

## 8. 参考资料

- Banira v0.4.0： https://github.com/wd-fz/Banira/releases/tag/v0.4.0
- 现有运维源码： https://github.com/wd-fz/Banira/tree/v0.4.0/deploy/rust/src
- Compose： https://github.com/wd-fz/Banira/blob/v0.4.0/deploy/compose.yaml
- Caddy Automatic HTTPS： https://caddyserver.com/docs/automatic-https
- Caddy 全局选项： https://caddyserver.com/docs/caddyfile/options
- Caddy TLS： https://caddyserver.com/docs/caddyfile/directives/tls
- DNS 模块： https://github.com/caddy-dns/cloudflare 、 https://github.com/caddy-dns/tencentcloud 、 https://github.com/caddy-dns/alidns 、 https://github.com/caddy-dns/huaweicloud

本文件为开发计划，尚未修改源码、推送仓库或运行实现测试；模块具体版本和四家真实 API 验收需要在实施时完成。
