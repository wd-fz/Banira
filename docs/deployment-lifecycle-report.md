# 部署生命周期实施记录

> 以下记录保留当时的测试范围、制品与结果。当前版本和后续开发仅支持 [SQLite](sqlite-only.md)，旧版矩阵不再作为开发或部署要求。

## P0 · 版本契约与历史基线

- 历史基线为 `v0.2.0`，源码 `87d9603`，Alembic `92530ab46fa1`。原部署使用 `banira-server:local`，默认项目为 `banira`，卷为 `banira_data`、`banira_caddy-data`、`banira_caddy-config`。容器内维护命令位于 `/opt/banira/scripts/manage.py`。 [历史发行版](https://github.com/wd-fz/Banira/releases/tag/v0.2.0)
- 发布流水线生成 `release-manifest.json`。归档同时承载部署配置。清单的结构与允许值由 JSON Schema 和宿主机校验器约束。镜像索引字段在进入 P1 后填入。 [Schema](../specifications/release-manifest.schema.json)
- `PYTHONPATH=deploy python3 -m unittest discover -s deploy/tests` 本地通过 4 项清单、SemVer、摘要和归档类型测试。已用校验通过的 `v0.2.0` 归档，在 SQLite 写入并读回 2 个账号、2 个作业版本、1 份冻结名单、答卷、答案、成绩和附件，前后指纹一致。`bash scripts/verify_history.sh` 在 CI 的独立 Compose 项目重复验证。

## P1 · GHCR 镜像与 Compose

- 镜像矩阵在 amd64 与原生 arm64 runner 上分别构建 SQLite 版和 PostgreSQL 18 客户端版。每格使用同一个已校验的 Release 归档，验收 Compose、TLS 双 Origin、隔离、真实作答和 WASI。PG18 格额外用独立空库和临时目录试恢复。
- 正式标签重用测试过的镜像归档，按平台摘要组成 OCI 索引。发布任务检查匿名读取，验证成功后发布清单、归档、SPDX、漏洞扫描和 GitHub 证明。稳定版发布成功后才调整 `latest`。
- 归档内的 `compose.yaml` 保留本地构建入口。镜像部署叠加 `compose.image.yaml`，最终配置移除业务构建指令。Docker Compose 验证使用 2.40.3 及 CI runner 提供的版本。 [操作说明](../deploy/README.md#ghcr-镜像部署)
- 手动试打包四格通过，包含原生 amd64/arm64、PG18 备份和独立库试恢复。正式标签涉及的匿名拉取和 GitHub 证明由正式或预发行流水线验证。 [P1 试打包](https://github.com/wd-fz/Banira/actions/runs/47977283998)

## P2 · 宿主机 CLI

- `deploy/banira` 提供安装、接管、检查更新、状态、自检、备份、脱敏日志和限定服务重启。维护命令使用固定 Compose 项目、明确配置和经过验证的发行版本。
- 历史测试在真实 `v0.2.0` 实例上验证 `adopt --dry-run`、备份、接管及快照一致性。沙箱和 PostgreSQL 客户端检查沿用现有维护逻辑。 [CLI 用法](../deploy/README.md#宿主机维护命令)
- 历史接管、SQLite/PostgreSQL 后端和浏览器回归通过。 [P2 CI](https://github.com/wd-fz/Banira/actions/runs/47979084263)

## P2b · 更新事务与独立恢复

- 更新已接入宿主机事务日志、教学期保护、业务停写、校验备份、单进程迁移以及重连验收。单测验证预检中断、备份失败和未知 schema 的恢复决策。恢复使用全新卷或独立空 PG 库，切换须经显式确认。
- 历史集成任务从正式 `v0.2.0` 归档接管，使用离线候选归档更新，比较数据指纹并演练独立回退。原 CA 和双 Origin 继续受验证。 [更新和恢复](../deploy/README.md#更新和恢复)
- SQLite 真实升级与独立卷回退通过，冻结名单、版本哈希、答卷、成绩、附件和 CA 保持一致。 [P2b CI](https://github.com/wd-fz/Banira/actions/runs/47979580599)

## P3 · 宿主机维护代理

- 可选 systemd 用户服务使用私有请求账本及唯一请求 ID。主站通过有限文件协议投递，代理独立验证官方来源和当前版本，默认等待宿主机确认。审批绑定版本、摘要和维护时间。
- 文件协议测试覆盖符号链接、未知字段、过期请求、版本冲突、并发排程拒绝、重放、摘要绑定、取消修订和公开记录脱敏。代理只对主站挂载请求和只读状态。 [代理安装](../deploy/README.md#宿主机维护代理)
- 14 项 CLI 和协议测试随历史接管、后端及浏览器回归通过。 [P3 CI](https://github.com/wd-fz/Banira/actions/runs/47980173692)

## P4 · Web 系统更新后台

- 管理员 API 复用会话、角色、CSRF、密码复验和审计，持久 outbox 在数据库提交后补送。代理未安装时展示运行版本和 CLI 指引。取消按代理修订处理，页面重连后以代理状态为准。
- 四种界面共用控制器，极简 HTML 使用原生表单元素。Pages 演示只读取虚构状态。更新了 OpenAPI，测试覆盖权限、幂等补送、版本冲突、限速、过期心跳与取消竞态。 [API 合约](../specifications/openapi.json)
- 四套界面的 390px 无溢出、键盘进入和 Pages 无更新请求测试随 CI 通过。 [P4 CI](https://github.com/wd-fz/Banira/actions/runs/47981542354)

## P5 · 端到端验收与发布

| 验收 | 可复现入口 |
| --- | --- |
| 历史归档、两种数据库、受信 TLS、快照和独立回退 | CI 任务 `deployment-history (sqlite/postgresql)` |
| 停机期间代理心跳、主站 API 排程、宿主机审批、离线升级 | SQLite 历史验收中的 `verify_update_bridge.py` |
| 两种架构与 PG18 变体的真实 Compose、双 Origin、隔离和 WASI | Release 的四格 `candidate` 任务 |
| 无凭据的 GHCR 安装 | Release 的 `verify_registry.sh`，安装后检查双 Origin、运行摘要和四服务 |
| 文件校验、故障/中断、互斥、权限、审批、撤销 | `PYTHONPATH=deploy:backend python3 -m unittest discover -s deploy/tests` |
| 四种界面、现有教学流程、合约与后台测试 | `verify` 与 `postgres` CI |

原生 amd64/arm64 的四组候选均已通过真实 Python 提交判分、TLS、Compose 和 PG18 备份恢复。宿主机单测加入真实子进程 SIGKILL、项目互斥及磁盘/下载失败路径。 [原生候选与判分记录](https://github.com/wd-fz/Banira/actions/runs/47982828928)

SQLite 和 PostgreSQL 18 均已从真实 `v0.2.0` 发行归档更新并独立回退，两次恢复校验覆盖数据库、附件、既有答卷及 Caddy 内部 CA。SQLite 流程还证实，主站停止时宿主机代理继续发送心跳，Web 的已提交申请经宿主机批准后完成离线升级。 [历史矩阵与代理验收](https://github.com/wd-fz/Banira/actions/runs/47983246507)

校园部署验收需在学校实际主机检查 DNS、客户机 CA 信任、Docker 注册表或离线缓存可达性、磁盘容量及维护窗口。首次为组织发布 GHCR 时，公开发行前确认关联原仓库且可匿名拉取。发布任务复用已测试的架构产物，并保存 SBOM、扫描报告和 provenance。维护者可从发布资产核对风险及依赖版本。
