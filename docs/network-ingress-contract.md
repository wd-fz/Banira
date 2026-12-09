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

## 管理式监听

新安装由 `banira install` 写入接入配置。命令推导 Compose 和 Caddy 配置，也接受管理员已维护的历史 override。自定义端口要求 Compose 2.40.3 或更新版本。

```sh
banira install --app-host app.school.test --resource-host files.school.test \
  --tls-mode internal --listen-address 192.168.10.20 --http-port 8080 --https-port 8443 --dry-run
```

移除 `--dry-run` 后安装。DNS 应将两个主机名解析到指定的服务器地址。客户端信任 `banira tls export-ca` 报告的公共根证书后，可访问 `https://app.school.test:8443`。HTTP 8080 重定向到该 HTTPS 端口，保留请求路径及查询。需要只提供 HTTPS 时用 `--disable-http`，并省略 `--http-port`。管理式 Caddy 使用 TCP 上的 HTTP/1.1 和 HTTP/2，未发布 HTTP/3 UDP 端口。Docker 监听地址约束宿主机接口，访问网段由主机防火墙另行控制。

`banira ingress configure --https-port 8443 --disable-http --dry-run` 展示现有实例切换后的监听和 URL。实际执行须交互确认或加 `--yes`。请安排维护窗口，先同步浏览器草稿。新的 Origin 有独立的离线存储和 PWA 安装，用户需要重新登录并更新书签。CLI 会验证数据库版本、业务进程和两站 TLS，保留服务端数据及原 CA。切换失败后恢复旧监听。进程中断时，使用 `banira resume` 完成接入恢复。持有手工 Compose/Caddy override 的实例继续由管理员维护。

`scripts/verify_ingress_managed.sh` 检查真实 Compose 的监听、重定向、TLS、CSRF、CSP、SDK、判分和切换后的数据一致性。CI 还以可信根证书在 Chromium 验证四套界面的教师、学生会话及双站资源隔离。
