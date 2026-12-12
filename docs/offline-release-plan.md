# Banira 预制离线发行包与一键离线部署计划

> 建议仓库路径：`docs/offline-release-plan.md`。建议作为 v0.5.1 的专项改进，实际版本由维护者决定。以正式发布的 v0.5.0 和实施时最新 main 为基线。仅提交计划文档，不修改实现或已发布制品。分 P0～P3 四阶段实施。

## 1. 背景与核心目标

当前 `bundle create` 可以制作完整离线目录，但需要制作端访问 GitHub Releases 和 GHCR（以及旧版代理所需的 registry）。正式 Release 提供源码归档、CLI、摘要、SBOM 与证明，却没有可直接下载的完整离线包。对只能下载 GitHub Release 附件、无法访问镜像仓库的用户，这使离线部署仍有不必要的门槛。

目标：每次正式发行自动附带适配 AMD64/ARM64、SQLite/PG18 的完整预制离线包；用户仅下载对应包并在已安装 Docker/Compose 的 Linux 主机上校验、解压和运行安装向导，即可完成内网 HTTPS 部署。保留 `bundle create` 用于定制与历史版本，不再将它作为普通用户离线安装的必经步骤。

非目标：不要求宿主安装 Python、Node、Rust、Go；不更换 Flask/Vue/Rust/Caddy 架构；不把 PostgreSQL 服务端、Docker Engine、Docker Compose、学校证书私钥或任何生产数据打入发行包；不削弱既有安全门禁或供应链校验；不修改已正式发布的 v0.5.0 附件。完全没有网络的机器仍须通过可信介质取得预制包和宿主依赖；DNS-01、公网 ACME、远程 AI 等功能自身可能需要联网。

## 2. 发行制品契约

每个正式版本发布以下四个完整包及对应 `.sha256`，版本号进入文件名（下表以 v0.5.1 为例）。原有发行附件、在线 CLI 安装与 OCI 摘要契约保持不变。

| 发行附件 | 架构 | 数据库 |
|---|---|---|
| `banira-offline-v0.5.1-amd64.tar.gz` | x86_64 | SQLite |
| `banira-offline-v0.5.1-arm64.tar.gz` | AArch64 | SQLite |
| `banira-offline-v0.5.1-pg18-amd64.tar.gz` | x86_64 | PostgreSQL 18 客户端 |
| `banira-offline-v0.5.1-pg18-arm64.tar.gz` | AArch64 | PostgreSQL 18 客户端 |

四包均包含与同版正式发行完全一致的原生 CLI、CLI 校验材料、发行归档及其摘要、release/cli/ingress 清单、应用镜像、标准 Caddy 和 DNS 专用 Caddy 的目标架构 OCI 制品、关联 SBOM/原始扫描证据及内部来源证明、中文 README、安装脚本。不得包含其他架构的不必要镜像层。PG18 包不含数据库服务端，必须使用可达的、预先配置好的同主版本 PostgreSQL。默认推荐 SQLite 包。

为兼容当前离线目录格式，首版可采用外层发行容器，内部保留独立的 managed（schema v1）及 dns（schema v2）规范 bundle；外部代理从经校验的同一应用内容生成/选择 schema v2 external 目录，不依赖代理镜像。不得把新增的安装脚本或 SBOM 文件随意放进现有严格白名单的 bundle 内。首版优先采用可审计的普通文件目录，允许实测后的可控重复；若重复体积明显影响发行，再单独评审共享内容存储/新 schema，禁止为去重使用未审查的软链接、硬链接或宽松校验。新外层清单与历史 `bundle verify/import` 分离，旧目录继续可用；每个实际导入目录必须满足已有或经兼容测试的新契约。

发布前实测四包大小、压缩/解压空间、生成时间、GitHub Release 单附件大小限制及 Actions 制品/磁盘/时间预算。优先保持单文件体验；超限必须报告并停止该发行，不能静默省略镜像或证明。确需分卷或精简模式时由维护者另行批准并更新契约。

## 3. P0 — 离线包构建链与兼容契约

### 3.1 核对源码与制品来源

- 核查 `deploy/rust/src/bundle.rs` 的 `create`、`verify_bundle`、`import`、`files.json`、CLI/发行归档/OCI 校验；当前 managed 与 DNS 模式的 `caddy/` 内容不同，external 不允许带 `caddy/`。不要错误地将两种代理直接塞入同一旧格式目录。
- 核查 `deploy/rust/src/oci.rs`、`source.rs`、`dns.rs`、`manifest.rs` 与 `deploy/install.sh` 的实际契约；确定项目自有标准 Caddy 与历史 `library/caddy` 的兼容路径。
- 保留现有面向已发布版本的 `bundle create --version ...`。新增可从经过校验的本地发行输入组装目录的内部构建接口（如 `bundle assemble` 或受测试的发行辅助程序），而非将生产令牌交给普通安装器或允许从任意仓库下载。
- 构建输入为实际发行的精确字节：最终 release/CLI/ingress 清单、源归档、每架构原生 CLI、经过原有安全检查的 OCI 索引、平台 manifest 和 blob、对应的证据及第一阶段来源证明。使用现有 OCI 校验逻辑重新核对 digest、大小、架构、配置和各层，不接受重新构建的“等效镜像”替代。
- 复用现有安全下载、原子写入、容量检查、白名单、归档路径防护及校验；保证构建失败不留下可发布的半成品。历史 v1/v2 bundle 的 verify/import 和旧版升级回退保持兼容。

### 3.2 证明与清单设计

- 外层离线制品清单（建议 `offline-manifest.json`）绑定版本、源码提交、架构、数据库变体、入口模式、内部制品路径、大小与 SHA-256、OCI 索引及平台摘要，明确关联内部 release/CLI/ingress 清单与证据。
- 第一阶段签发原有发行输入（release manifest、CLI、源归档、ingress manifest、扫描和 SBOM 等），将其证明放入离线包；完成压缩后再对外层压缩包及离线发行索引签发第二阶段证明，作为独立 Release 附件，例如 `offline-provenance.jsonl`。不能把某个压缩包自己的证明或 SHA-256 先塞进该压缩包导致自引用。
- 校验外层包可使用从可信 Release 获取的 `.sha256`；来源证明使用受信的 Sigstore 根与已验证的 GitHub CLI/等价受信验证器，验证仓库、发行 workflow、tag 与制品摘要。普通校验不能宣称仅靠同包自带哈希就能证明发布者身份。启用 `--require-attestation` 时支持完全离线验证，需预先取得可信根和本地验证工具，不得静默联网或降级。
- 归档提取拒绝路径穿越、绝对路径、链接/设备文件、重复路径、超限文件数/体积、额外未声明文件等；验证通过后才允许导入。输出清单与错误码应可定位实际阶段，不包含认证信息。

P0 交付：制品/清单契约、组装接口、兼容和篡改单测、发行输入及证明关系图。无须发布正式版本。

## 4. P1 — 开箱即用的离线安装与升级

- 在包外层提供 `install.sh`，由脚本所在目录定位内容，支持任意当前工作目录、带空格路径、可读 U 盘及无网络环境。用户先使用可信外部校验材料验证压缩包再解压运行；安装脚本在执行包内 CLI 前核验本地二进制、架构和预期摘要，并用 CLI 验证完整 bundle。
- 安装器默认采用 SQLite 包的 managed + internal TLS，个人测试默认可选择回环监听；PG18 包引导填写现有数据库连接配置，不在命令行明文传递密码。支持复用现有双域名/证书/端口/目录/数据库向导、`--dry-run`、`--yes`、`--directory`、`--teacher` 及已明确支持的参数。
- 预检 Linux 架构、Docker Engine 26+、Compose 2.40.3+、Docker 权限、磁盘、时钟、端口、主站与资源站域名解析及必要证书。缺少宿主依赖时明确告知，不尝试在线安装软件；不自行改变系统防火墙、信任库或用户组。
- 先校验选定离线 bundle，再在同一目标 root 执行 `bundle import`，随后 `install --offline --version <包内固定版本>`。所有容器使用已导入且校验的精确镜像身份，禁止 pull、build、隐式下载、latest 查询或联网证书签发。使用默认内网 CA 时可完全断网；custom/external 需要预先提供可信证书/外部代理；DNS 模式离线仅能导入镜像和配置，真实签发与续期需联网，明确提示并在不具备证书时拒绝宣称部署成功。
- 结束后输出主站 URL、资源站 URL、CLI 路径、实例目录、CA 公共证书及指纹、检查命令。创建教师使用交互密码；CA 信任由管理员核验后手动分发，禁止自动全局信任未知 CA。
- 支持同版重复导入、已有实例识别、安装中断后的恢复；不得覆盖现有密钥、卷或数据，不得将已有实例误当作全新部署。已有实例明确走 `upgrade.sh` 或 `install.sh --upgrade`（选定并文档化一种正式入口），复用 `update --offline --version ... --dry-run` 与经确认的实际更新，保留备份、维护窗口、数据指纹、代理及版本回退。若包变体与现有数据库/架构不匹配，明确拒绝。
- 错误报告至少区分错误架构、缺 Docker/Compose、权限、磁盘、缺镜像、摘要不符、域名/端口/TLS、已有实例和事务恢复；不要将本地离线缺件归为 NETWORK_ACCESS_DENIED。安装过程无网络请求，不把静态证明的在线查询当作必经步骤。

理想用户路径（新版本实现后才成立）：

```sh
sha256sum -c banira-offline-v0.5.1-amd64.tar.gz.sha256
tar -xzf banira-offline-v0.5.1-amd64.tar.gz
cd banira-offline-v0.5.1-amd64
bash install.sh
```

P1 交付：安装器、升级入口、错误诊断与四包本地生成测试。保留旧 CLI 用法，不扩大宿主维护接口权限。

## 5. P2 — GitHub Actions 自动发行预制包

当前 `.github/workflows/release.yml` 先完成 candidate/安全/离线回归，再由 registry 发布并校验镜像索引，publish 生成最终清单、签发证明和上传附件。现有 `bundle create` 依赖公开 Release，不能在 draft 内循环等待它自己发布。实现如下无环依赖链：

1. 保留原有构建、双架构验证、漏洞扫描、回归与发行门禁，失败则不启动正式发布。
2. 生成经验证的 OCI 索引和平台摘要；从同次已验收制品与固定摘要读取实际内容，验证内容一致，不重复构建业务镜像。
3. 冻结原有正式 release/CLI/ingress 清单及精确字节，签发并校验第一阶段来源证明。即使 Release 仍是草稿，也从本地 workflow artifacts/经批准的固定摘要仓库读取，不依赖公开 Release API。
4. 四格矩阵生成预制包，包含标准与 DNS 代理的对应平台镜像及各自的可校验模式；输出外层清单、压缩包、SHA-256、构建记录和实际大小。
5. 在真实 AMD64/ARM64 runner 上对最终压缩包执行校验、解压、完全断网导入与安装；通过后对同一压缩包及外层索引签发第二阶段来源证明。验收后不得重打包或更换字节。
6. 将四包、四份摘要、离线发行索引及证明与原有附件上传到同一 Draft Release。检查远端所有必需资产名称、大小及摘要（远端下载复核或等价可信校验），防止附件上传不完整。
7. 仅当原有发行门禁、四包验收及全部附件校验通过，才转为正式 Release 并按现行版本策略更新 latest。任何缺包、扫描失败、证明失败、上传失败均保持 draft，不触碰既有正式版本或自动降级政策。

- PR/手动候选运行使用 CI 专用版本和 Actions artifacts，不能写正式 Tag、Release 或 GHCR 发布索引；正式签发权限仅在授权 tag 的必要作业中可用，沿用最小权限和固定 Actions 引用。
- 使用独立打包/测试矩阵，避免一个 publish job 同时持有四个大型镜像集；设置明确的磁盘、超时和制品保留策略，实测而不是假定能在现有 15 分钟 publish 限制内完成。处理可恢复的上传失败和重复运行，正式发布后不使用 `--clobber` 覆盖历史附件；重跑比对已发布的离线索引/摘要，不一致则报错。
- 保留原有严格或经独立审批已生效的风险门禁，扫描与 SBOM 覆盖真实打包的应用、标准及 DNS Caddy。不要把离线包当作绕开安全发布的独立通道。

P2 交付：更新后的发行工作流、四格 CI 预制包、无环证明链、上传完整性与重试测试、资源占用报告。

## 6. P3 — 全量断网验收与文档

| 测试维度 | 必须覆盖 |
|---|---|
| 四格矩阵 | AMD64/ARM64 × SQLite/PG18，使用实际最终压缩包、对应架构 CLI 与真实 Docker 服务 |
| 纯离线 | 清空测试实例及相关镜像缓存；构建/准备阶段结束后，阻断公网出站，保留本机/必要测试数据库通信；验证没有隐式 DNS/API/registry 请求，无 pull/build，真实安装完成 |
| 网络接入 | 内网 CA、双域 HTTPS、默认及自定义端口、独立资源站、外部代理已有证书；DNS 镜像离线导入，Pebble/四 DNS 模拟继续单独验收，不能宣称真实断网 ACME 签发 |
| 业务与数据 | 教师创建、登录、建班、学生提交、HTML SDK、WASI 判题、PWA、独立 Ops 原有安全能力、加密备份与恢复 |
| 生命周期 | 同包重复导入、从支持历史正式版升级、断网回退、事务中断恢复、密钥/卷/成绩与数据指纹保持 |
| 负面测试 | 错误架构/数据库、缺失或额外文件、篡改 OCI 层/CLI/归档/证明、归档路径问题、磁盘/权限不足、端口冲突、证书不信任、缺 Docker、网络意外恢复、上传失败及 draft 重跑 |
| 主机兼容 | 既有 Linux CI 环境；增加 Arch Linux 真实或明确标记的虚拟机测试，核对 Docker/Compose、CA 信任说明；未做实机则如实记录 |
| 发行完整性 | 四包文件名、大小、SHA-256、外层证明、内部清单和 OCI digest 与同版在线制品一致，已发布附件重跑不被覆盖 |

- README 增加“在线安装 / 下载预制离线包”并列入口，默认推荐普通用户下载对应架构 SQLite 离线包；发行说明直接列出四份下载入口、区别和实际大小。
- 编写独立离线安装章节，解释宿主 Docker/Compose 前置依赖、Arch Linux CA 信任、局域网域名配置、PG18 另备数据库、DNS-01 需联网、离线升级与诊断。保留自制 bundle 作为高级运维功能，不再要求用户准备联网中转机。
- 测试须使用合成数据和授权环境；不能仅以源码测试、Docker 已有缓存或候选目录测试代替最终压缩包真实断网测试。所有实际失败和重试均报告。

## 7. PR 顺序与最终交付标准

| 阶段 | 主要内容 | 验收 |
|---|---|---|
| P0 | 本地输入组装、格式/校验/证明设计 | 不依赖已公开 Release，旧 bundle 兼容，篡改拒绝 |
| P1 | 一键离线安装及升级 | 真正离线、数据安全、可诊断 |
| P2 | 自动生成并发布四包 | 精确制品、完整证明、draft 原子晋级 |
| P3 | 完整回归与文档 | 四格断网实测、旧版回退、最终主线验证 |

最终要求：四个正式离线附件可独立下载；每包仅需预装 Docker/Compose 的对应 Linux 主机及必要的本地工具，默认内网 TLS 无互联网需求；无需自行执行 bundle create、docker pull/save、编译源码或登录 GHCR；原有在线安装和自制 bundle 不退化；镜像及证据与同版正式发行一致；所有生效安全门禁和兼容性验收通过。维护者审核最终主线后才决定创建新 tag 和正式 Release。不得自动合并 PR、批准风险例外、补写旧版正式发行附件或发布正式版本。

## 8. 源码依据与实施边界

- https://github.com/wd-fz/Banira/blob/main/deploy/rust/src/bundle.rs
- https://github.com/wd-fz/Banira/blob/main/deploy/install.sh
- https://github.com/wd-fz/Banira/blob/main/.github/workflows/release.yml
- https://github.com/wd-fz/Banira/blob/v0.5.0/deploy/README.md
- https://github.com/wd-fz/Banira/releases/tag/v0.5.0

本计划参考上述实际源码及前述需求。外层包布局、安装器参数、命名和 v0.5.1 均为待实施设计；制品实际大小、runner 资源、最终实现及断网兼容性尚未实测。本文仅为开发计划，尚未实施或修改发行流程。
