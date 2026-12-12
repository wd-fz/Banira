# P0～P4 补充复测记录

基线 a62c74a，2026-12-12。来件按业务优先级划分为 P0 零项、P1 至 P4 各两项。下列编号只用于复测关联。原始报告、环境细节与验证输入不进入公开仓库。此表独立于镜像 CVE 统计。

| 编号 | 调整与回归标准 | 证据和界限 |
| --- | --- | --- |
| F-01 · P1 | PWA 使用 injectManifest 与 Vite 生产压缩，保留离线壳、更新提示和静态缓存过期 | 本地 Node 旧生代限制 2048 MiB 时生成 sw.js，预缓存 6 项。[ARM64 生产构建](https://github.com/wd-fz/Banira/actions/runs/48921222456/job/150460638814)通过。真实 dev.py 启动后主页、健康和 SDK 均返回 200。未复刻原 proot 全部条件 |
| F-02 · P1 | 按原窗口退回成功请求，阈值可配置，保留失败及并发占用 | test_hardening 实测连续 10 次成功，失败计数仍有效，跨地址和重复确认受限 |
| F-03 · P2 | HTTPS 使用 __Host- Cookie，旧名过期，不接受旧名认证 | 测试验证 Secure、HttpOnly、Path=/、SameSite=Lax 和无 Domain，候选真实浏览器验证独立域。已核验的原版 v0.4.0 单独验证旧名 |
| F-05 · P2 | 更新前端依赖及锁，继续检查开发依赖 | npm audit 中危由 4 降至 0，未强制升级 |
| F-04 · P3 | HTTPS 主站、资源、运维与代理提供一年 HSTS | 后端资源响应断言通过，本地 Caddy 转发测试确认只返回一条 max-age=31536000。学校无关子域未设置强制继承 |
| F-07 · P3 | SDK 只向精确父 Origin 转移专用端口，初始化和作答走 MessageChannel | SDK 单测通过，[四界面真实交互与 PWA](https://github.com/wd-fz/Banira/actions/runs/48921222440/job/150461801131) 共 5 项通过。保留 sandbox opaque origin，旧页面需重新加载 |
| F-06 · P4 | README 在 pytest 前明确准备并校验判题运行时 | 保留缺失时拒绝执行及人工复核测试，完整验收不跳过判题。附件建议中可降低执行覆盖率的跳过方案未采用 |
| F-08 · P4 | 阻止显式顶层导航，代理移除 Server 或版本信息，限制可信父来源 | 直接文档导航拒绝测试通过。无 Fetch Metadata 的兼容客户端仍可取得空静态壳，不含账号数据。加载外壳不授予业务权限。开发服务器和自管代理仍须单独检查 |

各阶段结论见[测试报告](TEST_REPORT.md)及 [PR 最新检查](https://github.com/wd-fz/Banira/pull/50/checks)。测试只使用隔离的合成数据，不将上次报告的运行次数沿用为本轮结果。
