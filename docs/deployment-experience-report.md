# 部署体验实施与验收

> 以下记录保留当时的测试范围、制品与结果。当前版本和后续开发仅支持 [SQLite](sqlite-only.md)，旧版矩阵不再作为开发或部署要求。

## P0 · v0.3.0 兼容基线

以正式发布的 `v0.3.0` 清单、归档与 GHCR 镜像为基线。CI 每次创建独立 SQLite 和 PG18 实例，开启内部 CA，从历史 CLI 读取真实状态、目录、权限与卷，生成备份并比较原业务数据指纹。合成数据包含 2 个账号、冻结名单、版本、答案、成绩、附件、定时作业和待审批更新申请。原 `v0.2.0` 接管、迁移与故障恢复保留在生命周期验收中。 [v0.3.0 发行](https://github.com/wd-fz/Banira/releases/tag/v0.3.0)

`deploy/rust/tests/fixtures` 记录 v1 清单、CLI 命令和退出码，以及交易记录、状态和审批所依赖的字段。宿主机进程统一用 `/tmp/banira-compose-项目名.lock` 的非阻塞 flock；JSON 原子替换并同步目录。维护前预检与核对课堂，迁移开始后未知 schema 保持停写，备份恢复使用独立数据卷或 PG 空库。

`bash scripts/verify_experience_baseline.sh sqlite` 与 `postgresql` 是历史合约验收入口。Rust 起步包含严格清单校验、SemVer、摘要与受限归档解析。使用 `cargo +1.93.0 test --locked --manifest-path deploy/rust/Cargo.toml` 校验契约。

## P1 · Rust 宿主机基础命令

Rust 直接管理 Compose 安装、历史接管、运行状态、诊断、下载检查、校验备份、保留策略、脱敏日志、服务重启和交互建管理员。测试在同一个真实 `v0.3.0` 实例比较 Python / Rust 状态字段和备份清单，保留原有退出码及项目锁。Docker 维护命令仅在业务容器内执行 Python。

源码验证可执行 `cargo +1.93.0 build --locked --manifest-path deploy/rust/Cargo.toml`，再用构建的 `banira` 调用只读命令或在临时实例验证。更新事务、代理和旧 CLI 切换进入 P2。

P0 与 P1 的历史 SQLite、PG18 实例和 Rust 检查均已通过。 [P0 CI](https://github.com/wd-fz/Banira/actions/runs/48085697928) · [P1 CI](https://github.com/wd-fz/Banira/actions/runs/48086337304)

## P2 · 安全事务、代理与 CLI 迁移

Rust 使用已有事务字段与锁。旧实例能继续读写既有备份记录、SQLite/PG18 恢复点和代理账本。自动更新仍在切换前检查维护窗口和实际教学活动，未知数据库修订保留维护状态。编译进 Rust 的固定数据库检查程序只在容器内运行。

在旧实例执行独立 Rust 程序的 `upgrade-cli --yes` 可替换宿主启动器。如已启用代理，将切换同一个 systemd 用户单元并等到新的心跳，保留私有请求账本。可用 `upgrade-cli --restore-previous --yes` 恢复上一套 CLI 和单元。历史兼容 CI 在同一实例往返迁移并比较待审批记录。

## P3 · 校园网络与离线包

代理、额外 CA 和镜像映射仅可由宿主机配置。Release API 及正式清单仍由 GitHub 提供。归档下载使用大小和时间上限、强 ETag、Range 和完整摘要校验。离线包包含归档、CLI、证明、原始 OCI 平台描述和镜像层，以及固定摘要的 Caddy。

导入时按正式索引确认架构、平台清单和所有 OCI 对象。Docker 使用 containerd 镜像存储时保留 OCI 平台清单的原始摘要。传统 Docker 存储使用已验证的镜像配置，并逐层校验解压后的 diff ID。两种存储在加载后都核对镜像身份、架构和根文件系统。CI 使用 Compose 2.40.3，在无默认路由的网络命名空间安装、判分和执行独立回退，覆盖两个架构与两种数据库。 [使用说明](../deploy/README.md#校园网络和完整离线包)

P3 的四格断网矩阵、Rust 检查和历史迁移已通过。 [P3 验收](https://github.com/wd-fz/Banira/actions/runs/48099993201)

## P4 · 双 Origin HTTPS 部署向导

TTY 向导和显式参数共享预检。预览显示两个 HTTPS 入口、当前 DNS 解析、监听端口、数据库、发行来源和备份策略。Caddy 公网模式自动取得 ACME 证书，内网模式使用 Caddy 的持久 CA 卷并导出其公开根证书。学校证书通过 Rustls 验证信任链、双 SAN、有效期与私钥匹配之后才写入配置。

`banira tls renew` 通过同一项目锁切换证书并重新加载 Caddy。更新和回退使用宿主站点层，保留证书挂载和数据卷。已有自定义 Caddy 配置保留在管理员接管的 `site` 模式。HTTP 演示沿用 Pages 的合成数据入口。验收入口为 `bash scripts/verify_experience_tls.sh /path/to/banira`，涵盖内网根证书、提供错误密钥或不完整链时的失败、证书续换和 Pebble ACME。 [校园 HTTPS 操作说明](../deploy/README.md#校园-https-向导)

P4 已通过双 Origin HTTPS、Pebble ACME、历史迁移和四格断网回归。 [P4 验收](https://github.com/wd-fz/Banira/actions/runs/48102821453)

## P5 · 原生发行与验收

发布工作流在 Linux amd64 和 arm64 原生构建并核对 musl 静态链接，运行依赖公告和许可证检查，生成每个架构的 SHA-256 与 SPDX SBOM。ZIP 已升级至受支持版本，验证本地头与中央目录一致性。UTC 时间改用 Jiff，保持事务和代理的时间戳格式。发布归档、Rust CLI 和原版清单由同一个标签对应的正式工作流生成证明。额外的 `cli-manifest.json` v1 记录 `version`、`sourceCommit` 与 `linux.amd64`、`linux.arm64` 的文件名、大小和 SHA-256。

发布候选从同一构建输出的 OCI 平台内容生成离线验收输入。四格矩阵从 v0.3.0 安装并执行 WASI 判分，在维护前后注入 SIGKILL，验证安全重启或独立恢复，再离线升级至候选及回退。分别核对业务快照、CA、运行中的镜像身份和脱机证明，验证篡改清单与磁盘空间不足时安全失败。Rust 运维的测试 PATH 仅含受控 Docker 入口，验证证明时另加入 GitHub CLI。Alpine smoke 验证无 Python 环境可直接执行正式产物。历史 v0.2.0 接管、v0.3.0 CLI/代理迁移及故障恢复继续运行在两个原生架构。 [发布验收工作流](../.github/workflows/release.yml)
