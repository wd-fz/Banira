# 校园内网 CA 部署

在学校 DNS 为主站和资源站各分配一个独立主机名，将记录指向校内服务器。下例使用学校内部 DNS 的 `banira.school.test` 和 `files.school.test`。将示例域名与 IP 换成学校分配的值。

```sh
banira install --app-host banira.school.test --resource-host files.school.test \
  --tls-mode internal --listen-address 192.168.10.20 --disable-http --dry-run
banira install --app-host banira.school.test --resource-host files.school.test \
  --tls-mode internal --listen-address 192.168.10.20 --disable-http --yes
banira tls export-ca
banira doctor
```

由学校管理员核对公共 CA 文件的 SHA-256 指纹，通过终端管理工具将根证书加入教师和学生设备的信任库。先验证两站 TLS，再验证登录、交卷和 HTML 作业。主机防火墙限制允许访问的网段。学校需受限保管 CA 数据卷。
