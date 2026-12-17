# 教师本地 MCP 使用指南

Banira MCP 在教师电脑上运行。客户端通过标准输入输出（stdio）调用它，它通过 HTTPS 访问学校主站的教师接口。学校服务器无需安装 MCP、开放新端口或提供数据库账号。可以直接连接 Banira v0.8.1。GitHub Pages 演示没有真实账号，无法连接。

**先确认数据可以交给谁。** 本地运行 MCP 只决定连接程序的位置。客户端使用云端模型时，工具结果可能发到云端，包括学生姓名、答卷、成绩和未公开的题目。涉及真实学生时，应使用学校批准的客户端和模型。不得让模型代为操作终端、领取密码或自行批准工具请求。不要给不受信任的客户端读取个人目录的权限。

## 第一次连接

1. 在自己的电脑安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，重开终端。Windows 可使用 PowerShell。若学校已发放安装包，可直接使用下方的本地安装方法。
2. 安装工具。uv 可以管理所需的 Python，不影响学校部署主机。

   ```sh
   uv tool install --python 3.12 "banira-teacher-mcp @ https://github.com/wd-fz/Banira/archive/refs/heads/main.zip#subdirectory=teacher-mcp"
   ```

   如果提示找不到命令，运行 `uv tool update-shell` 后重开终端。要固定版本，可将 `refs/heads/main` 替换为学校审核过的完整 Git 提交编号。

3. 运行 `banira-mcp login`。按提示输入学校的主站地址、教师账号和密码。输入密码时屏幕不显示字符。地址示例为 `https://homework.school.example:8443`，不要带 `/teacher`、资源域或运维后台路径。初次登录要求改密时，先在网页完成。自建 CA 需由学校提供可信的 PEM 格式根证书。

   ```sh
   banira-mcp login https://homework.school.example:8443 --ca "school-root.crt"
   banira-mcp status
   ```

   证书内容保存在本机登录记录中。更换根证书后需重新登录。仅本机开发服务允许 HTTP 回环地址，例如 `http://127.0.0.1:5000`。客户端不会跟随重定向，也不会自动继承系统代理环境变量。

4. 先运行 `banira-mcp config`，将生成的配置放进自己的客户端。配置包含本机可执行文件的绝对路径和启动参数，不包含密码或会话。已有其他服务时只合并 `banira` 这一项。切勿把学校账号、Cookie 或主站密码加入配置。
   - **Claude Desktop** 可在设置里的开发者页面打开本地 MCP 配置，将 `banira` 合并到 `mcpServers`，保存后重新启动客户端。
   - **VS Code** 可运行命令面板中的 `MCP: Open User Configuration`，将 `banira` 项放入 `servers`，并在该项内添加 `"type": "stdio"`。使用个人配置，避免将本机路径提交到项目。
   - **其他客户端** 选择本地命令或 stdio，把生成的 `command` 作为程序路径，`args` 中每项作为独立参数。仅支持远程 URL 的客户端暂不适用。

5. 在客户端新建对话，先尝试「调用 Banira，告诉我最近有哪些作业待批改，只显示数量和作业名」。需要编辑时改用 `banira-mcp config --write` 生成配置并重启连接。无需手动运行 `serve`。

### 安装包和更新

仓库 Actions 的 **Teacher MCP** 流程提供名为 `banira-teacher-mcp` 的构建产物。解压后可执行以下命令。首次安装仍需要访问 Python 依赖源。学校也可以把与目标系统匹配的依赖 wheel 一并放入同一目录，使用 uv 的 `--offline --no-index --find-links .` 安装选项，并预装 Python 3.12。

```sh
uv tool install --python 3.12 ./banira_teacher_mcp-0.1.0-py3-none-any.whl
```

已经有完整仓库时，在仓库根目录执行 `uv tool install --python 3.12 ./teacher-mcp`。更新时给安装命令加 `--force --refresh`，重新生成配置。卸载前先执行 `banira-mcp logout`，再运行 `uv tool uninstall banira-teacher-mcp`。

## 控制权限

| 配置命令 | 客户端能做什么 |
| --- | --- |
| `banira-mcp config` | 可用 45 个教师查询、下载和预览操作，以及本地出题指南。只读也可能读取个人信息。 |
| `banira-mcp config --only dashboard,analytics,assignment_analytics` | 只提供指定教师工具及本地指南，适用于只做汇总或工具数量受限的客户端。 |
| `banira-mcp config --write` | 启用全部 89 个教师操作和出题指南。创建班级、创建题目、编辑草稿、组卷、导入草稿和暂存表格等会直接生效。 |
| `banira-mcp config --write --terminal` | 同样允许写入，重要操作统一转到本机终端核对。适合共用工作站上的独立教师系统账号。 |

`--only` 可与 `--write` 组合，名称用英文逗号分隔。服务端会再次检查允许列表。工具名称见 [完整清单](../teacher-mcp/banira_mcp/catalog.py)。学生、管理、运维、修改个人密码、任意网址请求或执行本机命令都没有开放为教师工具。

**确认发布、改分和账号操作。** 重要写入会通过 MCP 客户端弹出确认表单。核对学校、账号、操作对象和参数，确认后才会执行。发布时能看到作业版本、班级和截止时间，改分时能看到学生与作业名。不同意时取消即可。表单两分钟内未确认会中止。

客户端不支持表单、选择终端确认、内容过长或下载需要再次验证密码的工作簿时，工具将返回 `pending: true` 和 `executed: false`。这表示请求尚未执行。请本人在终端运行返回的 `banira-mcp approve 编号`，核对后输入 `YES`，其他输入取消。编号十分钟内有效，绑定本次登录，只能消费一次。结果在终端显示，随后可以让助手重新查询。网络中断时先查实际状态，避免重复发布。

**登录与退出。** 仅使用教师本人已有权限。学校原有的班级归属、会话撤销、CSRF、批改修订和人数核对继续生效。一个系统用户同时使用一个教师会话。默认登录有效期 12 小时，过期后运行 `banira-mcp login` 并重启客户端连接。切换账号时旧连接拒绝继续工作。退出使用 `banira-mcp logout`，注销服务端会话、清理本机登录及待办和暂存文件。如果断网时退出，本机记录仍会清除，服务器端可能需要等会话过期或由学校撤销。

## 可以直接发给助手的指令

- **备课**　「用 authoring_guide 里的格式，出两道 for 循环填空题和一道完整编程题。每题附解析，测例覆盖边界输入。先保存并校验草稿，不要发布。」
- **发布**　「把刚确认的版本预览给高一 1 班和 2 班，告诉我去重人数，默认无截止时间。等我核对再发布。」使用 `preview_publication` 的 `audienceCount` 填入 `publish_assignment.expectedAudienceCount`。定时发布建议写明时区，例如 `2027-09-01T08:00:00+08:00`。
- **批改**　「只找这份作业中待复核的编程题，按评分点逐题给建议。不要运行学生代码，不要先保存分数。」Banira 用 100 个计分单位表示 1 分。写入前先读取最新答卷和修订号，冲突时重新核对。
- **学情**　「汇总本次作业的提交率、平均分、错得最多的三题，给下节课安排十分钟讲评。不要列出姓名。」`analytics` 默认只返回班级、作业汇总。需要个人记录时请明确范围。
- **课堂互动**　「从私人题库选择三道判断题，给高一 1 班创建随堂测验，每题 30 秒。先让我确认，再开始。投影只用匿名结果。」
- **名单**　「用我给的文件编号预览全校学生导入，列出无效行原因，等我核对后再提交。」
- **学校 AI 服务**　`generate_questions` 使用学校已配置的服务，材料可能发送给学校配置的模型。未启用时可由本地客户端生成 HWF 草稿，照常通过 Banira 校验。

支持 MCP 提示词的客户端可直接选择 `prepare_homework`、`review_submissions`、`learning_report`、`run_quiz`。还提供两版 HWF 规范和一份原生作业示例资源。

## 文件与隐私

- **导入**　在终端执行 `banira-mcp stage "作业.json"`，把输出的文件编号交给助手。接受 JSON、HTML、ZIP、CSV、XLSX 常规文件，暂存上限 20 MiB，服务端会继续检查格式和各类大小限制。HTML 与题目 JSON 分别暂存，提供 `file` 和 `questionsFile`。工具无法自行传入本机路径读取文件。
- **导出**　附件写入用户目录下的 `.banira-mcp/downloads`，模型只收到文件名、字节数和 SHA-256。大表可通过 `create_export`、`get_export`、`download_export` 生成和领取。领取需要教师在终端再次输入密码。
- **学生凭证**　若接口返回临时密码，模型只收到一次性领取命令。请在私密终端执行 `banira-mcp credentials 编号`，确认已保存后清除终端显示。凭证只能由同一主站同一账号领取。下载文件和未领取凭证在退出后保留，请妥善保管并按学校规定清理。
- **本地数据**　会话、凭证、待确认操作在个人目录 `.banira-mcp` 下。Windows 使用当前用户的 DPAPI 保护这些记录，其他系统目录权限为 0700，文件为 0600。暂存原件与导出文件保留原格式。不要在多个教师共用的系统账号上使用。
- **大班级查询**　普通列表支持 `page` 和 `pageSize`。可用 `select` 选择 JSON Pointer 路径，例如 `/rows/items`。学情查询可传 `{"select":"/overview/assignments","window":{"offset":0,"limit":10}}`。单次工具输出限制 60,000 字符，若超出请缩小范围。避免将不相关的个人信息送入模型上下文。

## 故障排查

| 现象 | 处理方法 |
| --- | --- |
| 连接关闭、没有工具 | 在教师电脑运行 `banira-mcp status` 检查登录，重新复制配置并重启客户端。不要把服务地址当成 MCP URL。 |
| 证书错误 | 确认主站主机名与证书一致，用学校提供的 CA 文件重新登录。请勿关闭证书校验。 |
| 拒绝访问或 404 | 确认登录的是教师账号，目标班级、版本或答卷属于本人，服务版本支持该功能。 |
| 没有写入工具 | 检查配置中是否启用了 `--write` 或限制了 `--only`。 |
| 请求待确认 | 查看终端命令。若客户端不显示表单，使用 `--terminal` 重新生成配置。 |
| 已退出却仍有文件 | 导出文件和未领取凭证独立保留。卸载工具不会自动清空个人数据目录。 |
