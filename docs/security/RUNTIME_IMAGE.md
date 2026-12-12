# P1 · 运行镜像清单与取舍

依赖 [P0 的证据链](RUNTIME_REVIEW.md)。v0.5.0 候选改用按摘要锁定的 Python 3.13 / Alpine 3.25 官方镜像。历史对照构建继续使用原 Debian 方案。继续只有 base 与 pg18 两种业务镜像，每个实例的主站、资源、worker 和可选 Operations 共享同一制品。默认不启动 Operations。无额外宿主机运行时。

| 边界 | 保留 | 不进入运行镜像 |
| --- | --- | --- |
| 构建 | uv 0.13.14 按 backend/uv.lock 和 pyproject.toml 同步，SQLite 两架构包分别验证固定 SHA-256 和 Alpine 签名 | uv、项目锁文件、依赖缓存、下载中间件、编译器和开发头文件 |
| 应用 | 四个顶层 Python 模块、banira、banira_ops、能力 JSON、Alembic、manage.py、三个运行 schema | 仓库其他脚本、源码开发服务器、测试、样本、私密文件和 VCS |
| 静态 | dist、dist-ops、SDK banira.js、CPython WASI、项目与运行时许可、发行版本文件 | Node、前端源码、source map、开发目录 |
| SQLite | 受校验的 sqlite-libs 3.55.0-r0 和 Python 扩展 | SQLite 命令行、PG 驱动及客户端 |
| PG18 | psycopg-c 3.3.9 动态链接系统 libpq，使用 postgresql18-client 及完整传递依赖，保留 SQLite 扩展 | 额外一套 psycopg-binary 私带动态库、PostgreSQL 服务端、下载工具 curl |

Dockerfile 只从明确目录和单文件收集运行资产，专用 ignore 再限定后缀和文件名。归档继续包含源码、开发和运维工具。资源文件在独立阶段规范权限，避免 chmod 把整个静态目录再写进运行层。SQLite 单包来自 edge，未启用滚动源。上游移除固定包时构建应失败，维护者需重新审核两种架构的包和摘要。其余系统依赖来自稳定源，保留 APK 元数据和 Wasmtime 所需的 libgcc。保留 shell、迁移、umask、exec、服务身份、卷、只读根和 capability 限制。Windows 与源码开发的 Waitress 和 psycopg 二进制选项不变。

部署 PostgreSQL 时按既有契约设置 BANIRA_PG_MAJOR=18 或传入 --pg-major 18，选择 pg18 摘要。不能把已有 PostgreSQL 数据库指向 SQLite 专用变体。构建阶段编译 C 绑定，生产环境检查 libpq.so.5 链接和备份、恢复结果。禁用 Docker socket 挂载，校验两个工具的主版本和恢复目标。

## 切换前的上游核查，2026-12-12

- [组合树依赖审计](https://github.com/wd-fz/Banira/actions/runs/48934359673) 的 pip-audit、RustSec、前端和 SDK npm audit、Trivy 含开发依赖的锁文件扫描均为 0 项，Go 专项通过。继续使用原安全修复和锁定版本，未为版本号变动强制更新。Python、uv、CI PostgreSQL 18 Alpine 的官方摘要与固定值一致。
- [Caddy 2.11.9](https://github.com/caddyserver/caddy/releases/tag/v2.11.9) 仍为上游最新正式版。核对 Docker Hub 的 2.11.9-alpine、alpine 和 latest，前两者索引一致，latest 的 Linux AMD64 与 ARM64 子清单也相同（fc9cbc10 和 9ee99810）。实扫 latest 每架构 0 严重、10 高、18 中、10 低、9 未评级，含有修复版本的系统和 Go 依赖。继续阻断发行。保留 library/caddy 离线兼容，不将替换后的二进制标成官方制品。DNS 变体继续用已锁定的 Go 模块，单独构建和复扫。
- [WASI 上游制品](https://github.com/vmware-labs/webassembly-language-runtimes/releases) 仍停在 CPython 3.12.0，发布于 2023-12，维护风险未解除。PyPI Wasmtime 51.0.0、npm MicroPython 1.29.0-6 和 Pyodide 314.0.8 与锁定值相同。没有已验证的可兼容替代 WASI 包。继续检查固定摘要、无预开放目录与套接字、每任务隔离、资源上限与失败拒绝。后续变更需比对评分和错误语义，禁止批量重算历史成绩。

## 验证

本轮在独立的 Alpine x86_64 文件系统按锁文件安装运行依赖，删除编译工具后验证 Wasmtime 引擎、SQLite 3.55.0、psycopg C 绑定和 PG18 工具。原生 CI 按系统分别收集 APK 与 dpkg 清单，逐个验证 Python 扩展和数据库工具的动态库，按镜像发行版核对 SPDX 软件包。历史基准记录如下。

本地用相同 uv 在 Python 3.12 上装入 42 / 43 个发行包，验证导入。BuildKit 的 AMD64 和 ARM64 配置检查通过，按实际白名单导出开发工作区的 518 个文件，排除测试、锁和缓存。发行包额外有版本和许可。安全工具单测 10 项通过。CI 以真实原生镜像读取 dpkg 和 Python 清单、所有扩展的 ldd 依赖、SQLite 实际路径及 source ID，测试 DNS、CA、时区、Unicode、图像和压缩，执行双库加密恢复与离线安装。最终性能、阻断数与失败复测以当前 PR 记录和 P2 实测为准。

第一次收窄白名单时复用了旧 ignore 中显式列出的两个 schema。旧规则对整个 specifications 目录重新放行，掩盖了 HWF v2 的隐含依赖。[真实 Compose 启动](https://github.com/wd-fz/Banira/actions/runs/48935582065/job/150507993947) 检出缺失。已补齐 v1、v2、Ops 三项，并从业务和运维 Python 语法树提取 schema 引用，双向核对实际文件和两层白名单。另在导出的最小目录运行导入检查。

### 无图形界面的运行边界

[AMD64](https://github.com/wd-fz/Banira/actions/runs/48935947140/job/150511033476) 和 [ARM64](https://github.com/wd-fz/Banira/actions/runs/48935947140/job/150511033486) 的 PG18 首轮动态库检查均报告 _tkinter 缺少 libtk8.6.so、libtcl8.6.so。回到精简前归档，两架构各核查 base 的 104 个、pg18 的 106 个扩展与程序，均只有这个已不可用的图形扩展缺少这两项。业务、运维、迁移和管理脚本无 Tk 依赖。

只在缺失项精确匹配、不是符号链接且系统包管理器不拥有文件时，从运行层移除该不可用的可选扩展，并在构建日志记录名称和原始摘要。若上游已经补齐则保留。没有清理任何包元数据、整批删标准库或改变漏洞过滤规则。继续对每个保留的扩展运行 ldd，增加桌面模块依赖回归。下层已有字节不计为节省。安全工具测试增至 11 项。

## 标准代理的独立构建

官方标准镜像包含未随上游标签更新的系统与 Go 依赖。标准代理采用官方 Caddy 的 cmd/caddy 入口，复用 DNS 代理已经锁定的 Go 依赖图，保留原有容器路径、命令和 CA 卷。标准版逐架构核验模块列表，拒绝加载供应商 DNS 插件。构建时更新 Alpine 软件包，生成 SPDX，独立保留 Trivy 原报、数据库摘要和密钥扫描结果。

Standard Caddy 工作流只在受信主线发布已校验的双架构索引，标签使用唯一运行编号和尝试次数。通过镜像配置摘要核对已推送的原生制品，给索引签发构建证明。改动 Compose 固定摘要前，维护者需要检查新索引与证明，在真实 HTTPS 及离线升级中复测。原有部署依旧从历史归档读取镜像来源。
