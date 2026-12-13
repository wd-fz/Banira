# v0.5.1 预制离线发行记录

## P0  文件和信任边界

每份压缩包只面向一种 Linux 架构和数据库客户端。外层 `offline-manifest.json` v1 记录版本、提交、架构、变体、三种入口和每个普通文件的相对路径、长度、SHA-256。三种 OCI 身份分别记录索引、平台和运行配置摘要。清单不包含自己的哈希，外部索引绑定清单和最终压缩包。

```mermaid
flowchart TD
  A[原生镜像测试与安全证据] --> B[冻结清单与证明一]
  B --> C[按摘要读取 OCI 对象]
  C --> D[managed v1 / dns v2 / external v2]
  B --> D
  D --> E[外层清单与压缩包]
  E --> F[原生断网安装验收]
  F --> G[离线索引与证明二]
  G --> H[草稿远端核对与发布]
```

`scripts/offline_release.py` 只读取本地输入。正式发行通过 `export_release` 从已发布到 GHCR 的不可变摘要导出应用和 DNS 代理，标准代理沿用 `export_managed` 与归档锁定的摘要。PR 和手动候选只用同一次 CI 的本地 OCI 导出。每包核对三个镜像与实际扫描的配置身份。独立目录保留重复文件，以便在任意介质上用旧式 `bundle verify/import` 分别校验和导入，不依赖链接或共享层解析。

`banira offline verify 目录` 校验完整白名单、内容和三份内部清单。独立可信 CLI 还可使用 `offline unpack 压缩包 --checksum 摘要文件 --output 新目录`，在私有暂存目录拒绝不规范路径、重复项、链接、特殊文件、超限体积及多余成员，通过完整校验后才改名。启用来源验证时再传 `--require-attestation --proof offline-provenance.jsonl --trusted-root 受信根文件`。不应先执行未验证下载中的程序。外部可信摘要或独立证明是信任起点。

本地检查包括 Rust 1.93 的 fmt、Clippy、单元及集成测试，覆盖非法归档成员、历史目录、OCI 配置及协议兼容。四格真实制品和资源数据由发行工作流提供。

## P1  安装与升级

安装脚本从自身目录读取受固定摘要约束的原生 CLI。使用同一中文向导，限制可选证书模式，依据包规格选择数据库。原生预检检查系统时间、Docker、空间、域名、端口、证书和既有项目。在同一实例根下按模式导入缓存，复用原安装、备份、事务和回退。升级预览允许填充缓存。完整命令与错误恢复见[离线安装](offline-install.md)。

本地检查覆盖 Bash 语法、ShellCheck、原生安装参数、Rust 测试及 Clippy。四包的真实 Docker 验收在发行矩阵生成最终字节后执行。
