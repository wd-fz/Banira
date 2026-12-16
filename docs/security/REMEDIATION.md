# 整改记录与升级影响

> 以下记录保留当时的测试范围、制品与结果。当前版本和后续开发仅支持 [SQLite](../sqlite-only.md)，旧版矩阵不再作为开发或部署要求。

| 范围 | 落地改动 | 验证或迁移事项 |
| --- | --- | --- |
| Python 服务镜像历史对照 | 固定 uv 和 Python 3.12 slim trixie 平台索引，构建时更新系统包，验证 PGDG 公钥，移除运行期 pip 和 ensurepip | 在镜像外做依赖安装与升级，保留 PostgreSQL 18 的 dump/restore 工具 |
| v0.5.0 镜像 | 使用按摘要固定的 Python 3.13 / Alpine 3.25、签名 SQLite 3.55.0 包及标准模块 Caddy 项目构建。PG18 客户端与 psycopg-c 共享系统 libpq | 依照[部署指南](../../deploy/README.md)更新原生 CLI，离线站点重新打包。保留旧代理和原数据卷用于回退 |
| SQLite 历史对照 | 仅替换 libsqlite3-0，按架构校验 Debian 3.55.0-1 SHA-256，备用快照同样验证，未引入滚动 APT 源 | 2026-12-11 20:13 UTC 的签名 InRelease 经 Debian 归档密钥验证，核对 Packages.xz 和两份包摘要。检查点 CI 验证两个平台的实际加载版本。稳定版包含相应安全更新后再评估回归发行版维护 |
| DNS、Go、npm | 升级 Go 至 1.27.5 及受影响的 x/net、x/crypto、压缩、JOSE、遥测依赖。DNS 基础层执行 apk upgrade。锁定 Workbox 使用的 glob 14.0.9，未强制升级应用主框架 | 上游 certificates v0.30.2 不能配合新 JOSE API，采用锁定的上游提交 a4f00d0ba02b，正式兼容版可用后复查。保留四家供应商、原生 CLI 与来源清单 |
| 认证和输入 | 账号、来源和组合窗口，成功登录退回本次预算，改密再次认证独立限速。HTTPS 主站 Cookie 使用 __Host- 前缀。拒绝重复 JSON、非有限数字、参数冲突和超量请求 | 旧主站 Cookie 在 HTTPS 上失效，首次访问须重新登录。HTTP 开发保持旧名，OpenAPI 列出两种环境。业务角色与学校授权不变 |
| 资源和浏览器 | 资源域以可信父页面列表和一次性 MessageChannel 启动 Python Worker。HTML 作业经 SDK 精确定位父 Origin 后转移端口。失效时清理本地身份与草稿 | 生产和 Pages 构建校验两种上游 WASM 摘要及内存描述符并限制上限。刷新已打开的历史作业，使用服务端提供的 SDK |
| 服务器判题 | 校验原始 WASM 后在内存编译，私有管道传递到隔离进程，逐例新建 Store。保留每例 epoch、批次超时、CPU、文件描述符和容器配额 | 默认每例 2 秒、线性内存 64 MiB、每输出流 64 KiB。无判题运行时转入不可用或人工复核，无原生执行后备路径 |
| 运维与数据 | TOTP 密钥移出可写 SQLite，在事务内重新加密历史因子，旧挑战失效。限制上传归档、工作簿和恢复清单。PG 工具只继承必要环境。AI 校验实际对端地址 | 恢复时保留运维密钥与数据库配对。数据库加密卷、备份密钥及校方删除政策参照[加固指南](HARDENING.md) |
| 备份 | Rust backup-copy 与服务端使用相同信封。随机 32 字节盐，头部含格式和原文长度，用 HMAC-SHA256 派生独立每档密钥。AES-256-GCM 按 1 MiB 块认证，头部为关联数据，计数器为 nonce | 发布前校验长度、尾部、标签与文件权限，拒绝覆盖已有输出。保留内部 v1 ZIP、旧实例导入及升级回退语义 |
| 部署与日志 | Caddy 收紧挂载和能力，过滤请求 URI、头和来源地址，清除外来运维许可头。Flask 未处理错误只记录静态端点、请求编号和异常类型 | Compose 只读服务不支持内联 configs 写入，改用按内容摘要命名的私有文件挂载。历史文件可供重启和回退，内容被改动时拒绝使用 |
| 供应链 | GitHub Actions 固定完整提交，外部工具核对哈希，新增扫描、SBOM、历史摘要复扫及发布前复核 | 保留完整报告与严格门禁，不设置静默忽略文件。参阅[安全总览](README.md) |

限流窗口为 15 分钟。BANIRA_LOGIN_ATTEMPTS、BANIRA_LOGIN_ACCOUNT_ATTEMPTS、BANIRA_LOGIN_IP_ATTEMPTS、BANIRA_REAUTH_ATTEMPTS 默认分别为 8、40、300 和 20。参数范围 1 至 10000。部署前根据共享出口峰值验证，保持代理跳数与可信边界一致。并发验证先占配额，成功后只退回本次原窗口的预留量，不能清空同一来源其他失败记录。
