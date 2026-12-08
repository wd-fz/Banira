# 部署体验实施与验收

## P0 · v0.3.0 兼容基线

以正式发布的 `v0.3.0` 清单、归档与 GHCR 镜像为基线。CI 每次创建独立 SQLite 和 PG18 实例，开启内部 CA，从历史 CLI 读取真实状态、目录、权限与卷，生成备份并比较原业务数据指纹。合成数据包含 2 个账号、冻结名单、版本、答案、成绩、附件、定时作业和待审批更新申请。原 `v0.2.0` 接管、迁移与故障恢复保留在生命周期验收中。 [v0.3.0 发行](https://github.com/wd-fz/Banira/releases/tag/v0.3.0)

`deploy/rust/tests/fixtures` 记录 v1 清单、CLI 命令和退出码，以及交易记录、状态和审批所依赖的字段。宿主机进程统一用 `/tmp/banira-compose-项目名.lock` 的非阻塞 flock；JSON 原子替换并同步目录。维护前预检与核对课堂，迁移开始后未知 schema 保持停写，备份恢复使用独立数据卷或 PG 空库。

`bash scripts/verify_experience_baseline.sh sqlite` 与 `postgresql` 是历史合约验收入口。Rust 起步包含严格清单校验、SemVer、摘要与受限归档解析。使用 `cargo +1.93.0 test --locked --manifest-path deploy/rust/Cargo.toml` 校验契约。

## P1 · Rust 宿主机基础命令

Rust 直接管理 Compose 安装、历史接管、运行状态、诊断、下载检查、校验备份、保留策略、脱敏日志、服务重启和交互建管理员。测试在同一个真实 `v0.3.0` 实例比较 Python / Rust 状态字段和备份清单，保留原有退出码及项目锁。Docker 维护命令仅在业务容器内执行 Python。

源码验证可执行 `cargo +1.93.0 build --locked --manifest-path deploy/rust/Cargo.toml`，再用构建的 `banira` 调用只读命令或在临时实例验证。更新事务、代理和旧 CLI 切换进入 P2。
