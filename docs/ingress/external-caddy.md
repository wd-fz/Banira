# 在已有 Caddy 的主机上接入

外部 Caddy 与 Docker 宿主同机运行。准备主站和资源域名对应的证书。两个回环上游由 Banira 提供，公开 HTTPS 端口由现有 Caddy 监听。

```sh
banira install --tls-mode external --app-host banira.school.test --resource-host files.school.test \
  --https-port 443 --app-port 15000 --resource-port 15001 --ca-file /etc/school-ca/root.pem --yes
banira ingress export --format caddy --cert-file /etc/caddy/tls/banira-chain.pem \
  --key-file /etc/caddy/tls/banira-key.pem > /tmp/banira-sites.caddy
```

公网 CA 证书可省略 `--ca-file`。把两个站点合入现有 Caddyfile。Caddy 的系统账号需要读取认证片段，可用只授予该账号权限的私有副本并调整引用。容器内的 127.0.0.1 指向该容器，示例以上游能从宿主网络访问为前提。

先运行 `caddy validate --config /etc/caddy/Caddyfile`，通过后按学校流程重载。运行 `banira doctor`，用受信设备检查登录和资源访问。
