# 接入配置契约

`banira ingress show --json` 读取宿主配置 `config/ingress.json`。文件采用 UTF-8 JSON，版本由 `schemaVersion` 标记。Rust 拒绝重复字段、未知字段、未知版本、不安全的文件权限和符号链接。配置写入以同目录原子替换完成，并同步文件及目录。升级事务将接入配置纳入摘要。没有该文件的历史实例沿用原配置摘要和 journal 格式。

管理式接入示例：

```json
{
  "schemaVersion": 1,
  "appOrigin": "https://app.school.test",
  "resourceOrigin": "https://files.school.test",
  "endpoint": {
    "mode": "managed",
    "listenAddress": "0.0.0.0",
    "httpPort": 80,
    "httpsPort": 443
  },
  "tlsMode": "internal"
}
```

两个公开 URL 均为完整 HTTPS Origin，使用不同 DNS 主机名和同一个公开 HTTPS 端口。主机名规范化为小写，默认 443 不写入 Origin。非默认端口保留在 Origin 中，证书 SAN 只包含主机名。IP 字面量、凭据、非根路径、查询和片段均被拒绝。

监听地址为 IPv4，`0.0.0.0` 表示通配地址。端口取值 1–65535，HTTPS 端口必须和公开 Origin 一致。`httpPort` 为 `null` 或省略时关闭 HTTP。旧版内置公开证书模式要求 HTTP 80 和 HTTPS 443。外部接入分支描述独立的 `appPort`、`resourcePort`，公开 HTTPS 端口仍从 Origin 读取。

## 历史实例

v0.4.0 和 v0.3.0 没有接入配置文件。命令展示推导的 80/443、原证书模式及 `legacyInferred: true`。示例中的 `internal` 对应内置 CA，也可能保留旧版的 `public`、`custom` 或管理员维护的 `site`。管理员维护的 Compose 或 Caddy override 需要按原文件核对监听。读取过程保留原配置、卷名和 CA。此阶段的命令仅供读取。

`scripts/verify_ingress_baseline.sh` 使用固定摘要的 v0.4.0 正式 CLI、应用清单和发行包。它启动真实 Docker Compose 实例，对比新旧状态 JSON 和备份字段，检查 doctor、双站 HTTPS、原 CA、卷名与配置。部署 CI 同时用 v0.3.0 发行包验收旧 JSON、SQLite/PostgreSQL 备份、历史任务及维护代理记录。
