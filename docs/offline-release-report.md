# v0.5.1 预制离线发行记录

## P0  文件和信任边界

每份压缩包只面向一种 Linux 架构和数据库客户端。外层 `offline-manifest.json` v1 记录版本、提交、架构、变体、三种入口和每个普通文件的相对路径、长度、SHA-256。三种 OCI 身份分别记录索引、平台和运行配置摘要。清单不包含自己的哈希，外部索引绑定清单和最终压缩包。

```mermaid
flowchart TD
  A[原生镜像测试与安全证据] --> B[冻结清单与证明一]
  B --> C[按摘要读取 OCI 对象]
  C --> D[managed v1 / dns v2 / external v2]
  B --> D
  D --> E[外层清单与压缩包]
  E --> F[原生断网安装验收]
  F --> G[离线索引与证明二]
  G --> H[草稿远端核对与发布]
```

`scripts/offline_release.py` 只读取本地输入。正式发行通过 `export_release` 从已发布到 GHCR 的不可变摘要导出应用和 DNS 代理，标准代理沿用 `export_managed` 与归档锁定的摘要。PR 和手动候选只用同一次 CI 的本地 OCI 导出。每包核对三个镜像与实际扫描的配置身份。独立目录保留重复文件，以便在任意介质上用旧式 `bundle verify/import` 分别校验和导入，不依赖链接或共享层解析。

`banira offline verify 目录` 校验完整白名单、内容和三份内部清单。独立可信 CLI 还可使用 `offline unpack 压缩包 --checksum 摘要文件 --output 新目录`，在私有暂存目录拒绝不规范路径、重复项、链接、特殊文件、超限体积及多余成员，通过完整校验后才改名。启用来源验证时再传 `--require-attestation --proof offline-provenance.jsonl --trusted-root 受信根文件`。不应先执行未验证下载中的程序。外部可信摘要或独立证明是信任起点。

本地检查包括 Rust 1.93 的 fmt、Clippy、单元及集成测试，覆盖非法归档成员、历史目录、OCI 配置及协议兼容。四格真实制品和资源数据由发行工作流提供。

## P1  安装与升级

安装脚本从自身目录读取受固定摘要约束的原生 CLI。使用同一中文向导，限制可选证书模式，依据包规格选择数据库。原生预检检查系统时间、Docker、空间、域名、端口、证书和既有项目。在同一实例根下按模式导入缓存，复用原安装、备份、事务和回退。升级预览允许填充缓存。完整命令与错误恢复见[离线安装](offline-install.md)。

本地检查覆盖 Bash 语法、ShellCheck、原生安装参数、Rust 测试及 Clippy。四包的真实 Docker 验收在发行矩阵生成最终字节后执行。

## P2  发行与晋级

`release.yml` 将发行分为冻结输入、签发内部证明、四格原生验收、签发压缩包和索引证明、核验草稿及晋级。候选通过 OCI 描述文件本地生成索引，以 `-ci.` 标记，只上传 Actions artifacts。正式标签的应用和 DNS 镜像按已验证索引从 GHCR 导出。标准代理在两架构核对层和配置，生成 SPDX 与原始 Trivy 证据，通过和其他镜像相同的严格门禁。

每格使用全新 runner，先检查镜像未缓存，再在无默认路由的命名空间解压安装，校验健康、重复导入、v0.5.0 升级、中断恢复与回退。仅上传通过测试的原压缩包。单文件须小于 2 GiB，打包与晋级任务各限 35 分钟，新增制品保留 7 天。每个构建记录实测压缩、展开、构建新增占用、起始磁盘余量与耗时，写入 Actions 摘要和正式 offline-index.json。

草稿需要 41 个确切文件。晋级前按 GitHub API 的上传状态、大小和 SHA-256 全量比对。失败后仅续传缺失或替换草稿内不完整的预期文件。公开版本仅允许完全一致的重跑。四项本地单测覆盖完整清单、部分上传、未知及重复资产、已有发行不被覆盖。P1 的一次历史下载遇到 NETWORK_RATE_LIMITED，历史准备步骤加入有界退避，断网阶段不重试下载。

## P3  验收方法与记录

- 在全新原生 Linux runner 上确认三个目标镜像未缓存。隔离 CLI 的网络命名空间，拒绝 pull、build 和 buildx，检查默认路由和 DNS 请求计数。对最终压缩包做独立校验、安全解压、只读介质中文向导、内网双站 HTTPS、新装、重复导入和外部 Nginx/Caddy 实测。DNS 使用导入测试，签发与续期继续由独立的 Pebble 流程验收。
- 复用合成班级、提交、WASI、加密备份、恢复和事务中断测试。历史版 v0.5.0 在同一网络隔离下升级到验收包并回退。比较业务快照、密钥指纹、数据卷和 CA。四 UI、浏览器、PWA、HTML SDK、独立运维权限由原有发行门禁并行覆盖。
- Arch Linux 为 x86_64 QEMU/KVM 虚拟机，非实体机。用固定摘要的官方 cloudimg，准备 Docker 与 Compose 后关闭虚拟网卡，通过只读介质安装 SQLite 包。验证未信任 CA 时请求失败，临时虚拟机内显式信任后两站 HTTPS 成功。不会写入 runner 的信任库。
- 本地使用 v0.5.0 的真实公开输入与同一标准代理构建的已存档扫描报告演练了 amd64 SQLite 组包。配置摘要与原扫描一致。历史样包压缩 421686932 字节，展开 441916136 字节，构建新增 863854592 字节，耗时 51.24 秒。未上传或改动任何历史附件。此数据仅供预算参考，正式版本以新索引为准。
- 本地真实输入拒绝测试覆盖镜像层、CLI、归档和证明被改动，额外或缺失文件，架构和数据库错误，离线 ACME，空间不足，缺失 Docker、无效 socket 和端口冲突。预检首次使用无法解析的测试域名，得到 OFFLINE_DNS_UNAVAILABLE，换成可解析域名后通过。兼容从含父目录分量的外部路径启动，归档内仍拒绝父路径。

## 候选验收实测

[P0 #76](https://github.com/wd-fz/Banira/pull/76) 的七条工作流均通过。[P1 #77](https://github.com/wd-fz/Banira/pull/77) 历史下载遇到一次 NETWORK_RATE_LIMITED，[重跑失败项后通过](https://github.com/wd-fz/Banira/actions/runs/49053414880/attempts/2)。本地从 CI 真实 OCI 和原生程序演练中文预览，首次因剩余空间低于 2 GiB 拒绝，清理本地临时压缩文件后，从含空格的只读目录启动向导及非交互预览均通过。

[P2 #78 的四份压缩包](https://github.com/wd-fz/Banira/actions/runs/49053866539) 使用 v0.5.1-ci.83。四格均通过全新安装、合成班级判题、断网升级及数据恢复。下表的容量单位均为字节。构建新增占用为构建前后磁盘可用空间之差，包含暂存树及压缩包。Actions 存储为上传后的 artifact 大小。

| 架构与数据库 | 压缩 | 展开 | 构建新增占用 | Actions 存储 | 构建秒数 |
|---|---:|---:|---:|---:|---:|
| amd64 SQLite | 422008760 | 442512098 | 864829440 | 422010741 | 11.72 |
| arm64 SQLite | 413704210 | 507041316 | 921083904 | 413706192 | 10.22 |
| amd64 PG18 | 445931651 | 466529973 | 912773120 | 445933672 | 10.05 |
| arm64 PG18 | 437316307 | 530767325 | 968421376 | 437318329 | 11.32 |

[P3 #79](https://github.com/wd-fz/Banira/pull/79) 第一次历史迁移中，ARM64 PostgreSQL 的 443 端口被占用，AMD64 SQLite 基线的 Caddy 未启动，后者日志没有给出确切原因。[两项均原样重跑通过](https://github.com/wd-fz/Banira/actions/runs/49054729151/attempts/2)。AMD64 PostgreSQL 的离线候选测试在联网准备时四次返回 NETWORK_ACCESS_DENIED，[换运行机重跑通过](https://github.com/wd-fz/Banira/actions/runs/49054729274/attempts/2)。以上候选与带正式证明的发行附件具有不同的字节身份，正式包以标签工作流和同版 offline-index.json 为准。

P3 的四个 v0.5.1-ci.84 预制包均通过原生断网测试。首次 Arch Linux 虚拟机实际安装成功，随后 [doctor 检查失败](https://github.com/wd-fz/Banira/actions/runs/49054729274/job/150909229451)。cloud-init 未设置 HOME，已安装程序在识别实例后仍试图读取用户主目录。修复后优先使用显式目录或程序所在实例，仅在需要默认目录时读取 HOME。增加无 HOME 的原生命令回归测试，并在虚拟机中显式移除 HOME 后检查服务和导出 CA。

修复后 [v0.5.1-ci.85](https://github.com/wd-fz/Banira/actions/runs/49083416086) 的 20 项 Rust 测试、四格原生安装和回退通过。历史 PostgreSQL 测试遇到一次下载拒绝和一次旧版代理未启动，[原样重跑通过](https://github.com/wd-fz/Banira/actions/runs/49083416111/attempts/2)。[Arch 虚拟机](https://github.com/wd-fz/Banira/actions/runs/49083416086/job/150993837613) 在无 HOME 的环境下通过 doctor 并导出 CA，信任前 curl 返回 60。随后验收脚本退出 1。日志记录了 systemd-networkd 仍有活动套接字、网络服务重新启动，未打印失败命令。虚拟机测试改为核对预先设定的网卡地址和驱动，再解除这张虚拟网卡的驱动绑定。安装前后均打印并核对网卡不存在、IPv4 和 IPv6 无默认路由，并分别检查信任前后的 curl 结果。

## 最终候选验收

2026-12-13，P3 提交 712e96f 的 [v0.5.1-ci.86 验收](https://github.com/wd-fz/Banira/actions/runs/49087177034/attempts/2) 通过。AMD64 SQLite 的历史制品准备首次遭遇 NETWORK_ACCESS_DENIED，ARM64 SQLite 的 v0.3.0 基线首次未能启动 Caddy。[历史基线](https://github.com/wd-fz/Banira/actions/runs/49087177021/attempts/2)和制品准备均在新 runner 上原样重跑通过。未降低扫描、版本、证书或故障恢复要求。

| 真实 Docker 断网验收 | 压缩字节 | 展开字节 | 构建秒数 |
|---|---:|---:|---:|
| [amd64 SQLite](https://github.com/wd-fz/Banira/actions/runs/49087177034/job/151004326013) | 422029865 | 442547567 | 9.48 |
| [arm64 SQLite](https://github.com/wd-fz/Banira/actions/runs/49087177034/job/151004325986) | 413745587 | 507260385 | 10.70 |
| [amd64 PG18](https://github.com/wd-fz/Banira/actions/runs/49087177034/job/151004326008) | 445944705 | 466565394 | 13.08 |
| [arm64 PG18](https://github.com/wd-fz/Banira/actions/runs/49087177034/job/151004326015) | 437349009 | 530986052 | 11.78 |

[Arch Linux x86_64 虚拟机](https://github.com/wd-fz/Banira/actions/runs/49087177034/job/151009287752) 在断开网卡后完成 SQLite 安装，未设置 HOME 时可检查服务和导出 CA。信任前 curl 返回 60，虚拟机内显式更新 CA 后两个 HTTPS 站点均通过验证，安装前后无 IPv4 或 IPv6 默认路由，脚本退出码为 0。未使用 Arch Linux 实体机。四个阶段分别人工合并时，各次合并结果的文件树均与对应已验收的 PR 头提交一致。

## v0.5.1 正式发行

2026-12-13，P0 至 P3 人工合并后的[主线提交 62f0d36](https://github.com/wd-fz/Banira/commit/62f0d36580699ac8d697ddfc6f20cdb108dc6152b82e926b92b4425139c884f6) 通过验收。[正式发行](https://github.com/wd-fz/Banira/releases/tag/v0.5.1) 共有 41 个附件。以下数据来自带来源证明的[正式索引](https://github.com/wd-fz/Banira/releases/download/v0.5.1/offline-index.json)，容量单位为字节。

| 原生断网验收 | 压缩 | 展开 | 构建新增占用 | 构建秒数 |
|---|---:|---:|---:|---:|
| [amd64 SQLite](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151020735984) | 422058714 | 442604395 | 864989184 | 9.50 |
| [arm64 SQLite](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151020735913) | 430224718 | 895970644 | 1326432256 | 13.39 |
| [amd64 PG18](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151020735957) | 445970666 | 466621463 | 912887808 | 8.75 |
| [arm64 PG18](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151024502321) | 454659697 | 946174803 | 1401122816 | 14.09 |

- [首次 arm64 PG18 验收](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151020735983) 在新装和重复导入后退出 1。日志未标明触发退出的断言，原因未确定。只重跑失败项及其后续作业，原门禁通过。[Arch Linux x86_64 虚拟机](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151027682821) 也通过正式包断网验收。
- [首次上传作业](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151028774500) 创建草稿后立即查询，列表中尚未出现该标签。作业在上传前停止，草稿内有 0 个附件。确认草稿可见后，[重跑上传作业](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151029131100) 复用已验收制品，逐一核对远端名称、大小和摘要后发布。[更新 latest](https://github.com/wd-fz/Banira/actions/runs/49092985688/job/151029515263) 成功。
- 发布后从公开下载链接取回四个包、对应摘要和独立证明。核对 GitHub 资产摘要、SHA-256 文件、受信根、仓库、发行工作流和标签，四个包及索引均通过。两个 amd64 包另用经过来源验证的正式 CLI 严格解包，逐字节对比 CLI、发行清单和 DNS 入口清单。GHCR 的应用镜像 latest 和 v0.5.1 索引摘要均与正式清单一致。
- 发布后主线补充草稿可见性处理。创建成功后立即查询，如尚未查到，依次等待 1、2、4、8、15 秒再查。只重试读取，超时在上传前停止，返回重复标签立即报错。新增四项单测覆盖延迟、超时、已有草稿或公开版本及重复标签。该改动用于后续发行，v0.5.1 的标签和附件保持不变。

## v0.6.0 内容寻址实测

本地原生 amd64、临时内存文件系统，以官方 v0.5.1 SQLite 包为对照，同一输入重复压缩得到相同摘要。CLI 还原、三入口校验和原始清单逐字节比对通过。92 个文件引用归并为 51 份内容，44 个 OCI 层引用包含 17 个不同层。

| 实测 | v1 | v2 |
|---|---:|---:|
| 传输字节 | 422058714 | 192016337 |
| 内容字节，不计索引 | 442589199 | 189997571 |
| 解包校验耗时，秒 | 4.746 | 4.239 |
| 解包进程 CPU 秒 | 4.709 | 4.088 |
| 解包新增文件峰值，字节 | 442834944 | 632979456 |

压缩体积下降 54.5%，临时空间增大。v2 构建 6.943 秒，CPU 6.814 秒。上述数据仅为历史样本。各候选原生 job 的 offline-metrics 制品记录实际运行机的 v1、v2、构建、还原和导入数据。每 100 ms 采样私有目录已分配文件块，CPU 为 CLI 子进程用时，排除容器守护进程。仅在四套实际还原结果均通过断网安装、升级、回退，且各包确有容量收益后才额外签署和分发 v2。

### 增量验证

开发样本使用公开的 v0.5.1 amd64 SQLite 和 Actions 49460270285 的预制 v0.5.2-ci.93。后者仅是 CI 产物。增量包 122774240 字节，共传递 36 个对象、复用 14 个。还原后递归比对完整目录无差异。分别省略基础包、提供错误版本和移去一个基础层，均在生成输出前拒绝。正式候选另由四个原生验收任务实测 v0.5.1 实例升级、业务快照与独立回退，结果由各自的 offline-metrics 记录。

### 跨系统验收

Ubuntu 原生 runner 验收两种架构和数据库，断网目标使用私有网络命名空间，独立监听 18074/18475，避免与共享 runner 的 443 冲突。Arch KVM 保留默认 80/443。Debian 13 KVM 使用固定 SHA-512 的官方镜像，先安装 Docker，再从虚拟机解绑唯一外部网卡。仅在隔离客户机内启用临时 DNS、Pebble 和合成凭据，给测试 Caddy 挂载只读测试 CA。验证 v0.5.1 预制包受限 DNS-01 双站、严格断网拒绝、升级前后证书指纹、ACME 账户、数据卷和环境连续性，再校验目标包默认公网端口的签发路径。禁止拉取和构建，校验测试 DNS 记录已清理。测试 CA、私钥、模拟服务和 Docker 包装脚本不进入发行包。以上均为虚拟化验收，实际结果以对应工作流为准。
