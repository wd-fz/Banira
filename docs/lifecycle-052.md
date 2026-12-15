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

## P2　CLI 自更新

第一次从 v0.5.1 或历史启动器迁移，请先独立验证新版原生二进制和摘要来源，再用新版程序指定 `--root`。以下示例以 amd64 为例。arm64 须替换两个文件名。未发布的候选不能从官方渠道下载。

```sh
./banira-linux-amd64 --root "$HOME/banira" upgrade-cli --checksum ./banira-linux-amd64.sha256 --yes
cd "$HOME/banira"
bin/banira upgrade-cli --check
bin/banira upgrade-cli --dry-run
bin/banira upgrade-cli --version v0.5.2 --yes
bin/banira upgrade-cli --network-policy offline --from /media/usb/banira-linux-amd64 --checksum /media/usb/banira-linux-amd64.sha256 --yes
bin/banira upgrade-cli --restore-previous --yes
```

`--yes` 不指定版本时选最新稳定版。在线检查和预览会暂存并验证目标，包括架构、版本、提交关联、大小、SHA-256 和新程序的 CLI/Agent 协议。启用证明时还会验证官方工作流。受限与断网模式只接受本地输入，强制证明需同时提供 `--version`、`--proof` 和独立分发的 `--trusted-root` 或实例信任根。JSON 字段 `current`、`candidate`、`available`、`source`、`sha256`、`updated` 描述结果。相同版本不同摘要报 `CLI_VERSION_COLLISION`。不允许普通降级，回退仅使用本版本记录并核验过的上一份启动器及单元。

父进程持项目锁，版本探针不获取锁。切换前保存旧程序、单元、运行状态和摘要，替换后验证版本与原先活跃的服务心跳。若中断或报告 `CLI_RECOVERY_REQUIRED`，先释放空间并修复用户服务，再使用已验证的新版程序执行 `./banira-linux-amd64 --root "$HOME/banira" upgrade-cli --resume --yes`。保留 `bin/.cli-transaction` 供重试。恢复依然失败时应停止其他写操作，检查用户单元日志和记录摘要。此流程不切换业务版本、卷、数据库或备份。

本地实测官方 v0.5.1 amd64 迁移、重复执行、并发锁、策略拒绝、回退和替换中 SIGKILL 恢复。在线 `--check` 在 v0.5.2 开发版上正确报告 v0.5.1 无需升级。CI 覆盖双架构、tmpfs 空间不足及历史 systemd 服务启停、心跳失败与恢复。

### 自更新候选体积边界

在 v0.5.1 迁移和 v0.3.0 systemd 兼容测试中，开发程序也必须满足正式 CLI 的 64 MiB 上限。测试构建去掉 DWARF，继续启用 Rust 开发断言。测试同时验证过大候选在执行前被拒绝、原程序保持不变。正式发行仍使用静态链接的 release 构建。

## P3 下载源和诊断

在宿主机以 0600 权限保存 `config/network.json`。以下域名仅用于说明格式。退回旧 CLI 前改回单源字段，勿将真实配置放入仓库或离线包。

```json
{
  "releaseCaches": ["https://cache.school.example/releases", "https://backup.school.example"],
  "imageMirrors": [{"url":"https://registry.school.example","prefix":"ghcr.io"},{"url":"https://mirror.school.example"}],
  "fallbackToOfficial": false,
  "retry": {"maxAttempts": 4, "respectRetryAfter": true}
}
```

每组至多六个来源，单源与非空数组互斥。旧的 `imageMirror` 与 `mirrorUser`、`mirrorPassword` 仍成组使用。新数组每项可单独提供 `user` 和 `password`，只向其 HTTPS 原站发送。路径为 `/v2/[prefix/]wd-fz/banira/…`，DNS 镜像同理。缓存按版本和文件名存放原始 CLI 与部署归档。元数据始终由官方提供，OCI 索引、平台、配置和层依旧逐项校验。预制包继续使用发行索引与包内清单，安装器不联网选源。

无配置时使用官方源。配置后依次处理超时、连接中断、429、临时 5xx 或缺件，只有显式开启回退时才追加官方源。每源尝试 1–6 次，默认 4 次。按指数退避并加抖动，支持两种 Retry-After，超过 30 秒不提前重试该请求。续传验证绑定来源、强 ETag、范围与总长。认证、证书、重定向或内容校验异常直接失败。受限与离线策略优先于所有回退设置。

`banira doctor --network --details` 在原摘要外按配置顺序增加匿名探测结果。空列表为未配置，policySkipped 表示策略禁止。匿名 401/403 表示服务要求认证，不代表实际密钥错误。限流请在服务器允许后重试，证书错误请检查校时和学校 CA，重定向只报告首跳。DNS API 与 ACME 仅按已安装入口探测，不发送服务商密钥。未加 --details 的 JSON 兼容旧版。
