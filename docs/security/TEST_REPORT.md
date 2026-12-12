# 安全回归测试报告

记录日期 2026-12-12。隔离本地临时数据库、Docker 和 GitHub 临时 runner 仅使用虚构样本。下表注明实测检查点。推送后以 [PR 50 最新检查](https://github.com/wd-fz/Banira/pull/50/checks) 为准，待复验的检查不计入通过。

| 检查 | 已取得的证据 |
| --- | --- |
| 后端 | 初始 SQLite 81 项通过。增加测试后在 PostgreSQL 18.7 Alpine 非 root 容器完成 92 项，SQLite 3.55.0 配合系统 Python 3.13 完成 93 项。后续补充限流和 Cookie 回归，6 项针对性测试通过，随后 SQLite 3.55.0 全量 95 项通过。Python 3.13 存在 PurePath.is_reserved 弃用警告。未将静态链接 SQLite 3.53.1 的开发 Python 误计为新版本 |
| 前端与 SDK | 四界面、离线、真实 Python Worker 和通知等上一检查点 35 项通过，6 个条件用例由独立环境运行。Operations 单独 1 项通过。前端类型检查、lint、生产、Pages、运维包与 SDK 构建、SDK 测试通过。新消息桥和 SW 的全量结果见本 PR 记录 |
| 宿主机及部署 | cargo fmt、Clippy 拒绝警告、16 项 Rust 测试通过，含配置改动与权限异常。Go 1.27.5 模块校验、只读测试与编译通过，无单独 Go 测试文件时由真实 Caddy 集成补充。部署单测 17 项，门禁和统计 3 项通过 |
| 网络和升级 | [部署矩阵](https://github.com/wd-fz/Banira/actions/runs/48919010435)、[DNS](https://github.com/wd-fz/Banira/actions/runs/48919010484)、[运维](https://github.com/wd-fz/Banira/actions/runs/48919010455)、[业务 CI](https://github.com/wd-fz/Banira/actions/runs/48919010459) 分开验收。真实供应商生产凭据和公网签发未使用 |
| 构建与隔离 | [候选工作流](https://github.com/wd-fz/Banira/actions/runs/48919010556) 中六个原生候选构建和镜像冒烟通过。ZAP 仅在内部网络对首页、健康和 CSRF 三个只读请求执行被动检查。运行成功不等于覆盖全部 API |
| 依赖及凭据 | [Security](https://github.com/wd-fz/Banira/actions/runs/48919010451) 检查点通过，含 CodeQL 五语言、Semgrep、Bandit 和锁文件检查。Gitleaks 本地检查点扫描 138 个非合并提交、源码及构建目录，未报告命中。镜像 Trivy 机密检查未报告命中。SBOM 与原始分级见[审计](AUDIT.md) |
| 发布保护 | 对实际六份整改镜像执行严格模式得到退出码 1，194 条高危记录触发阻断。该验证符合门禁预期。未进行真实打标、发布、部署、合并或私自审批 |

## 失败和复测

早期 CI 的 Ruff 导入顺序、Go CodeQL 不支持无构建模式、Caddy 无法读取历史私有配置均已调整并复验。部分历史下载返回访问拒绝，个别 runner 端口冲突。本地一次 Konsta 动画测试超时，另一次 Docker 构建占满磁盘导致离线标签页测试失败。释放本次构建缓存后原断言复跑通过，未放宽超时和授权要求。

1ab544e 在四个离线候选升级组合均出现重启失败。使用隔离最小 Compose 服务确认只读容器拒绝内联配置。改为文件形式后本地同一容器成功启动，Rust 拒绝改写及符号链接测试通过。完整 v0.4.0 迁移、中断恢复、Rust 与容器双向解密、外部入口及回退以修复后检查为准。历史定时复扫的首次正式调度、仓库规则和生产配置未验证。

复现从仓库 README 的运行时安装开始。运行 `python3 -m unittest discover -s scripts/security`、`PYTHONPATH=deploy:backend python3 -m unittest discover -s deploy/tests`。仅为隔离可销毁库设置 BANIRA_TEST_DATABASE_URL，测试会重建 public schema。按 CI 固定版本运行 Rust、Go、Playwright 及容器矩阵，保留失败轮次。参阅[补充复测](SUPPLEMENTAL_TEST_REPORT.md)。
