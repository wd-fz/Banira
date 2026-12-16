# Banira v0.4.1 接入验收与发行

> 以下记录保留当时的测试范围、制品与结果。当前版本和后续开发仅支持 [SQLite](sqlite-only.md)，旧版矩阵不再作为开发或部署要求。

## 发行说明

- 支持指定 IPv4 监听、设置 HTTP 与 HTTPS 端口，以及只开放 HTTPS。使用 `banira ingress show` 查看配置，使用 `banira ingress configure --dry-run` 预览切换。
- 支持同机 Nginx 或 Caddy 作为外部代理。主站和资源站使用独立主机名与受保护的回环上游。CLI 可以导出配置并验证两站的 TLS。
- DNS-01 支持 Cloudflare、腾讯云 DNSPod、阿里云和华为云。Caddy 管理签发和续期，DNS 镜像可预置到离线主机。签发与续期需要连网。
- 保留 SQLite、Rust CLI、历史实例接管、离线包、维护代理及经过验证的备份回退。双站 Origin 变更前应同步浏览器草稿。

## 验收记录

| 阶段 | 运行方式 | 证据 |
| --- | --- | --- |
| P0 | `scripts/verify_ingress_baseline.sh`，以及 v0.3.0 原有迁移和合成数据测试 | [历史兼容性 CI](https://github.com/wd-fz/Banira/actions/runs/48291175813) |
| P1 | `scripts/verify_ingress_managed.sh`，核对实际端口、认证、合成判分、HTTPS-only 和切换恢复 | [管理式接入 CI](https://github.com/wd-fz/Banira/actions/runs/48799599758) |
| P2 | `scripts/verify_ingress_external.sh`，真实 Nginx/Caddy、无关站点、备份及试恢复 | [外部代理 CI](https://github.com/wd-fz/Banira/actions/runs/48801460983) |
| P3 | `scripts/verify_ingress_dns.sh`、`scripts/verify_ingress_dns_acme.sh`，固定模块、四家模拟 API、Pebble 与委托 TXT | [双架构 DNS CI](https://github.com/wd-fz/Banira/actions/runs/48804221948) |
| P4 | `scripts/verify_ingress_offline.sh`，双架构、双数据库、断网导入、外部代理恢复与清单负面测试 | [四格离线矩阵](https://github.com/wd-fz/Banira/actions/runs/48806251168) |
| P5 | `scripts/verify_experience_tls.sh`、`scripts/verify_experience_offline.sh`、`frontend/tests/ingress.spec.ts` 和四格发行候选 | [P5 验收和候选产物](https://github.com/wd-fz/Banira/pull/43/checks) |

四家真实云 DNS zone 的凭据未用于 CI。计划范围内的模拟请求和 ACME 测试使用合成数据。现场发布前需验证学校 DNS、跨网段访问、终端信任和实际备份恢复。

正式 tag 触发双架构发布和证明生成。发行工作流验证目标提交已进入主分支、两类 OCI 镜像可匿名获取，以及原生 CLI、发行清单和接入清单均能验证。 [发行工作流](../.github/workflows/release.yml)
