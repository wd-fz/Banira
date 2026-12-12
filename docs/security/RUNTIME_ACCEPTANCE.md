# P2 · v0.5.0 候选验证和发行边界

P2 依赖 [P1](RUNTIME_IMAGE.md)、[P0](RUNTIME_REVIEW.md) 和包含 #51 的 #50。PR 工作流使用 v0.5.0-ci 加运行序号测试版本解析，不创建标签、Release 或远程镜像。维护者最终合入的主线须重跑，不能将 PR 合成提交的摘要用于不同源码树。

## 可复现的受控对照

修改 `scripts/security/benchmark.json` 的 PR 触发四组配对。仅允许提交历史内的祖先配方，构建前分别检查 Dockerfile 和专用 ignore 的 SHA-256。初次指向 P0 的 5702846。参照镜像只用于对照，不被离线测试或发布选中。

1. 每格在同一原生 runner 从同一份已校验源码包先构建候选，再用原版配方作参照。独立构建器和容器卷，同一版本、架构、Caddy、数据库及合成数据。网络、缓存和调度次序仍可能影响耗时。镜像展开量和依赖数比一次构建时间更稳定。
2. 容器启动、WASI、加密备份和指纹验证见 [P0 说明](RUNTIME_REVIEW.md)。每份 review-* 和 reference-* 包包含独立原报、SPDX、配置和计量。配对要求 Trivy 版本与数据库相同。百分比为候选相对参照的变化，只有吞吐量越高越好。
3. candidate-evidence 重新核对六组原报，按软件包记录和公告编号分别汇总，输出 runtime-review-summary。严格规则的阻断数按原始记录计算。缺少平台、摘要不同、证据不全、恢复指纹不符或样本数量不足时失败。独立的 Security 工作流继续清点普通 Caddy 和合成测试 PostgreSQL，不混入这六份报告。
4. PR 的汇总使用现行严格策略计算阻断项，保留既有 PR 门禁。工作流手动演练及正式路径执行 `python3 scripts/security/gate.py --release --image audit/review-*/*vulnerabilities.json`。按标签发行还要重验镜像归档、普通代理、源码与全部依赖门禁。没有审批或凭据授权入口。原报有严重或高危即阻断，证据检查通过不表示获准发行。

## 组合矩阵和证据

| 范围 | 工作流和通过条件 |
| --- | --- |
| 教学与身份 | Banira CI 双库全量后端及 Playwright，覆盖 #51、四 UI、HWF 两代、SDK、浏览器和服务端隔离、真实 PWA 更新与断网恢复。Operations 单独检查 Owner 能力超集、MFA、真实代管身份和业务审计 |
| 原生平台 | Publish Banira release 的 candidate、offline-candidate、ingress-offline 双架构与双库，验证提交分值、数据指纹、维护代理、恢复和回退。断网升级后核对运行中 app、worker、resources 的架构、提交、层、只读根、cap_drop、no-new-privileges |
| 接入 | Deployment experience、DNS ingress 与 ingress-external 检查历史实例、自定义地址和端口、HTTPS-only、内网 CA、外部代理、四 DNS 模拟接口与 Pebble 签发续期。此项不代表真实 DNS 账号或学校网络已验收 |
| 风险 | Security 的五种 CodeQL 语言、Bandit、Semgrep、历史及制品凭据、依赖和上游报告，另有 ZAP、许可与原生静态链接。未评级项目保持待评估 |
| 来源 | 经授权发行才会推送。先验证暂存平台配置与已测配置，再核对索引各平台摘要。正式来源证明覆盖程序、清单、原生摘要报告、验证结果、SPDX 与原报。保留既有清单和离线格式 |

截至 2026-12-12 的前置检查，#50 组合提交 77ecd94 的 SQLite 与 PostgreSQL 18 各 107 项通过，浏览器主套件 55 项通过，另 6 项按环境分组。来源校验审查讨论已自动解决。ARM64 历史安装首次因 443 端口被占用而失败。P1 首次真实启动检出的 HWF v2 漏项已补齐。P2 本地 14 项安全工具测试及 Actionlint 通过。各 PR 的实际运行链接、原始失败、复测和计量在对应 PR 报告中追加，不用这些前置结果推断最终验收。

## 交给维护者核实

- 仓库 API 报告 main 未受保护，私密漏洞报告关闭。由管理员核实组织规则集，启用私密报告、独立审查、必要检查和发行环境审批，限制写令牌。PR 作业不得获得包写入或正式签发权限。
- 正式发行前复核 [待审事项与到期日](VULNERABILITIES.md)，尤其 Debian、标准 Caddy、SQLite 版本识别、WASI 维护和 CI 数据库。没有有效例外。跟踪每周一、周四的历史镜像复扫与依赖更新，补丁、制品或暴露条件改变立即重审。
- 只在维护者授权的目标网络复核真实 DNS、公开 CA、校内信任链和备份密钥托管。此次未发布新制品，发布后另行登记标签、索引、平台摘要、正式签名、保留期和复查负责人。

P1 的 ELF 复核进一步发现官方 slim 层原有的无效 Tk 扩展。P2 同步该调整并保留原版 P0 参照配方。四格的正式候选均需重新通过全部扩展的动态依赖检查，不能复用前一提交的测试结果。
