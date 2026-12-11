# 80 和 443 已被占用时部署

在有权限使用的 IPv4 地址上选择可用端口，例如 HTTP 8080 和 HTTPS 8443。证书可选 `internal`、`custom` 或 `dns`。先为两个不同主机名设置 DNS。

```sh
banira install --app-host banira.school.test --resource-host files.school.test \
  --tls-mode internal --listen-address 192.168.10.20 --http-port 8080 --https-port 8443 --dry-run
```

确认后加 `--yes` 并移除 `--dry-run`。HTTP 8080 会重定向到 `https://banira.school.test:8443`。只提供 HTTPS 时设置 `--disable-http` 并省略 `--http-port`。防火墙按学校允许的来源网段放行所选端口。

现有实例先运行 `banira ingress configure --https-port 8443 --disable-http --dry-run`。安排维护窗口，提醒用户同步浏览器草稿并更新书签。切换中断时运行 `banira resume`，再用 `banira doctor` 核对服务和 CA。
