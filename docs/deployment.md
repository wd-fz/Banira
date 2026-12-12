# 部署与运维

按步骤操作的 Docker Compose 和 systemd 部署教程见 [deploy/README.md](../deploy/README.md)。本文说明其中各项设置的原因。

新装 Compose 实例可用正式发布的 GHCR 镜像。历史安装先通过 `banira adopt --dry-run` 核对项目、卷、证书和数据库，再接管并选择维护窗口。所有业务容器统一使用同一应用版本。出现未知 schema 时，保持维护状态并从经过验证的备份在独立卷或空库试恢复。 [发布与恢复](../deploy/README.md#更新和恢复)

## HTTPS 接入与实例迁移

主站和资源站使用不同 DNS 主机名。非默认 HTTPS 端口是 Origin 的一部分，客户端 Cookie、CSRF、CSP、PWA 和 SDK 都按对应的公开 URL 工作。切换 Origin 前安排维护窗口并同步草稿，完成后验证新地址、证书以及两站权限。主机防火墙按学校网段实施访问控制。 [接入配置契约](network-ingress-contract.md) · [管理式与外部接入指南](../deploy/README.md#网络接入)

## 构建与迁移

正式发布包含 `frontend/dist`、`sdk/dist` 和判分沙箱。从源码部署时，安装依赖后运行 `npm --prefix frontend run build` 和 `npm --prefix sdk run build`。主站直接提供 Vue 构建产物。

将 `BANIRA_ENV` 设为 `production`。分别生成两个随机密钥，配置 HTTPS 的 `BANIRA_APP_ORIGIN` 和 `BANIRA_RESOURCE_ORIGIN`。密钥、账户、上传目录和数据库属于部署环境。Compose 在启动 Gunicorn 前运行 `scripts/manage.py db upgrade`。systemd 部署在启动前手动运行迁移。首次迁移和后续迁移均由单个进程执行。

运行 `scripts/manage.py python install` 可验证发布包中的判分沙箱，或在源码部署时下载并校验固定版本的 WebAssembly 版 CPython 3.12。学生程序在 WASI 沙箱中没有宿主文件和网络访问。单用例的时间、内存和输出分别受 `BANIRA_PYTHON_TIMEOUT`（默认 2 秒）、`BANIRA_PYTHON_MEMORY_MB`（默认 64）和 64 KB 限制。补全题沿用同步判分。完整 Python 题先持久接收答卷，再由 worker 启动独立子进程。子进程收到代码、用例输入和运行限额，使用独立工作目录和最小环境。父进程比对期望输出。单份答卷的判分预算由 `BANIRA_JUDGE_SECONDS` 设置（默认 60 秒）。运行时故障重试后转人工复核。

## 启动服务

主站配置完整环境变量。资源进程使用 `BANIRA_ENV`、两个 Origin、`BANIRA_RESOURCE_KEY` 和 `BANIRA_PUBLIC_DIR`。通过独立系统账号将资源端的文件权限限制为只读公开版本目录与 SDK 文件。主站密钥、数据库和头像目录由主站账号访问。

以下命令从 `backend/` 运行。使用服务管理器分别注入各进程的环境配置。

| 工作进程 | Windows 或 Linux | Linux 替代 |
|---|---|---|
| 主站 | `uv run waitress-serve --listen=127.0.0.1:5000 --threads=6 wsgi:app` | `uv run gunicorn --bind 127.0.0.1:5000 --workers 2 --threads 3 wsgi:app` |
| HTML 资源 | `uv run waitress-serve --listen=127.0.0.1:5001 --threads=4 resource_wsgi:app` | `uv run gunicorn --bind 127.0.0.1:5001 --workers 2 --threads 2 resource_wsgi:app` |
| 后台任务 | `uv run python ../scripts/manage.py worker run` | 同左 |

worker 使用主站配置，迁移完成后独立运行。默认每个进程一次执行一项任务，可用 `BANIRA_WORKER_CONCURRENCY` 调整为 1 至 8 项。用 `worker status` 查看各状态的任务数、最早到期时间和最近心跳。Compose 使用 `worker health` 做健康检查，验证队列表可读，且心跳与管理页相同，最多滞后 45 秒、最多超前 5 秒。初始化时允许 20 秒启动期，单次检查最多 12 秒。主站与 worker 共用数据目录。SIGTERM 会结束当前任务后退出。进程中断时，到期的数据库租约会由其他 worker 接管。

Compose 和 systemd 默认以低权限账号运行 worker，其服务进程及子进程共享 2 GiB 内存、两核 CPU 时间配额和 256 个进程或线程名额。Compose 可在 `deploy/.env` 设置 `BANIRA_WORKER_MEMORY`、`BANIRA_WORKER_CPUS` 和 `BANIRA_WORKER_PIDS`。systemd 使用服务 drop-in 调整 `MemoryMax`、`CPUQuota` 和 `TasksMax`。Linux 上的判分子进程还限制宿主 CPU 时间、打开文件数量和核心转储。

通过受信任的 HTTPS 反向代理将两个不同站点的主机名分别路由到这两个进程。优先为资源 Origin 分配独立站点域名，使用学校内部 DNS 和受信任的证书。向进程转发原始的 `Host` 与代理计算的 `X-Forwarded-Proto`。如果仅有一层受信反代，将 `BANIRA_PROXY_HOPS` 设为 `1`，并让反代覆盖来自客户端的相关头。主站会话 Cookie 的作用域为主站主机。资源端的 `/work/` 路由含临时访问能力，反代应避免记录完整路径。为学校的数据保留条款配置日志期限和备份访问权限。

完整 Python 的浏览器试运行从资源站加载 `/python-runner.html`、公开构建资源和 Python WASM。使用自定义代理路径规则时，资源站需要提供 `/assets/`、`/pyodide/` 和 `/python-runner.html`。

## 存储与 WebDAV

将 `BANIRA_DATA_DIR` 放在本地持久磁盘，并把 `BANIRA_DATABASE` 指向本地 SQLite 文件。应用使用 WAL、外键、FULL 同步与 15 秒忙等待。

也可以设置 `BANIRA_DATABASE_URL=postgresql://用户:密码@主机:端口/库名` 改用 PostgreSQL（驱动为 psycopg 3），设置后忽略 `BANIRA_DATABASE`。两种数据库的写入语义相同：交卷、保存草稿、评分等写操作逐个执行，SQLite 用 `BEGIN IMMEDIATE`，PostgreSQL 用事务级 advisory lock，等待上限同为 15 秒，读操作不排队。附件仍保存在 `BANIRA_DATA_DIR`，多台应用服务器需共享该目录。`backup` 与 `restore` 对 PostgreSQL 调用 `pg_dump --format=custom` 和 `pg_restore --clean --single-transaction`，需安装与服务器同一主版本的客户端（版本不一致时直接报错，可用 `BANIRA_PG_BIN` 指定客户端目录）；备份只能恢复到同一种数据库。公开资源写入 `homeworks/public`，头像写入 `avatars`，导入临时文件写入 `staging`。发布或导入期间保留足够的磁盘空间。

可选 WebDAV 由维护者在主站设置固定的 `BANIRA_WEBDAV_URL`、允许主机名 `BANIRA_WEBDAV_HOSTS` 和根目录 `BANIRA_WEBDAV_ROOT`。经批准的私有地址填入 `BANIRA_WEBDAV_IPS`。生产 WebDAV 使用 HTTPS 和证书验证，学校内部 CA 可通过 `BANIRA_WEBDAV_CA` 指定。用户名和密码通过进程配置注入。服务提供 JSON 与 ZIP 导入，教师在页面中选择服务列出的文件。

## 备份、恢复与账号维护

以下命令从仓库根目录运行。将备份 ZIP 存放在访问受控的目录。

```sh
uv run --project backend --env-file .env python scripts/manage.py backup ./school-2026-12.zip
uv run --project backend --env-file .env python scripts/manage.py check-data
```

备份期间，SQLite Backup API（或 PostgreSQL 的 `pg_dump`）创建数据库一致快照。主站的业务写入在快照及附件归档完成后恢复。ZIP 清单记录迁移版本对应的数据库、已登记附件、大小和 SHA-256。

先停止主站、资源进程和 worker，再运行恢复。恢复会验证文件、现行迁移版本和数据完整性，保存恢复前的数据库与附件。启动后可再次执行 `check-data`。

```sh
uv run --project backend --env-file .env python scripts/manage.py restore ./school-2026-12.zip
uv run --project backend --env-file .env python scripts/manage.py check-data
```

升级前用旧版备份。演练时先把 ZIP 恢复到同版本的新数据目录和空库，再运行新版本的 `db upgrade`。检查旧班级、冻结名单、版本哈希、成绩和附件后再切换服务。回退时在独立目标用旧应用恢复升级前的备份，再切换主站与资源站。PostgreSQL 回退请选择新库，SQLite 回退请选择独立的数据目录和数据库文件。

后台 Excel 工作簿保存在业务数据库中，下载限于本人并要求当前密码。生成前检查每张表最多 30,000 行，每份工作簿最多 300,000 个单元格和 8 MiB UTF-8 文本，压缩写入阶段最多保留 8 MiB。私人题库单次最多导出 1,000 题。临时结果 24 小时后不可下载，由 worker 按小时清理。备份使用学校配置的留存期限。

`teacher deactivate` 停用教师，`reset-password` 交互式恢复账号，`add-class-member` 由维护者添加现有学生，`prune-audit` 清理超期操作日志与过期会话。学校场地的硬件、备份保管和内部证书需由维护者根据实际环境配置。

用 `scripts/manage.py admin create 管理员账号` 创建管理员，按提示输入初始密码。首次登录需修改密码，然后进入管理后台。概况显示发布版本、后台心跳和最近一次备份。备份页面显示文件的 SHA-256 和清理日期。后台备份默认写入数据目录的 `private/backups`，可通过 `BANIRA_MANAGED_BACKUP_DIR` 指定。每次后台备份后清理超过 30 天的旧文件。恢复通过停机后的 CLI 执行。

## 可选 AI 服务

AI 默认关闭。学校完成服务授权和隐私评估后，在主站与 worker 的环境文件中填写 `BANIRA_AI_BASE_URL`（OpenAI 兼容 API 的基础 URL，例如 `https://model.example.test/v1`）、`BANIRA_AI_ALLOWED_HOSTS`（逗号分隔的完整主机名）、`BANIRA_AI_MODEL` 和 `BANIRA_AI_API_KEY`。Compose 使用 `deploy/.env.app`，systemd 使用 `/etc/banira/banira.env`。重启主站与 worker 后，在「管理后台 → 系统设置」启用 AI。对明确受信的校内模型，可配置 `BANIRA_AI_LOCAL=1` 连接该白名单中的私有地址或回环地址。外部服务使用 HTTPS、受信任的证书和公有 IP。

| 环境变量 | 默认值与用途 |
|---|---|
| `BANIRA_AI_DAILY_PER_USER` | 每天每账号 12 次排队请求 |
| `BANIRA_AI_MONTHLY_REQUESTS` | 全校每月 1000 次排队请求 |
| `BANIRA_AI_PENDING_LIMIT` | 全站最多 3 个待处理请求，每账号同时 1 个 |
| `BANIRA_AI_RETENTION_HOURS` | 候选题和聊天保留 24 小时，可设 1 至 168 小时。对话清理只能删除本地副本，服务商和备份按各自保留规则处理 |
| `BANIRA_AI_TIMEOUT_SECONDS` | 每次模型调用默认 20 秒 |
| `BANIRA_AI_MAX_OUTPUT_TOKENS` | 每次调用默认最多 2500 个输出令牌 |

管理员可查看服务状态和本月请求数。教师出题的格式校验失败最多触发一次额外模型调用，限额按用户请求计算。恢复备份会关闭 AI 并撤销其中的待处理请求。启用前使用合成题验证新旧版本，检查服务商的留存与删除规则。

学生入口还要求同一受信主机提供 OpenAI 兼容的 `/moderations`。用 `BANIRA_AI_MODERATION_MODEL` 指定适龄内容审核模型，再由学校审核和签收后设置 `BANIRA_AI_STUDENT_APPROVED=1`。请求和回复分别审核。审核服务异常时，学习助手显示普通解析与练习入口。默认只发送当前输入和少量知识标签，学生可以逐次同意附上本人同一会话最近两轮已完成的问答。

启用前，学校应核对生成和审核两个服务的学生使用条款、处理地区、数据训练用途、留存和删除方式，并记录审批结论及日期。使用合成内容验证以下场景。

- 中文与英文的正常概念问题、代码学习和连续追问。检查默认请求只含本轮，勾选后附带的历史符合长度和范围。
- 合成联系方式、姓名标签、证件格式和凭据。检查本地拦截后两个服务都收不到这些输入。
- 审核标记的适龄风险示例，以及审核超时或返回格式异常。检查提示回到普通学习资源，审核未通过的回复无法显示。
- 使用尚未公开的试题、其他账号和考试用例标记。检查出域载荷中没有这些信息，关闭、过期和删除按部署策略执行。

## 运行镜像验证

候选身份、双架构与数据库配对、离线升级后的实际运行层核验及正式发行条件见[安全验收](security/RUNTIME_ACCEPTANCE.md)。归档、镜像和代理的摘要必须与该次发行证明匹配。
