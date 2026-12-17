# Banira

**面向高中信息技术课堂的作业工作台。**

<p align="center">
  <img src="docs/assets/banira-vanilla.webp" alt="Banira 宣传立绘。香草穿着蓝白服装，手持触控笔与显示 Python 代码的平板。" width="360">
</p>

[安全体系与整改记录](docs/security/README.md) · [生产加固与备份](docs/security/HARDENING.md) · [私密报告安全问题](SECURITY.md)

## 名称由来

**Banira** 取自《猫娘乐园》（NEKOPARA）中的角色**香草（Vanilla）**。香草的日文名是「バニラ」，罗马字写作 Banira。

上方的宣传立绘沿用参考图中香草的发型和服装，重新绘制了她用平板展示 Python 代码的姿势。 [立绘参考](https://moegirl.icu/File:Ch_van_img_01.png)

## 课堂功能

- **教师端**可在班级管理[批量导入全校学生](docs/usage.md#全校学生导入)，按年级和班级分组。支持在可视化编辑器和私人题库中组卷，导入 JSON、HTML 和 Excel，即时和定时发布默认均无截止时间，可指定日期或为新增学生补发作业。学情分析可导出报告与工作簿，实时课堂提供匿名投影。
- **学生端**可逐题提交并立即看本题解析。提交后该题无法修改，最后一题提交后自动交卷。编程填空支持点击定位，也可用 CodeMirror 编辑完整 Python 程序，交卷后由后台判分。错题本和专项练习独立记录，已打开的原生作业支持断网编辑。
- **学校管理**可在 Web 后台管理账号、会话、任务与备份。教师出题和学生学习助手默认关闭，使用需由学校配置。 [师生使用指南](docs/usage.md) · [部署配置](docs/deployment.md#可选-ai-服务)
- **界面**提供 Material 3 Expressive（默认）、Miuix 和 Konsta UI · iOS 三套组件库主题。极简 HTML 可从独立入口打开，使用浏览器原生控件和零 CSS，适合低性能设备。[Windows 7 机房的 Python 试运行说明](docs/usage.md#windows-7-机房) [组件覆盖与交接](docs/claude-handoff.md#组件覆盖) · [Miuix Vue](https://github.com/YuKongA/miuix-vue) · [Konsta UI](https://konstaui.com/vue)
- 正式服务使用 Flask 和 SQLite，数据库保存在本地持久卷。交互 HTML 作业由独立资源端提供，通过 SDK 接入作答流程。

## 教师本地 MCP

教师可以用自己的 Claude Desktop、VS Code 或其他支持本地 stdio 的 MCP 客户端连接学校的 Banira。支持建班、题库组卷、作业发布、逐题批改、学情分析、实时课堂和表格导入导出。适用于 v0.8.1 教学服务，无需修改学校服务器。

在教师电脑安装 [uv](https://docs.astral.sh/uv/getting-started/installation/) 后运行以下命令。登录时输入学校主站地址，密码只在本机终端填写。

```sh
uv tool install --python 3.12 "banira-teacher-mcp @ https://github.com/wd-fz/Banira/archive/refs/heads/main.zip#subdirectory=teacher-mcp"
banira-mcp login
banira-mcp config
```

把最后输出的配置添加到客户端。默认只读，需编辑和发布时用 `banira-mcp config --write`。使用前请确认学校允许所选模型处理相应资料。[教师接入指南、权限与操作示例](docs/teacher-mcp.md)

## GitHub Pages 演示

在线演示无需登录，可切换学生和教师身份，体验样例作业、作答、批改、组卷和课堂测验。演示使用虚构数据，改动保存在当前标签页，刷新会恢复样例。 [在线演示](https://wd-fz.github.io/Banira/)

低性能设备可直接打开极简入口。正式服务和本地构建使用 `/lite.html`。 [极简 HTML 演示](https://wd-fz.github.io/Banira/lite.html)

在本地查看 Pages 构建时，从仓库根目录运行以下命令，然后打开 `http://localhost:4173/Banira/`。

```sh
npm --prefix frontend ci
npm --prefix frontend run build:pages
npm --prefix frontend run preview:pages
```

推送到 `main` 会由 GitHub Actions 构建并发布 `frontend/dist-pages/`。也可在 Actions 中手动运行 **Deploy Banira demo to Pages**。 [部署工作流](.github/workflows/pages.yml)

## 部署正式服务

**v0.7.0 起仅支持 SQLite。** 现有 SQLite 实例请先更新原生 CLI。使用外部数据库的旧实例请保留旧版、配置和备份，不要直接升级。请先阅读 [SQLite 升级说明](docs/sqlite-only.md)和[网络策略与统一版本检查](docs/lifecycle-052.md)。下载时以[正式发行页](https://github.com/wd-fz/Banira/releases/latest)的公开附件为准。

在 Linux amd64 或 arm64 上准备 Docker Engine 26+、Docker Compose 2.40.3+、Bash 和 `sha256sum`。将主站与资源站两个不同域名解析到服务器，分别承载师生登录和 HTML 作业。宿主机无需安装 Python、Node.js 或 Rust。

| 使用场景 | 安装方式 |
|---|---|
| 校园内网、受限网络、无法访问 GHCR | [下载预制离线包](#下载预制离线包)，首次安装推荐 SQLite |
| 服务器能够访问 GitHub 和镜像仓库 | [在线安装](#在线安装)，自动获取正式版 |

### 下载预制离线包

运行 `uname -m` 查看架构，按架构下载一份 SQLite 完整包和对应的校验文件。可用 U 盘转到离线服务器。

| Linux 架构 | SQLite 完整包 |
|---|---|
| x86_64 | [下载 amd64](https://github.com/wd-fz/Banira/releases/download/v0.7.0/banira-offline-v0.7.0-amd64.tar.gz) · [校验文件](https://github.com/wd-fz/Banira/releases/download/v0.7.0/banira-offline-v0.7.0-amd64.tar.gz.sha256) |
| aarch64 | [下载 arm64](https://github.com/wd-fz/Banira/releases/download/v0.7.0/banira-offline-v0.7.0-arm64.tar.gz) · [校验文件](https://github.com/wd-fz/Banira/releases/download/v0.7.0/banira-offline-v0.7.0-arm64.tar.gz.sha256) |

以下以 x86_64 的 SQLite 包为例。在空目录中放好压缩包和来自可信发行页的校验文件后运行。其他规格只需替换第一行的文件名。

```sh
pkg=banira-offline-v0.7.0-amd64
sha256sum -c "$pkg.tar.gz.sha256" &&
  tar -xzf "$pkg.tar.gz" &&
  bash "$pkg/install.sh"
```

向导默认使用校内 CA。安装后核对指纹，再向师生设备分发根证书。已有实例用新包的 `bash install.sh --upgrade --directory "$HOME/banira" --dry-run` 预检，核对后换成 `--yes` 升级。[离线安装、校验证明及回退](docs/offline-install.md) · [全部版本](https://github.com/wd-fz/Banira/releases)

### 在线安装

另需 curl。公网自动证书需要开放 TCP 80 和 443，校园内网可使用自定义端口。

在服务器的交互终端运行以下命令，打开**中文部署向导**。脚本自动下载并校验正式版原生 CLI，宿主机无需安装 Python 或额外的菜单工具。

```sh
curl -fsSLo banira-install.sh https://raw.githubusercontent.com/wd-fz/Banira/main/deploy/install.sh && \
  bash banira-install.sh
```

用 **↑ ↓** 或数字选择，按 **Enter** 确认。选好 HTTPS 方式、填入两个域名后，可以直接检查默认配置，也可以修改端口、数据库、安装来源或教师账号。最后输入 `y` 才会安装，直接回车可返回修改。

只想先看检查结果，可在下载后运行 `bash banira-install.sh --dry-run`。原有双域名命令和自动化参数仍可使用。 [向导与安装参数](deploy/README.md#一键部署) · [网络接入指南](docs/network-ingress-contract.md) · [下载发布包](https://github.com/wd-fz/Banira/releases)

推送 `v0.1.0` 这类版本标签会自动发布 GitHub Release。可在 Actions 手动运行 **Publish Banira release** 试打包并下载产物。 [发布工作流](.github/workflows/release.yml) · [维护者发布步骤](deploy/README.md#发布新版本)

## 本地运行

需要 Node.js 24 或更新版本、Python 3.11+ 和 uv。首次安装依赖时需要访问软件包仓库。

```sh
npm --prefix frontend ci
npm --prefix sdk ci
uv sync --project backend --locked
```

将 [.env.example](.env.example) 复制为 `.env`，为 `BANIRA_SECRET_KEY` 和 `BANIRA_RESOURCE_KEY` 分别生成随机值。下面的命令每次生成一个值。

```sh
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

从仓库根目录运行迁移、安装给编程题判分用的 Python 沙箱、创建首位教师并启动开发服务。`python install` 下载固定版本的 WebAssembly 版 CPython（约 26 MB，校验 SHA-256）到 `runtime/`。创建账号时会提示输入临时密码。

```sh
uv run --project backend --env-file .env python scripts/manage.py db upgrade
uv run --project backend --env-file .env python scripts/manage.py python install
uv run --project backend --env-file .env python scripts/manage.py teacher create teacher
uv run --project backend --env-file .env python scripts/dev.py
```

打开 [http://localhost:3000](http://localhost:3000)。主站使用 `localhost`，HTML 资源使用 `127.0.0.1:5001`，这两个主机名是本地隔离测试的一部分。教师账号先修改初始密码，再到班级管理创建学生。

## 示例与验证

可在教师端直接导入 [JSON 示例](examples/native-hwf.json)，它包含单选、多选、判断、填空和两道编程题。运行 `python examples/package_html.py` 生成交互作业包 `examples/conditional-branches.zip`，并将 ZIP 上传为新模板。

```sh
# 判题用例必须加载经过 SHA-256 校验的 WASM。离线环境提前放入对应文件。
uv run --project backend --env-file .env python scripts/manage.py python install
uv run --directory backend ruff check .
uv run --directory backend pytest -q -s
npm --prefix sdk run typecheck
npm --prefix sdk run build
npm --prefix sdk test
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
npm --prefix frontend run build:ops
npm --prefix frontend exec -- playwright install chromium
python examples/package_html.py
npm --prefix frontend test
```

后端测试使用临时 SQLite 文件。Playwright 启动真实主站、独立 HTML 资源服务与临时 SQLite。可设置 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 使用本地 Chromium。

## 文档

- 师生操作流程见 [使用指南](docs/usage.md)。
- Docker Compose 和 systemd 部署教程见 [deploy/README.md](deploy/README.md)。配置模板位于 `deploy/`。
- 两个 Origin、存储权限和恢复流程见 [部署与运维](docs/deployment.md)。
- 作业格式与浏览器桥接见 [HWF v1](specifications/hwf-v1.md)、[HWF v2](specifications/hwf-v2.md) 和 [Homework SDK](sdk/README.md)。
- HTTP 契约见 [OpenAPI](specifications/openapi.json)，验证结果见 [实现报告](docs/implementation-report.md)。
- 多引擎接入点和后续开发候选见 [Claude 交接](docs/claude-handoff.md)。
- 分阶段验收见 [下一阶段开发计划](docs/next-stage-plan.md)。

受限网络预取、可信缓存和镜像配置见[下载源和诊断](docs/lifecycle-052.md#p3-下载源和诊断)。

使用本版原生 CLI 可选[紧凑传输与 v0.5.1 增量升级](docs/offline-install.md#从-v051-增量升级)，缺少原包时选择完整包。
