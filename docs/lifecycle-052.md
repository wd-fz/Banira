# v0.5.2 部署与生命周期变更记录

这是候选版本使用说明。已发布的 v0.5.1 包不识别新参数，旧安装方式见[离线手册](offline-install.md)。正式发行仍须通过[路线图](deployment-lifecycle-roadmap.md)的全部安全与兼容性门禁。

## P0　按本次操作约束网络

| `--network-policy` | 发行下载和镜像拉取 | 证书服务 |
|---|---|---|
| `online` | 普通 CLI 可用，预制包仍只取包内制品 | 由 HTTPS 模式决定 |
| `restricted` | 仅本地 | 可访问所选证书服务 |
| `offline` | 仅本地 | 不允许 ACME、DNS API |

预制包默认 offline，普通原生 CLI 默认 online。已有 `--offline` 与 offline 等价，和其他策略一起传入会在写入前报 `NETWORK_POLICY_CONFLICT`。直接调用 CLI 需提供本地清单和归档，或已导入的准确 `--version`。独立引导脚本在本地策略下必须预先提供 `--cli` 及 `--cli-checksum`，启用强制证明时请使用带本地证明的完整包。推荐在断网主机提前配好两个域名的校内 DNS 或 hosts。策略不改变实例默认值、运行中的 Caddy、浏览器、AI、远程数据库或系统防火墙，维护操作也应显式传入参数。

`banira doctor --network --network-policy offline` 跳过远程发行探测。`NETWORK_POLICY_LOCAL_ONLY` 表示该命令需要联网取制品。`OFFLINE_BUNDLE_REQUIRED` 请先导入目标版本与对应入口的包，`OFFLINE_ACME_UNAVAILABLE` 请使用内网 CA、自有证书或由外部代理管理。保持 v1 清单、原 JSON 错误结构与退出码，不修改已发布附件。可退回旧二进制和旧参数，网络策略本身无需数据迁移。

本地新增策略组合与原生命令拒绝测试，覆盖无缓存、参数冲突、禁止外部证书、错误码和拒绝时目录不落盘。CI 与未通过项记录在各阶段 PR。

## P1　受限网络部署

[安装与升级步骤](offline-install.md#v052-受限网络与自动证书)复用 v1 外包中的 dns、managed、external 三份制品。域名、凭据、端口和校验策略沿用原生契约。导入与应用升级均使用原实例目录。切换失败按原事务 resume 或先试恢复再 rollback。真实公网证书和生产 DNS 账号不作为测试输入。

首次本地 TTY 回归仍期望严格断网时 DNS 预览成功，已在 P0 增加拒绝断言并切回校内 CA。CI 在断网命名空间校验拒绝、受限菜单和缺少配置的处理，独立 Pebble 任务验证两站 HTTP 挑战和 DNS 签发、续期与失败恢复。
