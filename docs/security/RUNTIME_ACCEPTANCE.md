# P2 · v0.5.0 候选验证和发行边界

> 以下记录保留当时的测试范围、制品与结果。当前版本和后续开发仅支持 [SQLite](../sqlite-only.md)，旧版矩阵不再作为开发或部署要求。

P2 依赖 [P1](RUNTIME_IMAGE.md)、[P0](RUNTIME_REVIEW.md) 和包含 #51 的 #50。PR 工作流使用 v0.5.0-ci 加运行序号测试版本解析，不创建标签、Release 或远程镜像。维护者最终合入的主线须重跑，不能将 PR 合成提交的摘要用于不同源码树。

## 依赖更新后的复验

[原主线复扫](https://github.com/wd-fz/Banira/actions/runs/48952037680/job/150577416790) 的 194 条高危记录触发了正式规则。随后合并 14 项依赖更新的候选树改用 Alpine 服务镜像。 [#70 的汇总报告](https://github.com/wd-fz/Banira/actions/runs/48957417859/job/150584778805) 对应 PR 合成提交 `5fb52c1`，四个业务镜像和两个 DNS 代理镜像各等级记录均为 0，豁免数为 0。这只描述该次数据库及其覆盖范围。标准代理独立验证，最终发布以标签工作流重新生成的证据为准。

| 原生平台 | 压缩层合计 MiB | 系统包 | Python 包 | WASI 每秒用例 | 恢复中位数（秒） |
| --- | ---: | ---: | ---: | ---: | ---: |
| base-amd64 | 73.7 | 30 | 41 | 3.12 | 4.05 |
| base-arm64 | 72.4 | 30 | 41 | 3.61 | 3.64 |
| pg18-amd64 | 81.4 | 35 | 43 | 3.40 | 4.81 |
| pg18-arm64 | 80.0 | 35 | 43 | 3.71 | 4.26 |

以上数据来自独立运行机的合成班级，恢复后逐次核对业务指纹。下方 P2 记录保留切换前的受控对照，两个批次的耗时不能直接用来推断性能变化。学生判题运行时、历史备份保护和私有环境验收仍见[风险登记](VULNERABILITIES.md)。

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
- 只在维护者授权的目标网络复核真实 DNS、公开 CA、校内信任链和备份密钥托管。P2 对照阶段未发布新制品，发布后另行登记标签、索引、平台摘要、正式签名、保留期和复查负责人。

P1 的 ELF 复核进一步发现官方 slim 层原有的无效 Tk 扩展。P2 同步该调整并保留原版 P0 参照配方。四格的正式候选均需重新通过全部扩展的动态依赖检查，不能复用前一提交的测试结果。

## 标准代理复核与前端兼容性

- [双架构标准代理构建](https://github.com/wd-fz/Banira/actions/runs/48984166228) 从主线提交 `8bc27b7` 发布，两个平台的严格扫描均通过。按当时 `deploy/compose.yaml` 中的索引摘要取回原始 OCI 索引，核验 GitHub 签发的来源证明、签发工作流 `standard-proxy.yml`、主线引用与完整提交。用离线打包器的 Rust 代码分别获取 AMD64 与 ARM64 的清单、配置及镜像层，确认索引完全一致。
- [依赖组 #72](https://github.com/wd-fz/Banira/pull/72) 原本同时升级两套工具链。Vue 的类型检查与 ESLint 目前共同支持 TypeScript 6.0.3，独立 SDK 已采用 7.0.2。前端升级到 7 之前须复查 vue-tsc、Volar 和 typescript-eslint 的兼容范围。主站与演示使用 Vite 8 默认压缩器，Operations 单独启用 Tailwind 编译。
- 真实进程复测覆盖任务队列可读性与心跳，缺失、过期或超前的心跳都会使容器健康检查失败。原有 `worker status` 仍可用于排查队列。Python 3.13 后端 109 项测试通过，3.12 复测路径与心跳兼容性。Rust 18 项及安全工具 14 项通过。

## 2026-12-18 标准代理更新

- 旧代理的两个架构各有 3 条高危记录。原有 Alpine 3.24 软件源在 ARM64 上仍提供旧软件包，[首次重建与重试](https://github.com/wd-fz/Banira/actions/runs/50206055418)均被发行检查阻止。
- [构建修复 #97](https://github.com/wd-fz/Banira/pull/97) 将运行环境切换到 Alpine 3.25。Caddy 仍按项目的 Go 依赖锁编译，版本为 2.11.9。标准代理在只读根文件系统上启动，使用校内 CA 完成 HTTPS 验证。标准和 DNS 两种构建均通过双架构检查。
- [主线构建与发布](https://github.com/wd-fz/Banira/actions/runs/50207880472) 对应提交 `61bf0ea52e554e15175b3e7ee32c44dea46c0f22e4d7c4714d5522d2b37180e6`。已验证索引及两份子清单的 SHA-256、平台和配置摘要，与扫描记录一致。GitHub 来源证明匹配本仓库的 `standard-proxy.yml`、主线引用和该提交。
- 发行扫描中两个架构均为 0 严重、0 高危。AMD64 无中危记录，ARM64 有 3 条中危记录，继续跟进稳定源更新。未设置扫描例外。原有部署及已下载的离线包不会自动切换镜像。

该次构建的镜像为 `ghcr.io/wd-fz/banira:proxy-50207880472-1@sha256:0657a8874c835e3f226095d7da7b4ce36188f0546fad9d42abc9a26062ec7e77`。

### 发布前复扫与补丁构建

漏洞库更新后，v0.10.0 在 ARM64 上复扫发现 3 条高危记录，发行流程中止。应用与两种代理现在优先使用 Alpine 3.25 的签名稳定包。若稳定源的 BusyBox 低于 1.38.0-r13，构建阶段从固定 SHA-256 的 Alpine aports 归档提取官方配方，由 abuild 校验并编译上游源码和补丁。临时签名仅用于本次构建的三个软件包，运行镜像不保留构建密钥。完整配方和校验值见 [busybox.sh](../../deploy/caddy-dns/busybox.sh)。

[主线重新发布的代理](https://github.com/wd-fz/Banira/actions/runs/50242678428) 来自提交 `1981feb38d4bc03524210810b7631a4f0a7a404692222e45ebbbe238858e8841`。已核验来源证明、签发工作流、两个平台及子清单摘要。两种架构的本次扫描均无严重、高危、中危或低危记录。Compose 使用 `ghcr.io/wd-fz/banira:proxy-50242678428-1@sha256:9eab9bd918cb976aebb588f29f53793035c585d2e2b691a7f4bcf3cff096ee3b`。
