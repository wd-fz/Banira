# Banira 部署体验优化与 Rust 运维层迁移计划

> 供 Codex Cloud / Claude Code 实施。建议仓库路径：`docs/deployment-experience-plan.md`。基线：已发布的 v0.3.0 及其生命周期管理实现。建议版本 v0.4.0（非既定版本）。新增命令、文件、字段均为提案，实施前核对仓库。

## 0. 范围与原则

完成三个相互依赖的目标：A. 国内网络与离线部署；B. Rust 原生宿主机 CLI 及维护代理；C. HTTPS 部署向导与受限 HTTP 演示。

- 保留 Flask、Vue、四种界面、SDK、WASI 判分、SQLite/PostgreSQL、现有数据卷、双主机名/Origin 隔离、权限和全部 HWF 兼容性。容器内部 Python 保留。
- Linux Docker Compose 是首期目标；原生 systemd 应用部署保留文档，不新增第二套升级状态机。宿主机 agent 的 systemd 用户服务继续支持。
- Rust 是宿主机唯一正式运维核心；安装引导脚本可以保留 Bash。不得在宿主机隐式调用 Python，容器内维护命令除外。
- 保留 v0.3.0 的升级安全门、备份、教学期保护、状态机、审批、数据隔离和离线能力。不能用重写为理由删除已有功能。
- 网络不通不得导致正常教学停止；默认 HTTPS、稳定发布通道、人工批准升级。HTTP 仅隔离的合成数据演示，绝非正式学生数据部署方案。
- 所有测试用合成数据，不使用真实学校凭据；不自动改系统信任库或全局 Docker daemon 配置，不静默关闭 TLS 校验。

## 1. 基线与兼容契约（P0）

现有宿主机模块：`deploy/banira`、`deploy/install.sh`、`deploy/lifecycle/{cli,host,operations,transaction,agent,manifest,source}.py`；共享协议 `backend/banira_update_protocol.py`；现有 `deploy/tests/`、历史升级测试、release workflow。读取并冻结实际契约，不凭本计划推测旧状态字段。

建立真实 v0.3.0 合成实例：SQLite、PG18、内部 CA、定时作业、答卷、附件、备份、已接管 v0.2.0 实例、有/无维护代理及待审批请求。冻结 CLI help、exit code、JSON DTO、manifest、请求/状态协议、实例配置、事务日志、备份清单、项目名及实际卷名。现有 `config/instance.json`、`state/transaction.json`、版本记录、`current`、`backups/`、`releases/` 与 agent ledger 均须兼容。

从旧 CLI 输出生成合成 golden fixtures；记录文件权限、原子写入、互斥锁语义、教学保护时序与恢复决策。以同一 fixture 验证 Python 与 Rust 的可观察行为；不能仅比较源码或以 mock 替代真实 Compose。

## 2. Rust 运维核心（P1、P2）

### 2.1 工程结构

建议 `deploy/rust/Cargo.toml`，提交 Cargo.lock，workspace 可按规模拆分：

```text
src/
  main.rs          # clap CLI、退出码和交互确认
  manifest.rs      # SemVer、版本清单、归档校验
  source.rs        # 官方发布源、缓存、代理与离线
  host.rs          # 实例、文件权限、锁、Docker 适配
  operations.rs    # install/adopt/status/doctor/backup 等
  transaction.rs   # update/resume/restore/rollback
  agent.rs         # 宿主机代理与审批
  protocol.rs      # Web/agent 契约
  tls.rs           # 部署证书模式与验证
```

依赖候选 clap、serde/serde_json、semver、reqwest + rustls、sha2、tar/flate2/zip、rustix、tracing、tempfile。实际版本锁定并做许可证与供应链检查；避免为了异步框架重写所有同步业务。Linux x86_64/aarch64 优先 musl 静态链接，原生 runner 实测。若依赖不能静态链接，明确最低 glibc 并保留实测产物，不虚称完全静态。Docker、Compose 及可选 gh/systemctl 仍是外部程序；使用参数数组、固定操作、受控环境、超时、退出码及 stdout/stderr 限额，禁止 shell 拼接任意输入。可继续通过容器内 `manage.py` 执行应用自身维护操作。

### 2.2 CLI 功能对齐（P1）

保留现有命令及参数、默认值、交互和 JSON 语义：install、adopt、check-update、status、doctor、backup、prune-backups、logs、restart、update、resume、restore、rollback、upgrade-cli、approve、agent install/enable/run/once，以及实际代码中的账号维护命令。支持 `--root`、`--json`、`--version`、`--channel`、`--yes`、`--dry-run`、`--manifest`、`--archive`、`--proof`、`--offline`、`--local-build`、PG 选项等。退出码保持 0 成功、2 无更新、3 预检失败、4 操作失败、5 需人工恢复等现有约定；确认实际错误码，不擅自改动。

端到端验证旧实例接管、密钥/证书/卷连续性、备份 ZIP 校验、日志脱敏、备份留存及 CLI 独立升级。不依赖宿主机 Python、pip、Node 或编译器。严格 JSON schema（重复键、长度、未知字段、版本及 digest 等）；安全解包拒绝路径越界、链接和特殊文件，保留现有限额与权限。临时文件私有，敏感值不进入命令日志/JSON；保留原子 rename、fsync、项目级互斥，旧新 CLI 锁路径和语义一致。不得因重写放宽 HTTPS、签名证明或归档校验。

### 2.3 安全事务与代理（P2）

Rust 原样实现并测试现有状态机，包括 CHECKING、PREFLIGHT、STAGED、MAINTENANCE、BACKING_UP、BACKUP_VERIFIED、SWITCHING、迁移/验收阶段及 SUCCEEDED、FAILED_SAFE、RECOVERY_REQUIRED；具体枚举以源码为准。先下载验证，检查课堂/临近截止/在途任务、磁盘、数据库，再关闭写入、备份、切换、单进程迁移、双 Origin TLS、实际版本/schema/worker/数据检查。未知 schema、迁移开始后失败不可盲降级；恢复到独立卷或空 PG 库，经确认切换，保留故障数据。开放新写入后不自动覆盖旧备份。SIGKILL、掉电、并发、重放均应可判定安全状态。

将 agent 一并移植：保持现有受限文件队列、心跳、修订、请求 ID、审批绑定、取消竞态、过期检查、持久 ledger、公开状态脱敏、离线候选及手动/可选稳定版自动审批策略。后台 Python 协议仍可保留在业务容器内，Rust 使用同一 JSON 契约及跨语言 fixture。主站不挂 Docker socket、不读取宿主配置；resources/worker 不接触请求队列。agent 即使主站停止仍能工作。systemd ExecStart 指向 Rust 二进制，不再指向 Python；安装/启用仍需宿主机显式授权。

### 2.4 旧 CLI 迁移（P2 完成门槛）

通过可信发行包中 Rust 二进制执行 `upgrade-cli`，先验证目标架构、版本、来源、权限和实际实例；禁止在事务进行中更换。停止旧 agent、获得同一项目锁、备份旧二进制与 unit/配置、原子安装 Rust 并重启 agent，验证心跳与待审批记录。支持故障后恢复旧 CLI 和 unit，但不能把 CLI 回退误当成数据库回退。切换前保持旧实例原状，迁移不得再建空数据卷。历史 Python CLI 仅保留作兼容测试/历史恢复资料，正式宿主机路径不得依赖它。保留 CI 中旧实现直至等价验收通过。

## 3. 国内网络与离线部署（P3）

### 3.1 网络适配

- 管理器支持显式 HTTP_PROXY/HTTPS_PROXY/NO_PROXY 或宿主机私有配置；系统信任 CA 与可选学校 CA；不得 `-k` 或关闭证书验证。明确 CLI 网络代理与 Docker daemon 镜像代理不同，doctor 分别诊断 DNS、TLS、代理、GitHub Releases、GHCR 和 Docker。Docker 代理由宿主机管理员配置，不自动改全局设置。
- 保持官方 GitHub manifest 为版本事实来源；可选受信 Release 缓存/镜像仓库映射由宿主机配置，默认关闭，Web 不能输入任意 URL。固定允许的仓库、协议、主机和路径，严格重定向策略；镜像镜像索引/平台 digest 必须与官方已验证清单一致，不能相信镜像站自行提供的 latest 或哈希。代理与镜像凭据保存在宿主私有文件，不传给 app/worker；日志脱敏。
- 下载具有连接/总时限、大小上限、退避、临时文件及磁盘预算；支持 Range/If-Range 和 ETag，服务器不支持续传或对象改变时重新下载；最终完整校验哈希与来源证明，未验证对象不得进入可信缓存。对 401/403 等权限错误快速失败，不无限重试。
- 建议新增 `banira prefetch --version ...`（不停止服务）和 `banira doctor --network`，缓存候选归档/清单/证明并预拉取指定 digest；更新时仍独立复验。下载失败保留旧实例，不进入维护阶段。

### 3.2 完整离线包

建议 `banira bundle create --version ... --arch amd64|arm64 [--pg-major 18] --output ...` 与 `banira bundle verify/import`；实际命名在 PR 固定。支持在联网中转机准备、通过学校批准的介质传入目标服务器。包内包含官方 release manifest、归档与校验、可离线验证的证明材料（如策略要求）、目标平台 Rust CLI、Banira 镜像与 Caddy 镜像导出、部署模板、离线说明及自身文件清单。不得包含生产 .env、学生数据、私钥、代理凭据。

导入时验证文件数/大小、签名策略、目标架构、官方镜像索引与平台摘要以及 docker load 后实际身份；保存原始 OCI 摘要关联，不能仅凭本地 tag 判断。必要时使用 OCI archive 保留 digest；若 Docker save/load 不能保真，设计可验证的 OCI 导入方式并实测。未找到所需镜像即报错，不在离线模式联网；Compose 禁止隐式拉取和本地现场构建。保留已有离线参数兼容及本地构建回退路径。

新增完全断网 CI：网络拦截后从空 Docker 环境导入、安装、创建合成账号、交卷、判分，再升级和独立回退，检查内部 CA 与数据不变；分别覆盖 amd64/arm64，SQLite/PG18，验证损坏、错误架构、镜像缺失、证明错误及磁盘不足均安全失败。

## 4. HTTPS/内网部署向导（P4）

### 4.1 安装体验

建议 `banira install` 在 TTY 中提供向导，非交互命令仍可显式指定现有 `--app-host`、`--resource-host`、`--version` 等参数；拟新增 `--tls-mode public|internal|custom`、`--cert-file`/`--key-file` 等参数，默认 public，保留旧调用行为。`install.sh` 仅下载并验证可信 Rust 程序/发行物，再调用 CLI，不重复写入安装逻辑。支持 `--dry-run` 或配置预览，展示两个主机名、DNS 指向、监听端口、数据库、镜像方式、安装目录、证书方案与备份策略。不得输出密钥。

| 模式 | 行为 |
|---|---|
| public | Caddy 公网 ACME 自动证书及续期；DNS/端口预检，失败给清楚提示 |
| internal | 生成 Caddy `tls internal` 配置，复用 CA 卷；自动导出公开根 CA，显示指纹与终端信任安装指南 |
| custom | 采用学校证书，验证 PEM、有效期、SAN、密钥匹配、完整链；受限只读挂载，更新证书不破坏业务卷 |
| HTTP demo | 单独的演示实例，明确不加密，不导入真实学生数据或生产备份；见下节 |

内网不要求公网访问；支持校园 DNS、内部 CA 及离线镜像；两个主机名仍必须不同，建议资源站不同站点域。导出仅根证书，不导出 CA 私钥；由学校管理员核验指纹并统一配置受信根，CLI 不默认写系统信任库。保留 Caddy 资源端敏感路径日志策略。证书到期、域名错误、CA 未信任应被 doctor 明确报告；不得把跳过证书验证作为修复。升级保留自定义 Caddy、证书卷、CA 文件和 TLS 模式，旧配置必须准确识别，不猜测或覆盖用户修改。

### 4.2 受限 HTTP 演示（独立验收，可独立 PR）

普通内网 HTTP 不属于安全上下文。禁止通过关闭 production 或删除 HTTPS 检查让真实学校实例直接使用明文。优先复用现有 Pages 虚构数据演示；如确需 HTTP 服务端演示，新增明确 `--demo-http` 的独立项目/卷/密钥和环境模式，使用合成账号、禁止导入生产数据/备份与真实凭据、禁用 AI/WebDAV/生产更新桥接等不必要能力；页面持续提示明文、仅隔离测试网访问，不能原地转换真实实例。限制监听范围，保留双 Origin、CSRF、权限、CSP 与资源隔离。HTTP 模式不能被宣传成安全生产部署。

安全上下文能力检测：Service Worker、PWA 安装及离线缓存不可用时优雅降级；若 demo 需要幂等 ID，使用 `crypto.getRandomValues()` 的标准 UUID v4 回退（不得 Math.random），核查所有安全上下文 API 与四种 UI。生产 HTTPS 不受影响。若无法可靠实现 demo 与生产数据的隔离，保留 Pages 演示并明确未开放 HTTP 服务端模式，不降低现有安全边界。

## 5. 发布、兼容性和完整验收（P5）

- release workflow 新增 Rust 双架构构建/原生 smoke；cargo fmt/clippy/test、锁文件、依赖审计、SBOM 及构建来源证明。发布 `banira-linux-amd64`、`banira-linux-arm64`、SHA-256 和可核验 attestation；正式清单新增兼容的 CLI 资产字段或版本化 schema，旧 CLI 对新字段的行为先测试。不得让旧版无法读取兼容升级路径，必要时提供分步过渡说明。
- Rust 二进制与离线包采用同一正式 tag/commit；不覆盖已发布不同 digest，不将未测试候选推为 latest。保留现有 GHCR 双架构和 PG18 变体、Release、本地构建及证明策略。首次引导的信任边界写清楚，不要求安装 Rust 工具链。新宿主机前置依赖仅 Docker Engine/Compose、引导所需基本系统命令及可选功能依赖。
- 将 README、deploy/README、生命周期报告、CLI help、版本清单 schema、协议和必要 OpenAPI 同步更新。Web 状态仍由真实 agent 决定；若新增网络/TLS 展示字段，仅脱敏只读，不提供代理密码或任意 URL 输入。

| 验收场景 | 完成条件 |
|---|---|
| 无 Python Linux 主机 | Rust 安装、接管、备份、更新、回退、agent 全流程成功 |
| v0.3.0 → Rust | 合成账号、冻结名单、答案、成绩、附件、证书、审批记录保持一致 |
| v0.2.0 历史实例 | 原接管、升级和恢复路径不退化 |
| 双数据库/架构 | SQLite、PG18 在 amd64/arm64 真实 Compose 与判分通过 |
| 故障注入 | 下载、磁盘、备份、迁移、TLS、健康失败及各阶段 SIGKILL 安全处理 |
| 代理/镜像 | 可信代理、断点续传、镜像 digest 一致性、错误证书、错误凭据测试 |
| 完全离线 | 无网络安装、升级、回退；不隐式 pull |
| TLS | public 配置与测试 ACME、internal CA、custom 证书、升级后 CA 不变 |
| HTTP demo | 不影响 HTTPS 正式环境，不接触生产数据，安全上下文降级正确 |
| Web 与 agent | 权限、CSRF、审批、请求去重、取消竞态、心跳及四 UI 测试通过 |
| 供应链 | 错误 digest/证明、恶意归档、错误架构拒绝；发布资产和源码可追踪 |

实际校园网络、代理、硬件、DNS、CA 信任、证书续期和管理流程仍需学校现场验收。CI 不代替生产环境验收；扫描通过不等于无漏洞。

## 6. PR 顺序及完成标准

| 阶段 | 内容 | 合并门槛 |
|---|---|---|
| P0 | 冻结 Python 契约、历史 fixture、Rust workspace | 基线可重复验证 |
| P1 | Rust CLI 只读/安装/接管/备份等核心 | 行为对齐，真实 Compose |
| P2 | Rust 更新、回退、恢复、agent 与旧 CLI 迁移 | 安全状态机和跨语言协议完整通过 |
| P3 | 代理、可信镜像缓存、预下载、完整离线包 | 断网验收，无隐式网络 |
| P4 | HTTPS 向导、CA 导出、自有证书、独立 HTTP demo | 不降低正式安全性 |
| P5 | 双架构发布、回归、历史升级、文档 | 正式 Release 可安装，宿主无 Python |

每阶段独立 PR、有具体验收命令和结果；依赖阶段先合并。未通过测试不得宣称完成，不删除旧数据，不直接在生产部署验证。对于 Rust 迁移，直到真实历史迁移和故障注入全部通过，旧运维实现不得被移除出兼容测试；最终正式路径只有一个 Rust 核心。

## 7. 最终体验（拟新增参数示例）

```sh
banira install                        # 交互选择网络、TLS、数据库
banira doctor                         # 网络、证书、磁盘及服务诊断
banira prefetch --version vX.Y.Z      # 不中断教学的预下载
banira bundle create --version vX.Y.Z --arch arm64 --output ./offline
banira bundle verify ./offline
banira bundle import ./offline
banira update --dry-run
banira update --yes
banira status --json
banira agent install --yes
```

运维 CLI 本身无宿主 Python 依赖。代理/镜像/离线包与证书向导均使用同一 Rust 核心；Web 继续只申请更新、展示状态，不获取宿主权限。

## 8. 基线参考

- https://github.com/wd-fz/Banira/releases/tag/v0.3.0
- https://github.com/wd-fz/Banira/tree/main/deploy/lifecycle
- https://github.com/wd-fz/Banira/blob/main/docs/deployment-lifecycle-plan.md
- https://github.com/wd-fz/Banira/blob/main/docs/deployment-lifecycle-report.md
- https://github.com/wd-fz/Banira/blob/main/deploy/README.md

本计划基于已核查的 Python CLI 模块、状态机、agent 和 v0.3.0 发布记录；Rust 依赖具体版本、静态链接可行性、离线 OCI 导入方式、证书模式和新增命令在实施中实测确定。尚未写入仓库、实现代码或运行 Rust/离线测试。
