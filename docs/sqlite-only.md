# SQLite 存储与版本升级

Banira 只支持本地 SQLite 文件。此规则适用于后续开发、迁移、测试、镜像、部署、运维和发布。历史版本的签名清单和审计报告保留原始证据。旧版报告中的其他数据库组合不再参与新版本构建。

## 升级前核对

- 新安装按 Linux 架构选择 amd64 或 arm64。每种架构提供一份完整离线包，主站、后台任务、资源站和可选运维服务共用 `images.base` 指定的镜像。标准代理与 DNS 代理仍独立校验。
- 已受管实例用旧版 `banira status --json` 确认 `runtime.database` 为 `sqlite`，并核对 `config/instance.json` 的 `database`。无法确认时暂停升级。先运行旧版 `banira backup`，保留旧 CLI、原归档、证书、密钥和数据卷，验证备份可在独立目录恢复。
- **原本使用外部数据库的实例请停留在原版本。** 本版不提供跨引擎数据转换，也不会连接、改写或删除旧库。请保全旧版及备份，避免直接替换应用、修改实例类型、清空连接变量或把导出文件改名为 `db.sqlite3`。新建空库不会迁移班级、成绩或附件。
- 旧连接配置仍存在时，启动或接管会返回 `UNSUPPORTED_DATABASE` 或报告 `Only SQLite files are supported`。Compose 只向主站和 worker 传递配置冲突标志。先退回原版核实数据归属，再处理配置。只导入全校学生名单无法恢复历史作业和成绩。

## 已使用 SQLite 的实例

v0.7.0 起只发行一种业务镜像。旧 CLI 可能无法解析新清单，先从[正式发行页](https://github.com/wd-fz/Banira/releases/latest)下载与主机架构匹配的原生 CLI 和同名 `.sha256`，在独立目录核对来源和校验文件。以下以 amd64 和默认安装目录为例。要求来源证明的实例还须按[本地升级策略](lifecycle-052.md)提供对应版本、证明和受信根。

```bash
set -eu
sha256sum -c banira-linux-amd64.sha256
chmod 700 banira-linux-amd64
root="$HOME/banira"
./banira-linux-amd64 --root "$root" upgrade-cli --from ./banira-linux-amd64 --checksum ./banira-linux-amd64.sha256 --dry-run
./banira-linux-amd64 --root "$root" upgrade-cli --from ./banira-linux-amd64 --checksum ./banira-linux-amd64.sha256 --yes
"$root/bin/banira" update --dry-run
```

核实预检结果和备份后，在维护窗口使用 `"$root/bin/banira" update --yes`，再运行 `"$root/bin/banira" doctor`。离线环境从[已校验的新完整包](offline-install.md#升级与排错)运行安装器。中断后先查 `status`，按事务状态使用 `resume` 或在独立卷试恢复。确认课程、人员、附件与成绩无误后再切换。

## 存储与验收

Compose 使用持久卷中的 `/var/lib/banira/private/db.sqlite3`。源码部署通过 `BANIRA_DATABASE` 指定本地文件路径。保持私有目录权限，预留 WAL 和恢复演练空间。运行时请使用备份命令生成含 SQLite 快照、附件与校验清单的归档，避免直接复制正在写入的数据库文件。

发布前分别检查两个架构的应用及 DNS 镜像，共四份扫描证据，另核验标准代理。安全检查会拒绝外部数据库客户端、驱动和动态库。测试覆盖旧版 SQLite 清单、非 SQLite 实例和备份拒绝、合成数据恢复、离线包及双架构文件清单。发行范围以对应工作流的实际结果为准。
