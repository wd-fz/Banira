# Banira Operations 实施与发行验收

基线为 `main` 的 `0edc267`，包含网络接入 PR #38～#43。阶段 PR 从 P0 起逐层以先前阶段分支为基线。使用发行工作流的候选产物审查，正式版本号及发布由维护者决定。

| 阶段 | 交付与审查 |
| --- | --- |
| P0 | 威胁模型、验收基线、105 个业务 API 与 23 个工作区页面的登记、独立代理契约。[PR #44](https://github.com/wd-fz/Banira/pull/44) |
| P1 | Rust 启停、独立账号和会话、Argon2id、TOTP 与 WebAuthn。[PR #45](https://github.com/wd-fz/Banira/pull/45) |
| P2 | 隔离的 Vue 3 运维站、HTTPS、真实宿主遥测、可恢复的诊断界面。[PR #46](https://github.com/wd-fz/Banira/pull/46) |
| P3 | 独立队列、类型化宿主请求、持久状态及宿主审批。[PR #47](https://github.com/wd-fz/Banira/pull/47) |
| P4 | 复用教师和管理员工作区、实际身份归属、备份恢复与受限高级维护。[PR #48](https://github.com/wd-fz/Banira/pull/48) |
| P5 | 历史回退、独立安全名册与审计恢复、候选制品离线验收。[PR #49](https://github.com/wd-fz/Banira/pull/49) |

## 功能覆盖

| 角色与工作区 | 已连接的能力 | 验收入口 |
| --- | --- | --- |
| Owner · 教学 | 教师工作台、班级与学生、导入和导出、作业模板和草稿、题库、AI、发布和补发、批改、学情、实时课堂与投影 | 用 [能力登记表](../backend/banira/operations_capabilities.json) 和 [业务测试](../backend/tests/test_ops_business.py) 逐项核对。浏览器实际打开代管班级与系统页面 |
| Owner · 系统 | 用户和教师管理、系统设置、后台任务、审计、备份与更新 | 共用业务组件、服务和约束，敏感动作触发新鲜运维认证 |
| Viewer · 高级运维 | 当前版本与健康度、宿主指标、数据库、任务、网络、证书、脱敏日志及运维安全事件 | 宿主代理快照、实际 HTTPS 端到端验收 |
| Operator 与 Owner · 高级运维 | 固定诊断、服务重启、数据库检查、限定任务重试、备份创建和检查、独立恢复演练、备份清理和正式恢复、候选更新与证书轮换 | 独立 Rust 协议，精确参数校验，宿主审批及教学维护窗口 |
| 宿主维护者 | 启停、账号角色与密码、MFA 恢复、会话撤销、审批、加密安全名册、审计导出与留存 | Rust CLI、无交互发布构建与 TTY 生命周期验收 |

## 发行矩阵

| 检查项 | 验收方法 |
| --- | --- |
| AMD64、ARM64 × SQLite、PostgreSQL 18 | 原生发行二进制和同提交应用镜像的四个 `offline-candidate` 作业，验收 v0.4.0 安装、教学数据、候选更新及回退 |
| 运维启停、独立认证与宿主审批 | 从四个实际离线候选启动 Gunicorn 和 Ops 站点，检查容器挂载与监听、可信 HTTPS、真实 TOTP、Owner 代管、真实遥测、审批后备份和历史回退 |
| 中断恢复 | 现有历史和离线作业在停写及迁移阶段注入失败，验证恢复到安全状态、数据指纹和 HTTPS 信任链 |
| 应用权限与安全隔离 | 单元与集成测试核对独立会话、限速、CSRF、MFA、访问能力和跨教师归属。浏览器测试覆盖首次登录、刷新、请求恢复和业务导航 |
| 自定义端口、HTTPS-only、外部 Nginx/Caddy | 在外部代理候选上启用 Ops，切换 Nginx 到 Caddy 时同时验证教学、资源 Origin 和独立管理站 |
| DNS-01 四供应商及续期 | 固定四供应商协议测试、Pebble 的 Caddy 签发与续期集成。真实供应商的鉴权仍依赖各校账户和 DNS 配置 |
| 四套 UI、PWA、HTML SDK 和资源隔离 | 原教学站回归浏览器作业、独立资源 Origin 与授权管理页嵌入测试 |
| 发行供应链 | 应用、运维站、原生 CLI 与 DNS 插件沿用候选摘要、SBOM、漏洞检查及发布证明 |

各矩阵的验收结果以阶段 PR 的 GitHub Checks 为准。所有矩阵通过后，再由维护者决定正式版本。可将此报告与 GitHub Checks 一起用于发行审查。
