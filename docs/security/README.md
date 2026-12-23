# Banira 安全体系

适用于自行托管的教学实例、独立资源域、可选 Operations 和 Rust 宿主机维护工具。评估日为 2026-12-12。当前整改处于验证阶段，尚无正式发行许可。

| 需要做的事 | 入口 |
| --- | --- |
| 了解对象权限、数据流与信任边界 | [威胁模型](THREAT_MODEL.md) |
| 对照扫描范围和证据 | [审计报告](AUDIT.md) · [测试报告](TEST_REPORT.md) · [P0～P4 补充复测](SUPPLEMENTAL_TEST_REPORT.md) |
| 查阅代码和部署调整 | [整改记录](REMEDIATION.md) |
| 处理残余风险、审批与复查 | [风险台账](VULNERABILITIES.md) |
| 部署实例、备份或恢复 | [生产加固](HARDENING.md) · [部署文档](../deployment.md) |
| 处理疑似事件 | [应急响应](INCIDENT_RESPONSE.md) · [私密报告](../../SECURITY.md) |

## 头像上传

头像接口只调用 PNG、JPEG 和 WebP 解码器。文件上限为 3 MiB，宽高均不得超过 4096 像素。服务端将图片等比缩小到 384 × 384 像素以内，重新编码为 WebP 并去掉元数据。原图不会写入头像目录。

2026-12-23 的依赖审计发现 Pillow 13.0.0 受 [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) 影响。头像接口未使用公告涉及的 ImageMath 运算。因当时尚无修复版本，已移除该依赖，改用锁定版本的 pyvips 和 libvips 二进制包，保留完整的依赖扫描。

## 门禁与证据

- [Security](../../.github/workflows/security.yml) 在 PR、发行调用、手动触发及每周一和周四 UTC 03:22 执行。Git 全历史和当前树使用 Gitleaks。pip-audit 覆盖带哈希的 Python 锁，npm audit 覆盖 UI 和 SDK，RustSec 和 govulncheck 检查原生依赖。CodeQL 分析 Python、JS/TS、Go、Rust 与工作流。Bandit 和本地 Semgrep 规则提供补充证据。配置检查保留完整结果。
- [发行流程](../../.github/workflows/release.yml)中的业务镜像和 `dns-candidate` 双架构构建 生成 Syft SPDX SBOM，检查组装产物和最终镜像。动态验证仅在 Docker 内部网络向合成实例发出固定只读请求。ZAP 只公开告警类别和数量。发现疑似凭据即失败，原始命中只留在临时执行器，禁止上传。
- [门禁脚本](../../scripts/security/gate.py) 校验报告格式、操作系统证据和公告字段。PR 对服务和 DNS 镜像中已列修复版本的严重、高危项失败。正式发布还阻断无修复版本的严重、高危项，发布前独立复核两个架构的 SQLite 业务镜像、DNS 镜像和标准代理镜像。无自动豁免路径。PR 通过不能决定发布。源码依赖使用严格策略，npm 从中危阻断。配置告警和中低危进入台账。
- 定时任务按已发布清单中的平台摘要重新扫描，不执行历史版本代码。缺清单的早期源代码发行须由维护者单独建档。检查报告保留 45 天，长期证据由维护者在到期前归档，按版本、提交、摘要、扫描库时间和处置人建立索引。
- [Dependabot](../../.github/dependabot.yml) 定期提出依赖升级。镜像、工具校验值、Go 补丁提交和 WASM 的变化仍须复验。主分支保护应把 Security、CodeQL、依赖检查、镜像构建与现有功能矩阵设为必需检查，禁止绕过。规则集和私密披露设置由仓库管理员核验，分支提交无法替代这些设置。

运行制品的证据链、实测口径和待独立审核的策略见[运行风险复核](RUNTIME_REVIEW.md)。

构建阶段、SQLite 依赖及上游版本核查见[运行镜像清单](RUNTIME_IMAGE.md)。

[原生候选组合验收与正式发行边界](RUNTIME_ACCEPTANCE.md)包括配对基准、离线运行层与供应链证明。
