# Banira 部署与生命周期管理开发计划

> 实施规范，供 Codex Cloud / Claude Code 分阶段执行。建议仓库路径：`docs/deployment-lifecycle-plan.md`。基线：2026-12-08 核查的 `main` 部署文件，最新已核实正式发行版 v0.2.0。下列新增命令、API、目录、状态及镜像标签是设计提案，并非当前已经可用的功能。

## 0. 目标与边界

实施和验收结果见 [部署生命周期实施记录](deployment-lifecycle-report.md)。

完成三个相互依赖的模块：GHCR 预构建镜像、宿主机运维 CLI、Web 更新管理。目标是让学校维护者首次安装后，可在同一部署实例内检查版本、备份、升级、诊断和恢复，不需要再次编译前端或现场安装 Python 依赖。网页管理员可查看版本并申请计划更新，实际宿主机操作由隔离的维护代理执行。

- 保留 Flask、Vue 3 + TypeScript、三套样式界面和极简 HTML、SQLite/PostgreSQL、双 Origin、现有权限和 HWF 兼容性。
- 保留 GitHub Release 压缩包和本地构建路径；新增 GHCR 作为推荐部署方式，而非唯一方式。
- 首期仅支持 Linux Docker Compose 单实例；systemd 原生部署继续维护原有文档，不宣称支持一键升级，后续独立实现适配器。
- 默认稳定版、自动检查但不自动升级；网页执行更新默认关闭，需宿主机维护者显式授权。禁止在教学过程中无通知停机。
- 禁止将 Docker socket、宿主机 root 密钥、任意命令执行能力交给 Web/业务 Worker。更新失败时不盲目回退已迁移数据库。
- 测试只用合成学生账号、答卷和凭据，不使用学校生产数据。

## 1. 现有实现与改造入口

| 文件 | 已核实状态 | 改造方向 |
|---|---|---|
| `.github/workflows/release.yml` | Node 24/uv 构建 SDK 和前端，打包、Compose smoke、正式 tag 发布 | 共用构建产物，新增镜像发布和版本清单 |
| `deploy/Dockerfile` | Python 3.12，uv 锁定依赖，要求已有 dist 和 WASM，支持 `POSTGRES_CLIENT_MAJOR` | 统一镜像构建输入，安全标签，多架构和 PG 客户端变体 |
| `deploy/compose.yaml` | app、worker、resources、caddy；本地镜像 `banira-server:local`，`pull_policy: never` | 共用基础 Compose，加本地构建 overlay / 镜像部署配置 |
| `deploy/install.sh` | 首次安装，下载/校验 Release、生成密钥、创建教师，拒绝已有实例 | 复用 CLI 首次安装和导入现有部署 |
| `backend/banira/api/admin.py` | 管理员概况、备份任务、审计、二次密码验证 | 增加版本状态、更新申请及管理界面接口 |
| `docs/deployment.md`、`deploy/README.md` | 手工升级、备份恢复、证书、PG 同主版本工具 | 增加新路径及兼容/回退说明 |

现有 Compose 约束：app/worker 访问数据卷；resources 使用不同 UID，只读挂载公开目录子路径，不接收主站密钥；Caddy 保留两个主机名及证书卷；worker 有内存、CPU、PID 限制和健康检查。不能因更新机制而破坏这些约束。

## 2. 总体架构

```mermaid
flowchart TD
  A[Git tag / CI] --> B[现有 Release 构建与验收]
  B --> C[GHCR 多架构镜像]
  B --> D[Release 离线包与版本清单]
  C --> E[宿主机 banira CLI]
  D --> E
  F[Web 管理后台] --> G[受限更新请求与脱敏状态]
  G --> H[宿主机维护代理]
  H --> E
  E --> I[备份 / 停写 / 切换 / 迁移 / 健康检查]
  I --> J[app / worker / resources / caddy]
```

CLI 是唯一实际升级实现，Web 只提出结构化请求、展示状态；代理调用同一 CLI 核心服务。不要在 Flask 后台任务中直接执行 Compose 更新自身。

## 3. P0：基础契约与版本清单

### 3.1 Release manifest

新增 `release-manifest.json`（正式版本资产），schemaVersion=1，至少包括：

- `version`、`sourceCommit`、`channel`（stable/prerelease）、`publishedAt`（UTC）、`schemaRevision`；
- Release 包文件名、SHA-256、大小；部署配置包/校验值（可以复用现有归档，避免重复）；
- 镜像仓库、OCI index digest、各平台 digest、支持的 architectures；
- 支持的 PostgreSQL 客户端变体及 digest；
- `minDockerEngine`、`minComposeVersion`（实际测试得出）、管理 CLI/代理协议版本、升级兼容范围、是否需人工迁移/回退说明。

schema 文件纳入仓库；校验未知版本、字段类型、长度、允许的仓库和版本格式。禁止把远程任意 URL、命令、shell 片段或环境变量当成执行指令。清单仅是受控数据。稳定版本只接受正式 tag；比较 SemVer 而不是字符串字典序。

清单与归档的哈希必须能检测意外损坏，但同源校验文件不能替代发布者身份验证。建议 CI 发布 OCI provenance/SBOM，并使用可核验的 GitHub artifact attestation 或签名策略；正式 CLI 在策略启用时校验仓库身份、workflow/ref、digest，验证失败停止更新。若当前组织权限/工具限制无法完成签名，文档明确保护边界，不虚称签名已实现。

### 3.2 基线验收

记录现有部署的镜像、版本、卷、数据库 schema 和 CLI 路径，建立 v0.2.0 → 新版本的合成数据升级 fixture。使用真实历史 Release，不仅用空库。更新流程设计先通过测试，再进入网页功能。

## 4. P1：GHCR 镜像发布

### 4.1 镜像构建与标签

建议仓库 `ghcr.io/wd-fz/banira`。app、resources、worker 继续使用同一镜像，通过 Compose 的 command/user/env/mount 区分角色。保留现有 `/opt/banira`、虚拟环境、发布版本文件、UID/GID 与 WASM 路径。

| 标签 | 语义 |
|---|---|
| `vX.Y.Z` | 正式版本，发布后不得替换不同内容 |
| `latest` | 最新已验收稳定版，不供生产自动跟踪 |
| `vX.Y.Z-rc.N` | 预发行版，不更新 latest |
| `main` / `sha-<commit>` | 可选开发通道，明确隔离，不默认部署 |
| `vX.Y.Z-pg<major>` | 带指定 PostgreSQL 客户端主版本的镜像变体，受支持列表以清单为准 |

当前 Dockerfile 默认不装 PostgreSQL 客户端；远程 PG 备份/恢复要求与服务端同主版本的客户端。不能只发布一个 SQLite 镜像便宣称所有 PG 部署可无损升级。首期至少选定并实测一个 PG 主版本，按维护成本增加变体；未支持的主版本继续本地构建，CLI 明确拒绝错误变体。避免无限矩阵。

### 4.2 CI / 发布流水线

1. 继续使用现有 release.yml 生成经过验收的 Release 包，镜像从相同版本的已构建 dist、SDK、WASM 和锁文件生成；不分别下载浮动依赖来创建不同版本。
2. 使用 Docker Buildx 生成 linux/amd64 和 linux/arm64 镜像；可优先使用原生 runner，或使用 QEMU 后补原生验收。两架构必须实际启动并完成判分测试；未验收的架构不得标为已支持。
3. 增加 OCI `source`、`revision`、`version`、license 等标签；保留 `release-version` 与实际 tag 一致。
4. PR 和手动试打包只构建/测试，不发布稳定镜像。仅受信 tag 的发布 job 设置 `contents: read`、`packages: write`，需签名时增加实际所需最小权限；用 GITHUB_TOKEN，禁止长期 PAT 和在不受信 PR 暴露写权限。首次发布后验证包关联仓库和公开拉取权限。
5. 先测试版本候选镜像，再发布版本 tag 与 manifest；只有镜像、Release 归档、两架构与回归检查都通过，才将正式 Release 对外发布并移动 latest。使用草稿 Release、唯一 staging tag、可重试发布阶段；跨 GHCR/Release 不能保证原子，CLI 仅接受已公开且清单完整的正式版本。已发布版本重跑核对 digest，禁止静默覆盖。
6. 产物包含 SBOM、构建 provenance、镜像 digest 和测试摘要；记录依赖扫描结果及人工风险接受。镜像构建上下文禁止 `.env`、数据库、附件、凭据、真实学校信息；检查 Dockerfile.dockerignore，优先显式允许文件。

### 4.3 Compose 兼容

推荐 `compose.yaml` 共用拓扑，镜像部署通过 `BANIRA_IMAGE`（实际执行固定 digest）、`compose.build.yaml` 提供旧版 build/pull_policy 行为，所有服务同一镜像引用。保留 `name: banira`，避免更名造成空数据卷；旧安装导入时核对实际卷名和项目名。Caddy 使用经过测试的版本/摘要策略，不随应用升级无意中替换。

本地 Release 方式仍可 `up --build`；GHCR 方式不含 build 指令、不允许误构建；可选离线 `docker load` 及已验收的本地镜像清单。支持网络不可用时从本地发布包升级；不要求公网运行 Banira。

### 4.4 验收

- 无 GitHub 登录的服务器能拉取公开版本镜像；amd64/arm64 运行 smoke、双 Origin、SDK、Python 沙箱、worker 和真实合成作答。
- PG 变体完成连接、备份、恢复，版本不匹配时可读报错。
- 未登录 PR、试打包不会发布 latest；RC 不覆盖 stable。
- 保留现有四界面、资源端 UID/只读挂载、网络隔离、无主站密钥、资源限制等现有测试。
- Release 方式安装与已有用户升级均不退化。

## 5. P2：统一宿主机 CLI

### 5.1 实现方式和目录

建议 `deploy/banira` 为 Linux 宿主机入口（薄 Bash 启动器 + Python 3 标准库管理程序；或经验证的独立二进制）。CLI 不依赖 Banira 应用虚拟环境，不要求 Node；若选择 Python，明确宿主机最小版本和安装检查。不要维护两套升级逻辑；`install.sh` 作为兼容入口，复用同一个生命周期核心。路径建议：

```text
~/banira/                    # 保留旧用户默认路径，允许 --root
  bin/banira
  config/                    # 0600 配置和密钥；权限不向 Web 放宽
  releases/<version>/        # 每版独立、不可变的部署文件
  current -> releases/...
  state/                     # 主机实例 ID、版本、操作日志、事务状态
  backups/                   # 0700，升级前备份、清单、校验值
  cache/                     # 已验证安装包、清单等
```

现有安装从 `~/banira/deploy` 原地导入（`adopt`），必须识别 Compose project/volume、原密钥、数据库类型、Caddy 配置和证书；先 dry-run，再备份，禁止重建为新实例。路径使用绝对路径，避免 symlink/相对目录导致 Compose 挂载错误；固定 `--project-name` 与明确 `--env-file`；旧的 `deploy/` 目录保留备份。支持 `--root`；单实例互斥锁基于真实实例 ID/项目名，而非仅用户名。

### 5.2 命令契约（拟定）

| 命令 | 语义 |
|---|---|
| `banira install --app-host ... --resource-host ... [--version ...]` | 新实例；自动密钥/配置/镜像；交互创建教师；管理员可单独创建 |
| `banira adopt [--dry-run]` | 识别并接管既有部署，不重置数据 |
| `banira check-update [--json] [--channel stable]` | 对比版本与 digest；不修改运行服务 |
| `banira update [--version vX.Y.Z] [--dry-run]` | 预检、备份、迁移、切换与验收 |
| `banira rollback --backup <id>` | 按对应版本与快照恢复；默认先独立试恢复 |
| `banira backup [--output ...]` | 使用现有 manage.py backup；校验、写入清单并记录版本 |
| `banira restore --backup <id>` | 明确确认破坏性恢复，先备份当前数据；按兼容规则执行 |
| `banira status [--json]` | 运行版本、期望版本、digest、迁移、各容器健康、Worker 心跳 |
| `banira logs [app|worker|resources|caddy|updater]` | 固定服务列表，脱敏输出；不接受任意命令 |
| `banira restart [service]` | 明确范围，避开正在升级的实例 |
| `banira doctor [--json]` | DNS、TLS、磁盘、Docker、PG、数据卷、沙箱、worker 等检查 |
| `banira resume` | 根据持久化事务日志恢复中断升级，不猜测状态 |

命令应支持交互确认，脚本化模式显式 `--yes`；稳定退出码（成功、无需更新、预检失败、操作失败、需人工恢复）；JSON 输出版本化；敏感信息不显示到 stdout/stderr，临时文件权限 0600，日志脱敏。不使用 `eval`、不执行来源不明的 shell，不从 `.env` 直接 source 任意 shell 代码。CLI 升级自身与业务镜像升级分离，先检查代理协议兼容。

### 5.3 更新事务状态机

```text
IDLE -> CHECKING -> PREFLIGHT -> STAGED -> MAINTENANCE
     -> BACKING_UP -> BACKUP_VERIFIED -> SWITCHING -> MIGRATING
     -> VERIFYING -> SUCCEEDED
任意阶段失败 -> FAILED_SAFE / RECOVERY_REQUIRED
```

每个阶段原子持久化记录：操作 ID、旧/新版本与 digest、旧 schema、配置哈希、备份路径及哈希、开始/完成时间、错误码、当前服务状态。断电/kill 后先核查真实容器与 schema，再决定继续或人工恢复，不能把仅改了 symlink 误判为成功。

更新步骤：

1. 获取实例锁；校验目标版本、发行清单、下载来源/签名策略、架构和 PG 变体；检查磁盘是否能容纳新旧镜像、备份、临时数据；校验 DNS/TLS、Docker/Compose、卷、数据库连接和权限。读取当前版本/镜像/schema；拒绝默认降级和不支持的跳版本。预下载镜像与部署包，不中断课堂。
2. 预检配置 schema 和新版 Compose 渲染；保留旧配置和密钥；自定义 Caddy、域名/CA、PG、AI/WebDAV、代理跳数、资源限制需要显式合并/迁移。若新字段缺失、配置冲突或版本不兼容，停在预检阶段。
3. 更新前检查有无进行中的课堂、临近截止作业、排队判分与正在执行的任务；建议等待维护时段，不强制中止学生提交。管理员确认维护窗口，进入停写/维护页。先阻止新写入，排空有界在途请求，按现有 stop_grace_period 停止 worker 和 app/resources，避免数据写入。Caddy 保持可用时提供维护页；无法维持则如实告知停机。
4. 在旧版本运行现有 backup（SQLite/PG），备份写宿主机受限目录；验证退出码、ZIP 清单及 SHA-256，必要时试恢复到隔离项目；备份失败则恢复旧服务并退出。保留旧版部署文件、镜像 digest、原始配置及证书卷；不执行 `down -v`、不自动 prune。
5. 使用固定 digest 切换全部业务容器，同一 schema 迁移只由一个进程执行。复用现有 app 启动迁移或明确拆出 migration job（二选一，不能同时执行）。新版 worker/resources 在 app 与迁移健康后启动；不得混合新旧业务进程写数据库。
6. 校验主站 health、实际 release-version、schema revision、资源站 SDK/独立 Origin、worker 心跳、数据完整性 `check-data`，检查原有用户/答卷/附件等合成 fixture；证书验证不得关闭。无生产副作用的检查与独立测试环境中的真实交卷/判分区分开。
7. 完成后提交 current 状态并恢复流量，保存更新记录、版本及备份。若失败，遵循回退策略。明确维护时段内新写入是否已开放；一旦开放，不能自动恢复旧备份覆盖之后的新答卷。

### 5.4 回退规则

| 失败点 | 行为 |
|---|---|
| 下载/预检失败 | 原实例不动，报告可重试 |
| 停写后备份失败 | 保持旧镜像/schema，恢复旧服务 |
| 已切镜像但未迁移且确认兼容 | 可重新启动旧镜像及配置 |
| 迁移开始或 schema 未知 | 保持维护状态，标记 RECOVERY_REQUIRED；禁止单纯镜像降级 |
| 迁移后健康检查失败 | 先独立数据卷/空 PG 库恢复旧备份，校验后在授权下切换；只在明确未开放写入且恢复规则验证时允许自动恢复 |
| 新版本已对用户开放 | 不自动用旧备份覆盖新数据；先额外备份并由维护者决定数据合并/恢复 |

不把 Alembic downgrade 当通用无损回滚。PG 和 SQLite 的恢复目标独立，保留失败版本数据供排障。回退必须明确显示可能丢失的时间段；备份保留期限和磁盘告警可配置，默认不清理最后一份有效备份和当前/上一个版本。

## 6. P3：宿主机维护代理与 Web 更新桥接

### 6.1 信任边界

默认网页只有检查与状态展示能力。可选维护代理由服务器管理员通过 `banira agent install/enable` 安装为宿主机 systemd 服务，使用专门运维账号，拥有管理指定 Compose 项目的能力（Docker 权限实际上可接近宿主机 root，因此只能授予可信宿主机代理账号）。不要将同一权限赋予 Flask、resources 或业务 worker。维护代理本身不从 GitHub 动态执行脚本，不接收任意路径、镜像地址、shell、Docker 参数或命令；严格验证预定目标仓库、版本和固定操作集合。

推荐采用异步文件/Unix socket 桥接（实施时择一，首期建议受限文件队列）：

- 独立请求目录仅 app 与代理访问，状态目录由代理写，app 只读；resources 无挂载。不要共享代理的配置、备份密钥或 Docker socket。宿主机配置文件与业务目录物理隔离。
- 请求记录为有界 JSON：schemaVersion、requestId、instanceId、action（check/update）、targetVersion、expectedCurrentVersion/digest、notBefore、expiresAt、actorId（仅审计）、reason；不接受任意文件名/路径。原子写入、拒绝符号链接/异常文件、权限和长度检查、持久化消费去重、过期拒绝、并发单飞。代理状态原子写，脱敏且带操作 ID、阶段、时间戳和错误码。
- 网页管理员身份与宿主机管理员不是同一信任级别。即使 Web 进程被攻陷，也只能提交被允许的请求，不能自行取得宿主机权限。默认更新请求需要宿主机审批（`banira approve <request-id>`），批准绑定具体目标版本、digest 和维护窗口。学校管理员可选择在宿主机配置允许稳定版自动批准，但默认关闭且代理仍独立验证发布物。回退/恢复/安装代理/更改更新源/删除备份等高权限操作仅 CLI，不通过网页暴露。
- 若使用 Unix socket，仅允许固定长度/固定 schema 消息，校验 peer credentials，目录权限最小化；不把身份声明或共享 token 当成任意操作授权。不存在通用 RPC / exec / shell 接口。
- 代理与 app 分离，即使升级停止 app/worker，代理仍可完成备份、迁移及结果写入。重启后旧/新 Web 可读取兼容状态。代理心跳超时显示不可用，页面不得伪造成功。

### 6.2 更新检查与排程

检查可由宿主机代理定时执行（如 systemd timer 每天一次，随机抖动），缓存上次结果及时间；学校离线时显示检查失败/最后已知状态，正常教学不依赖 GHCR。网页主动检查请求有限速，固定更新源、连接超时、重试上限；不支持管理员输入任意更新 URL。可以从宿主机配置私有镜像凭据、可信镜像缓存或离线 Release，凭据不进入 Web。

安排维护时间使用学校时区展示、UTC 保存，明确过期时间与取消边界。处于预检/排程可取消；停写、备份或迁移后禁止随意取消，需代理安全恢复。维护期前再次核对课堂、截止时间、任务状态和当前版本；条件不满足则推迟/要求重新批准，而非强制升级。

## 7. P4：管理后台更新页面

### 7.1 API（拟定，沿用 `/api/v1/admin`）

| 方法与路径 | 功能 |
|---|---|
| GET `/admin/updates/status` | 版本、可用候选、最后检查、部署模式、代理状态、能力、当前操作 |
| POST `/admin/updates/check` | 限速触发版本检查（幂等） |
| POST `/admin/updates/requests` | 管理员二次认证，指定受支持版本与维护时间、原因、预期当前版本、requestId |
| GET `/admin/updates/requests` | 分页更新历史，脱敏 |
| GET `/admin/updates/requests/{id}` | 操作阶段及允许展示的错误信息 |
| POST `/admin/updates/requests/{id}/cancel` | 二次认证，只有安全阶段可取消 |

复用 role_required(admin)、CSRF、`verify_reauthentication`、独立限速、审计、幂等请求与状态修订检查。普通教师和学生不可访问。Web 写入数据库审计后通过 durable outbox/代理队列送达；队列与数据库不是单个原子事务，需定义重发、取消竞态和 reconcile。升级状态的权威来源是代理持久记录，不依赖旧数据库迁移后的临时状态。代理未安装时仅提供只读版本信息和 CLI 指引；Pages demo 使用虚构状态，不请求生产 GHCR/代理。

### 7.2 UI

新增「管理后台 → 系统更新」，显示当前运行版本（不是仅期望版本）、schema、镜像版本/digest 简写、最后检查、可用更新、发行说明（安全纯文本/净化 Markdown）、更新前备份状态、下一维护时间及代理状态。

典型流程：检查更新 → 显示版本、变更摘要和预计停机影响（不编造时长）→ 选择时间 → 二次密码确认 → 等待宿主机批准 → 分阶段状态与最近记录 → 成功/失败/需人工恢复。提供明确确认和危险操作提示。不要直接在页面提供 shell、任意镜像或备份路径输入。主站升级中可能短暂离线，页面显示维护/重连状态，不在客户端判定成功；重连后从代理读取最终结果。

复用现有 API 客户端、前端 controller、路由、App* 组件、三套界面适配及独立 lite 入口；极简模式以原生表单/文本显示同样的权限和状态。保留键盘操作、焦点恢复、减弱动效、390px 布局。更新 OpenAPI、Demo、使用文档。

### 7.3 测试

- 非管理员、过期会话、CSRF、密码错误和限速、重复请求、旧版本冲突、未知版本、代理未启用、伪造/过期请求均正确拒绝。
- 网页发起请求后代理独立审批；双重点击不重复执行，竞态时仅一个操作生效；取消/过期/审批与执行边界正确。
- 停止并升级 app 期间代理仍运行，重连后状态真实；未授权 Web 无法运行宿主机任意操作或访问凭据。
- 四模式浏览器测试，Pages 不连接真实更新服务。

## 8. P5：完整升级验收与发布

使用独立 CI Compose project、临时数据卷和专用 PG 测试库，严禁使用生产卷或无条件删除卷。测试矩阵：

| 场景 | 通过标准 |
|---|---|
| 全新 GHCR 安装 | 无 Node、无应用现场构建；四容器健康；双 Origin 受信证书 |
| v0.2.0 本地构建迁移 | 原账号、作业版本哈希、提交、成绩、附件、冻结名单、配置、证书连续可用 |
| SQLite + 支持的 PG 变体 | 数据库迁移、备份、试恢复、完整性验证均通过 |
| 双架构 | amd64/arm64 真实镜像启动、worker 和 WASI 判分 |
| 更新源不可达/下载损坏/磁盘不足 | 不影响运行实例，不进入停写阶段 |
| 备份失败/迁移失败/健康失败 | 按状态机进入安全失败或人工恢复，无静默数据损失 |
| 中断和并发 | 每阶段注入 kill/重启，重放不重复迁移；并发 CLI/Web 仅一个实际更新 |
| 教学期 | 活跃课堂、临近截止、有在途请求时更新延期/拒绝 |
| 离线校园部署 | 保留内部 CA、DNS、自定义 Caddy 和离线归档升级 |
| 权限隔离 | app/resources/worker 不挂载 Docker socket，不读宿主机运维配置/代理密钥 |
| 发布通道 | stable/RC/main 隔离，tag 重跑不会覆盖已发布不同 digest |
| 回退演练 | 独立数据卷/空库恢复，校验后明确切换，无盲目覆盖新答卷 |

补充现有 SQLite、PostgreSQL、Playwright、Release smoke 流水线；新增 CLI 单测（mock Docker 适配层）、真实 Compose 集成、迁移与备份恢复、代理安全测试。校园服务器真实硬件、证书信任、网络、镜像可达性及维护窗口须由学校现场验收，CI 不能替代。

## 9. 建议 PR 顺序和交付物

| 阶段 | PR 内容 | 完成条件 |
|---|---|---|
| P0 | release manifest/schema、基线 fixture、兼容协议 | 历史版本可被准确识别 |
| P1 | GHCR 多架构发布、PG 变体、Compose 双模式 | 版本清单与镜像一致，旧安装方式不退化 |
| P2 | CLI 核心、adopt、status/doctor/check/backup | 旧实例可安全接管；只读命令准确 |
| P2b | update/resume/restore/rollback、维护停写与故障恢复 | 真实历史升级和故障注入通过 |
| P3 | 可选宿主机代理、受限请求协议、审批及审计 | Web 无宿主机执行权限；代理跨停机工作 |
| P4 | 管理后台 API/页面、lite、Demo、OpenAPI | 全模式权限和状态流通过 |
| P5 | 全链路验收、发布、文档和运维手册 | 双数据库、架构、回退、离线路径完成 |

每阶段独立 PR 或有序堆叠 PR，按依赖顺序合并；每个 PR 给出测试命令、结果、迁移/兼容说明、未验收项。不要只写计划或空壳界面，必须实现并测试实际功能。

## 10. 最终使用体验（目标，不是现有命令）

```bash
banira check-update
banira update --dry-run
banira update
banira status
banira doctor
banira backup
```

网页管理员可申请计划更新，宿主机维护者可批准；不使用网页的服务器仍能完成所有运维。学校正式环境保持稳定通道、每日检查、人工批准维护时段更新。默认不会无人值守迁移生产数据库。

## 11. 参考与实施前复核

- 仓库：[release.yml](https://github.com/wd-fz/Banira/blob/main/.github/workflows/release.yml)、[Dockerfile](https://github.com/wd-fz/Banira/blob/main/deploy/Dockerfile)、[compose.yaml](https://github.com/wd-fz/Banira/blob/main/deploy/compose.yaml)、[install.sh](https://github.com/wd-fz/Banira/blob/main/deploy/install.sh)、[admin.py](https://github.com/wd-fz/Banira/blob/main/backend/banira/api/admin.py)、[部署指南](https://github.com/wd-fz/Banira/blob/main/deploy/README.md)、[v0.2.0](https://github.com/wd-fz/Banira/releases/tag/v0.2.0)。
- [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)、[GitHub 发布 Docker 镜像](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images)、[Docker 多架构构建](https://docs.docker.com/build/ci/github-actions/multi-platform/)。
- 本计划未修改仓库或执行部署；未核实组织 Packages 发布权限、实际 arm64 runner 可用性、校园网络和真实 PG 主版本。实施时先检查上述条件并将验收结果写回文档。镜像名、API、代理协议、CLI 目录及版本策略为设计决定，可在 PR 中依据实际约束调整，但必须维持安全边界和数据兼容。
