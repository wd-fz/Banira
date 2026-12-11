# 在已有 Nginx 的主机上接入

在同机 Nginx 中为主站和资源站各准备一个 HTTPS 虚拟主机。两个 DNS 名称应分别匹配证书 SAN。以下示例使用公开端口 8443，并将 15000 和 15001 留给 Banira 的回环上游。

```sh
banira install --tls-mode external --app-host banira.school.test --resource-host files.school.test \
  --https-port 8443 --app-port 15000 --resource-port 15001 --ca-file /etc/school-ca/root.pem --yes
banira ingress export --format nginx --cert-file /etc/nginx/tls/banira-chain.pem \
  --key-file /etc/nginx/tls/banira-key.pem > /tmp/banira-nginx.conf
```

公网 CA 证书可省略 `--ca-file`。将生成的两个 `server` 加到 Nginx 的 `http` 配置，让 Nginx 主进程读取受保护的认证片段，并保留固定的 Host、转发头和资源站凭据清理设置。执行 `nginx -t` 后按学校流程重载。用 `banira doctor` 验证两站和有效期，接入状态应为 `verified`。
