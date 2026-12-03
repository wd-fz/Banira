# Banira

**面向高中信息技术课堂的作业工作台。**

<p align="center">
  <img src="docs/assets/banira-vanilla.webp" alt="Banira 宣传立绘。香草穿着蓝白服装，手持触控笔与显示 Python 代码的平板。" width="360">
</p>

## 名称由来

**Banira** 取自《猫娘乐园》（NEKOPARA）中的角色**香草（Vanilla）**。香草的日文名是「バニラ」，罗马字写作 Banira。

上方的宣传立绘沿用参考图中香草的发型和服装，重新绘制了她用平板展示 Python 代码的姿势。 [立绘参考](https://moegirl.icu/File:Ch_van_img_01.png)

## 课堂功能

- **教师端**可管理班级和学生、导入并发布 JSON 或 HTML 作业、批改答卷、按需为题目标注知识点，并在学情分析仪表盘中按班级、作业、学生和知识点分析成绩，导出完整的分析报告。
- **学生端**可作答、同步草稿、正式交卷和查看成绩。
- **界面**可在 Material 3 Expressive（默认）、Miuix、Konsta UI · iOS（Liquid Glass）和极简 HTML 之间切换。Miuix 使用开源组件呈现 HyperOS 风格的大标题、分组列表和蓝色强调；iOS 界面使用官方 Konsta UI 组件（`konsta/vue`）绘制按钮、开关、状态片、设置列表和顶栏标题。极简 HTML 使用浏览器原生控件，工作台零 CSS，适合低性能设备。 [Miuix Vue](https://github.com/YuKongA/miuix-vue) · [Konsta UI](https://konstaui.com/vue)
- 正式服务使用 Flask，数据库默认 SQLite，也可设置 `BANIRA_DATABASE_URL` 改用 PostgreSQL。交互 HTML 作业由独立资源端提供，通过 SDK 接入作答流程。

## GitHub Pages 演示

在线演示无需登录，可切换学生和教师身份，体验发布样例作业、作答、交卷和批改。演示使用虚构数据，改动保存在当前标签页，刷新会恢复样例。 [在线演示](https://wd-fz.github.io/Banira/)

低性能设备可直接打开极简入口。正式服务和本地构建使用 `/lite.html`。 [极简 HTML 演示](https://wd-fz.github.io/Banira/lite.html)

在本地查看 Pages 构建时，从仓库根目录运行以下命令，然后打开 `http://localhost:4173/Banira/`。

```sh
npm --prefix frontend ci
npm --prefix frontend run build:pages
npm --prefix frontend run preview:pages
```

推送到 `main` 会由 GitHub Actions 构建并发布 `frontend/dist-pages/`。也可在 Actions 中手动运行 **Deploy Banira demo to Pages**。 [部署工作流](.github/workflows/pages.yml)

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
uv run --directory backend ruff check .
uv run --directory backend pytest -q -s
npm --prefix sdk run typecheck
npm --prefix sdk run build
npm --prefix sdk test
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
npm --prefix frontend exec -- playwright install chromium
python examples/package_html.py
npm --prefix frontend test
```

后端测试默认使用临时 SQLite；设置 `BANIRA_TEST_DATABASE_URL=postgresql://…` 后同一套测试在 PostgreSQL 上运行（会清空该库的 public schema，请用专门的测试库）。Playwright 启动真实主站、独立 HTML 资源服务与临时 SQLite。可设置 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 使用本地 Chromium。

## 文档

- 师生操作流程见 [使用指南](docs/usage.md)。
- 部署到 Linux 服务器的一步步教程见 [deploy/README.md](deploy/README.md)，配套的 systemd、Caddy 和配置模板都在 `deploy/` 中。
- 两个 Origin、存储权限和恢复流程见 [部署与运维](docs/deployment.md)。
- 作业格式与浏览器桥接见 [HWF v1](specifications/hwf-v1.md) 和 [Homework SDK](sdk/README.md)。
- HTTP 契约见 [OpenAPI](specifications/openapi.json)，验证结果见 [实现报告](docs/implementation-report.md)。
- 多引擎接入点和后续开发候选见 [Claude 交接](docs/claude-handoff.md)。
