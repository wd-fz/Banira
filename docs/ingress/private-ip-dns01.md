# 公网域名与内网 IP 的 DNS-01 部署

使用学校有权管理的公网域名。公网权威 DNS 用于 ACME 验证，校园客户端的解析可以指向内网地址。DNS 服务商与运行 Banira 的服务器可以位于不同网络。由部署者核实学校授权、数据管理规则和适用的备案要求。

下例使用 Cloudflare 限定 zone 的 API 令牌。将 `CF_API_TOKEN` 写入权限为 0600 的文件，并使用学校分配的 DNS 名称和 IP。

```sh
banira install --app-host banira.school.example --resource-host files.school.example \
  --tls-mode dns --dns-provider cloudflare --dns-credentials /secure/cloudflare.env \
  --listen-address 192.168.10.20 --https-port 8443 --disable-http --dry-run
```

核对两个完整 HTTPS URL，再用 `--yes` 执行安装。使用 `--dns-staging` 和可信测试 CA 文件可先演练。签发后运行 `banira doctor`，并在校园客户端检查两站。腾讯云、阿里云、华为云使用各自的私有凭据字段。 [服务商字段与委托配置](../network-ingress-contract.md#dns-01-自动-https)
