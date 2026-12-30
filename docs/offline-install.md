# 从预制包离线安装 Banira

在能联网的设备上打开[最新正式发行页](https://github.com/wd-fz/Banira/releases/latest)，从 Assets 下载目标架构的 SQLite 完整包（`banira-offline-*.tar.gz`）和同名 `.sha256`，再通过可信介质带到服务器。用 `uname -m` 查看架构：x86_64 选 amd64，aarch64 选 arm64。需要指定旧版时，到[全部版本](https://github.com/wd-fz/Banira/releases)选择目标发行版。

## 准备 Linux 主机

安装前参阅[网络策略与错误码](lifecycle-052.md)。预制包不指定网络策略仍保持严格断网。若只更新维护程序，请用 [upgrade-cli 的本地文件模式](lifecycle-052.md#p2cli-自更新)，明确指定 `--network-policy offline`。

- 预装 Docker Engine 26+、Compose 插件 2.40.3+、Bash、GNU coreutils、tar 和 gzip。运行 `docker version` 与 `docker compose version`，确认当前账户可以操作本机 Docker。安装器不会安装宿主软件、修改用户组、防火墙或信任库。
- 核对系统时间。在解压盘留出发行索引中 expandedBytes 对应的空间，安装目录至少留 2 GiB，Docker 数据盘、后续作业和备份另计。只读介质可存放解压后的包，临时目录须可写、可执行。实例目录应放在持久、可写、私有位置。
- 分别给主站和资源站配置不同的主机名，如 banira.school.test 和 files.school.test。让服务器及学生设备通过校内 DNS 或 hosts 解析到服务器。仅本机试用可把两者解析到 127.0.0.1，并指定 `--listen-address 127.0.0.1`。默认使用 80 和 443，可在向导中修改或仅开启 HTTPS。

## 校验和安装

从可信发行页独立获取并核对摘要。在只放对应文件的新目录中操作。把下例中的 `vX.Y.Z` 替换为附件文件名中的实际版本（保留 `v`）；aarch64 主机将 `amd64` 改为 `arm64`。校验失败立即停止。

```bash
set -e
version=vX.Y.Z
arch=amd64
pkg="banira-offline-${version}-${arch}"
sha256sum -c "$pkg.tar.gz.sha256"
tar -xzf "$pkg.tar.gz"
cd "$pkg"
bash install.sh
```

默认向导选用校内 CA。部署完成后，核对两个 URL 和实例目录。用实例的 `bin/banira doctor` 检查服务，`bin/banira tls export-ca` 查看公共证书路径及 DER SHA-256 指纹。通过独立渠道核对后才向学生设备分发 `config/ca.pem`，不要复制 CA 私钥。Arch Linux 可由管理员核对指纹后执行 `sudo install -Dm0644 /绝对路径/ca.pem /etc/ca-certificates/trust-source/anchors/banira.crt && sudo update-ca-trust`，再用 `trust list` 检查，部分浏览器有独立信任库。未经核对不要加入全局信任。

也可以在任意工作目录运行脚本。非交互模式先预览，再将 `--dry-run` 换成 `--yes` 执行。要创建教师，在交互终端执行安装时追加 `--teacher teacher01`，按提示设置密码。

```bash
bash install.sh banira.school.test files.school.test --directory "$HOME/banira" \
  --https-port 8443 --disable-http --dry-run
```

已有实例请先核对[数据库和 CLI 兼容性](sqlite-only.md)。使用外部数据库的旧实例不得直接升级。

## 校验证明与接入方式

同一份下载内的哈希无法证明发布者身份。严格校验需提前独立准备受信任的新版本 gh、Sigstore 可信根和同版外层证明。使用已验证的同版原生 CLI 可以替代上面的 tar 步骤，安全解压到不存在的目录。命令中的可信根须来自独立可信渠道，不能取自待验证包。

```bash
./banira-linux-amd64 offline unpack "$pkg.tar.gz" --checksum "$pkg.tar.gz.sha256" \
  --output "$pkg" --require-attestation --trusted-root /可信路径/trusted-root.jsonl \
  --proof offline-provenance.jsonl
bash "$pkg/install.sh" --require-attestation --trusted-root /可信路径/trusted-root.jsonl
```

`--require-attestation` 安装时继续核对包内发行输入。使用受信的本地根及本地证明，不允许降级。单独的 `offline verify 目录` 可检查解压目录及三种入口的内部一致性。

从 v0.16.1 起，安装脚本和原生 CLI 调用 GitHub CLI 核验证明时，会为该子进程关闭使用统计和更新提醒，不会修改用户的全局设置。旧版校验本地证明时也可能触发 GitHub CLI 的随机统计请求。使用旧版或直接运行 `gh attestation verify` 时，可在该命令前加上 `GH_TELEMETRY=0 GH_NO_UPDATE_NOTIFIER=1 GH_NO_EXTENSION_UPDATE_NOTIFIER=1`。仍需提供本地证明和独立取得的可信根。

- 自有证书使用 `--tls-mode custom --cert-file 证书链 --key-file 私钥 --ca-file 根证书`，证书需覆盖两个域名。外部 Nginx 或 Caddy 使用 `--tls-mode external`，提前准备证书并配置两组本机上游。用 `bin/banira ingress export --help` 导出配置，启用后再检查两个 HTTPS 入口。
- 断网环境可以用 `bash install.sh --import-only --ingress-mode dns --directory "$HOME/banira"` 预置镜像，重复导入不会启动实例。公网 ACME、DNS-01 签发与续期需联网，离线向导不会申请证书。远程 AI 和其他外部服务仍有自己的网络要求。

## v0.5.2 受限网络与自动证书

在新包的解压目录执行 `bash install.sh --network-policy restricted --tls-mode dns`，按提示选择服务商并填入私有凭据文件路径。DNS-01 无需公网入站，域名须由学校管理且能完成公网权威 DNS 验证。服务商字段及委托见[接入契约](network-ingress-contract.md#dns-01-自动-https)。也可使用 `--tls-mode public`，两个域名均须能从公网访问标准 80 和 443 端口。受限网络仍需放行证书签发、续期和必要的 DNS 查询。

```sh
# 先预览，域名替换为有授权的真实域名
bash install.sh app.school.example files.school.example --network-policy restricted \
  --tls-mode dns --dns-provider cloudflare --dns-credentials /secure/dns.env \
  --disable-http --https-port 8443 --dry-run
```

预览会通过 HTTPS 检查 ACME 目录和服务商可达性，不发送 DNS 密钥，不创建 TXT 或订单。检查通过不保证 API 权限或入站可达。确认后用 `--yes` 替换 `--dry-run`。`ACME_UNREACHABLE` 或 `DNS_API_UNREACHABLE` 先检查出口与 TLS 信任。`ACME_NOT_READY` 表示服务已经启动但双站检查仍未通过。保留原目录并检查 `bin/banira doctor --network-policy restricted`，修正域名、访问权限或网络后等待自动重试，验证登录和课件加载再交付。勿重装或删除 Caddy 数据卷。

自动证书实例使用下面的升级命令时，预览和实际操作均追加 `--network-policy restricted`。保留现有密钥、凭据、域名、账户与证书卷，执行前检查现有双站 HTTPS。严格断网时无法排除代理重启触发续期，故拒绝此类变更。使用 `--import-only --ingress-mode dns` 仍可只预置镜像。

## 升级与排错

保留原实例目录、密钥、卷和备份。取得同架构的新版本包，校验、解压后，从新包执行下列命令。预检会导入镜像和缓存归档，保持运行版本。实际切换前安排维护窗口并检查备份空间。强制证明的实例继续传入上述证明参数。

```bash
bash install.sh --upgrade --directory "$HOME/banira" --dry-run
bash install.sh --upgrade --directory "$HOME/banira" --yes
"$HOME/banira/bin/banira" doctor
```

出现 INSTANCE_EXISTS 时停止新装，核对原目录和项目名。首次安装在写入实例记录后中断，可用 `bin/banira restart --yes` 启动已导入的服务。内网模式再运行 `bin/banira tls export-ca` 和 `bin/banira doctor`。若升级中断，先用原实例的 `bin/banira status` 检查事务，再用 `bin/banira resume` 恢复。需要回退时先执行 `bin/banira rollback --backup 编号` 试恢复，确认数据后再加 `--apply --yes`。不要删除原库、卷或锁文件。

架构不符时换包，数据库不符时停止升级并保留原实例。摘要、证明或镜像缺失时重新核验原始介质。磁盘不足检查实例目录与 Docker 存储。域名解析失败检查本机 hosts，端口冲突检查监听服务，证书错误核对时间、证书链和两个主机名。旧版与自定义运维仍可用 `bundle create`、`bundle verify` 和 `bundle import`。

## 紧凑包

每个架构提供一份完整 v1 包。使用同版原生 CLI 时也可按 storage-index.json 选用同架构的 banira-cas 包。先通过可信渠道取得程序和外部 SHA-256。紧凑包是传输格式，必须由 CLI 校验并还原，不能直接运行 tar 里的文件。

```sh
version=vX.Y.Z
arch=amd64
pkg="banira-cas-${version}-${arch}.tar.gz"
"./banira-linux-${arch}" offline unpack "$pkg" --checksum "$pkg.sha256" --output ./verified
bash ./verified/install.sh
```

强制证明时追加 `--require-attestation --trusted-root /media/trusted-root.jsonl --proof ./offline-provenance.jsonl`。仍须单独信任根文件。还原期间为解压的唯一内容池和完整目录预留空间，成功后临时池自动清理。重新打包可用 `offline compact ./verified --output /已有的空目录`。自行打包的文件不会自动取得官方签名。请使用本版 CLI 校验和导入，旧 CLI 无法读取新清单。

v2 内含 storage.json（schemaVersion 为 2，manifestSha256 为原始清单的 SHA-256）、完整 offline-manifest.json 以及每个唯一摘要对应的一份 blobs 文件。严格限制成员、大小和类型，校验全部引用闭包，拒绝链接和额外对象。在私有目录重建独立普通文件，再复用三套原始 bundle 和 OCI 校验，成功后才原子交付。归档时间和遍历顺序固定，不把构建时长写进包。

## 从 v0.5.1 增量升级

仅当保留了原始 v0.5.1 完整离线包，且运行实例与该包的版本、镜像、数据库类型和架构一致时使用。在目标版本的发行附件中选择实际提供的 `banira-delta-v0.5.1-to-vX.Y.Z-<arch>.tar.gz`、同名 `.sha256` 和同版原生 CLI，并核对官方摘要及该发行版的 `storage-index.json`。缺少基础包、找不到匹配的增量附件，或实例与基础包不匹配时，改用目标完整包。不要从运行容器或可变 tag 推测缺层。把下例的 `vX.Y.Z` 换成增量附件中的目标版本；aarch64 主机将 `amd64` 改为 `arm64`。

```sh
set -e
target_version=vX.Y.Z
arch=amd64
cli="./banira-linux-${arch}"
base="banira-offline-v0.5.1-${arch}.tar.gz"
delta="banira-delta-v0.5.1-to-${target_version}-${arch}.tar.gz"
"$cli" offline unpack "$base" --checksum "$base.sha256" --output ./original
"$cli" --root "$HOME/banira" offline apply-delta "$delta" --checksum "$delta.sha256" --base ./original --dry-run
```

预检通过并确认备份可用后，只重新运行最后一条命令，把 `--dry-run` 换成 `--yes`。

启用强制证明时，解包和应用增量分别传入对应版本的 --proof、--trusted-root 与 --require-attestation。DNS-01 实例另加 --network-policy restricted。应用仍经备份、迁移和健康检查，保留原恢复点与 `resume`、`rollback`。普通应用升级不会替换宿主机 CLI。指定 `offline unpack 增量包 --base 原始目录` 可独立校验和还原完整树，仍需 checksum 与 output。中转机可用 `offline compact 新版目录 --base 原始目录 --output 现有目录` 生成本地增量，不能冒充官方制品。

storage.json 的 base 声明固定原始清单摘要、版本、架构、数据库与所有入口的 OCI 索引、平台和运行配置摘要。先验证基础包的全部内容和证明，随后逐一核对新增对象和复用对象，再按完整包的标准验收。DELTA_BASE_REQUIRED 表示必须提供基础目录，DELTA_BASE_MISMATCH 表示原包不同，DELTA_INSTANCE_MISMATCH 表示运行实例不匹配。缺件与损坏沿用 OFFLINE_FILE_MISSING 和 OFFLINE_DIGEST_MISMATCH。
