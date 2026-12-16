# 安全回归测试报告

> 以下记录保留当时的测试范围、制品与结果。当前版本和后续开发仅支持 [SQLite](../sqlite-only.md)，旧版矩阵不再作为开发或部署要求。

2026-12-12。基线 a62c74a，检查点 a0f4bad。测试在隔离的本地临时数据库、Docker 和 GitHub 临时 runner 上使用虚构样本。以下记录具体实测版本，后续推送以 [PR 50 各检查](https://github.com/wd-fz/Banira/pull/50/checks)和 PR 说明为准。审批与真实发布不在本次操作范围。

| 检查 | 已取得的证据 |
| --- | --- |
| 后端 | 初始 SQLite 81 项通过。最终本地 SQLite 3.55.0 配合 Python 3.13 和 PostgreSQL 18.7 独立运行各 95 项通过，包含 120 并发样本、权限及判题回归。前者有 55 条 PurePath.is_reserved 弃用警告。[业务 CI](https://github.com/wd-fz/Banira/actions/runs/48921222456) 的非 root PostgreSQL 18 Alpine 另行验证。未将静态链接 SQLite 3.53.1 的开发 Python 计作新版本 |
| 前端与 SDK | 主套件 35 项通过，另有 6 项按环境分组。[独立 Operations](https://github.com/wd-fz/Banira/actions/runs/48921222463) 1 项及[候选外部 HTTPS](https://github.com/wd-fz/Banira/actions/runs/48921222440/job/150461801131) 5 项通过。覆盖四套 UI、离线、真实 Python Worker、通知、消息通道、资源隔离和 PWA。类型检查、lint、生产、Pages、运维包、SDK 构建与 SDK 单测通过 |
| 宿主及部署 | cargo fmt、Clippy 拒绝警告、16 项 Rust 测试通过，含私有配置改动与权限异常。Go 1.27.5 模块校验、只读测试与编译成功，模块无独立 Go 测试文件，另见[四家 DNS 集成](https://github.com/wd-fz/Banira/actions/runs/48921222414)。部署单测 17 项，门禁和统计 3 项通过 |
| 构建与隔离 | [候选工作流](https://github.com/wd-fz/Banira/actions/runs/48921222440) 中六个原生构建和镜像冒烟通过，分别验证两个架构。ZAP 在内部网络对首页、健康和 CSRF 三个只读请求执行被动检查。未覆盖全部 API，未使用生产云凭据及公网签发 |
| 依赖及凭据 | [Security](https://github.com/wd-fz/Banira/actions/runs/48921222418) 检查点通过，含 CodeQL 五类、Semgrep、Bandit 和锁文件检查。Gitleaks 本地检查点扫描 140 个非合并提交、源码及构建目录，未报告命中。六个候选镜像 Trivy 机密检查未报告命中。历史测试库的示例密钥特征另计。SBOM 及原始分级见[审计](AUDIT.md) |
| 发布保护 | 实际六份整改镜像在严格模式退出码为 1，194 条高危记录阻断。另按 v0.3.0 和 v0.4.0 发布清单复扫共 8 个历史摘要，均触发阻断。更早两个版本缺少此类清单。已验证阻断逻辑，首次正式定时执行、分支规则和真实生产配置未验证 |

## 失败和复测

- 早期 CI 的 Ruff 导入顺序、Go CodeQL 构建模式、Caddy 无法读取历史私有配置均已调整并复验。本地一次 Konsta 动画超时，另一次构建占满磁盘导致离线标签页测试失败。释放本次构建缓存后按原断言通过。
- 1ab544e 在四个离线候选升级组合出现重启失败。用隔离最小 Compose 服务确认只读容器拒绝内联配置。改用按摘要命名的私有文件挂载后，同一服务成功启动。Rust 对文件改写及符号链接的拒绝测试通过。[a0f4bad 候选矩阵](https://github.com/wd-fz/Banira/actions/runs/48921222440) 的四组断网入口和四组离线升级均复验通过，包括 v0.4.0、双架构、双数据库、维护及迁移中断、运维启停、Rust 与容器双向解密、回退后教学数据比对。
- [部署矩阵](https://github.com/wd-fz/Banira/actions/runs/48921222421) 曾在下载历史镜像和历史安装启动时失败，另一个入口用例将新版 Cookie 名用于原版 v0.4.0。修订后只在已核验的历史镜像断言旧名，当前候选要求唯一的 __Host- 会话名、独立域、安全属性和 HTTPS 响应头。实际反向代理至本地带 Server 头的测试服务后，Caddy 只返回一条一年期 HSTS 且未返回 Server。历史启动、离线恢复及修改后的浏览器检查按最新提交分别跟踪。

## 复现

先按仓库 README 装好并校验判题运行时。运行 `python3 -m unittest discover -s scripts/security` 和 `PYTHONPATH=deploy:backend python3 -m unittest discover -s deploy/tests`。仅为隔离可销毁库设置 BANIRA_TEST_DATABASE_URL，后端测试会重建 public schema。按 CI 固定版本运行 Rust、Go、Playwright 及容器矩阵，保留失败轮次。参阅[补充复测](SUPPLEMENTAL_TEST_REPORT.md)。
