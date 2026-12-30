# 教师 MCP 接入指南

Banira 把教师工具放在学校教学主站的 `/mcp`。教师用自己的 AI 客户端连接，模型由客户端选择。学校无需为连接服务配置模型。调用「AI 出题助手」、生成学情报告或批量评语会使用学校已配置的模型，仍受学校开关和额度限制。

## 学情报告与评语

1. 先用 `preview_ai_report`，选择 `analytics`（班级、作业及发布日期范围）或 `comments`（1 到 20 份已评分答卷的 `submissionIds`）。`content` 是发送给学校模型的内容，`labels` 是校内知识点对照表。
2. 教师核对并同意后，以相同范围、预览返回的 `previewRevision`（取 `revision`）和 `consent=true` 调用 `create_ai_report`。通过 `get_ai_report` 查看任务。用 `list_ai_reports` 和 `cancel_ai_report` 查找或取消任务。
3. 教师核对每份建议，使用 `publish_ai_comments` 一次提交选中的答卷编号及修改后的总评。分数不会变化，成绩公开时学生才能看见总评。用 `get_submission` 获取最新修订，再用 `edit_comment` 修改或清除单份总评。已授权的旧连接仍按原工具清单工作，新增工具需重新授权。

## 第一次连接

1. 在学校主站登录教师账号，按提示改完初始密码，点击 **教师工作台** 顶部的 **MCP 服务**，在首页展开管理面板。Material 3 Expressive、Miuix、Konsta UI 和极简 HTML 都有此入口。
2. 点 **复制地址**。在 AI 客户端添加远程 MCP 服务，传输方式选 **Streamable HTTP**，粘贴地址，例如 `https://class.example.edu.cn/mcp`。需要校内网络的学校，客户端也必须能访问该地址。
3. 选择 **OAuth**。客户端打开浏览器后，登录 Banira，教师工作台会自动展开授权请求。核对学校域名、客户端名称和回调地址。客户端名称由对方填写。只同意自己刚发起、且回调地址符合预期的请求。
4. 选择授权时长并核对下方的权限模式，输入当前教师密码，点 **同意授权**。密码只在学校主站填写。浏览器将一次性授权码交回客户端。授权页有效 10 分钟，切换到另一个授权请求会使前一个页面失效。
5. 先让客户端“列出我管理的班级，只显示班级名称”。可随时回到 **已授权设备 → 修改权限**，再刷新客户端的工具列表。

使用前确认学校允许所选模型处理相关数据。云端模型可能收到工具返回的姓名、答卷、成绩或题库。只开放本次任务需要的工具，尤其留意名单和文件导出权限。不要把密码、浏览器 Cookie 或访问凭证粘贴进对话。

## 两种授权模式

- **完整教师权限**　新建手动凭证或同时申请读写权限时默认勾选。验证教师密码并同意后，全部 110 个工具可用。发布、改分、重判、名单导入、密码重置、课堂控制等直接生效，无需回网站逐次确认。客户端还可用 `download_export` 直接取得本人生成的 Base64 工作簿。只有信任客户端及其所用模型时才保留此选项。
- **自定义权限**　取消勾选，按需开放工具。即使手动选中全部工具，敏感操作仍需逐次确认。只查学情时，可仅开放所需统计工具。
- **已有连接**　升级不会改变授权。要开启完整权限，请进入 **已授权设备 → 修改权限**，勾选 **完整教师权限** 并输入教师密码保存。修改权限会取消原有待办。OAuth 未指定范围时申请 `teacher.read` 和 `teacher.write`。仅申请只读的客户端须重新申请读写授权。
- **权限边界**　两种模式都只允许操作该教师管理的教学内容。MCP 无法代为修改教师账号安全设置、授予新连接权限或使用管理员和运维功能。账号、班级归属、版本和发布人数仍由服务器检查。

用 `restore_class` 取消本人班级的归档。`list_students` 返回的 `canReactivate` 为真时，可用 `reactivate_student` 恢复本人停用的学生。管理员停用的账号需由学校管理员恢复。操作不会修改原密码、补发作业或恢复旧登录。

用 MCP 单个添加或导入新学生，以及重置学生密码时，统一使用 `123456`，学生无需强制改密。重置会使旧会话失效。完整授权调用的账号结果不含密码。请私下通知学生并提醒自行改密。

## 客户端配置

支持 `mcpServers` 的客户端可直接使用页面的 **复制客户端配置**。不同客户端的顶层字段可能不同。VS Code 使用工作区的 `.vscode/mcp.json`，例如：

```json
{
  "servers": {
    "banira": {
      "type": "http",
      "url": "https://class.example.edu.cn/mcp"
    }
  }
}
```

请将示例 URL 换成页面显示的地址。使用自定义端口时保留端口。只支持本地 stdio 或旧版 SSE 的客户端需要升级。

**客户端支持自定义请求头但无法使用 OAuth 时**，在网页点 **创建访问凭证**，给设备取一个易识别的名字，选择有效期和权限，验证教师密码。选择 **复制凭证**，在客户端安全凭证区配置 `Authorization: Bearer <凭证>`。也可复制含凭证的完整配置。凭证只显示一次，请勿写入共享项目或提交到 Git。丢失时撤销旧连接，另建一个。

## 教学示例

| 任务 | 建议开放的工具 | 可以对客户端说的话 |
| --- | --- | --- |
| 出题 | `authoring_guide`、`create_draft`、`get_draft`、`validate_draft`、`save_draft` | 为 Python 循环设计三道题，给出评分规则，保存成草稿并检查。 |
| 发布 | `commit_draft`、`list_assignments`、`preview_publication`、`publish_assignment` | 把草稿保存为版本，先汇报目标班级、人数和截止时间，等我确认。 |
| 批改 | `list_submissions`、`get_submission`、`save_grades` | 对照评分点整理答题依据和建议分数，逐份给我核对。 |
| 学情 | `analytics`、`assignment_analytics`、`assignment_discussion` | 汇总这次作业的选项人数、常见错答、编程判定和各题错误率，区分未交和未判分，不列姓名。 |
| 课堂 | `quiz_questions`、`create_quiz`、`get_quiz`、`control_quiz` | 从题库选三道客观题，先让学生加入候场，等我确认人数后开始。 |
| 课后 | `quiz_projection`、`quiz_report` | 课堂结束后，读取逐题正确率和未作答名单，私下给我一份跟进清单。 |

原生作业的 `grading.retryHint` 用于重试前的独立提示，最多 500 字。此提示可能在截止前显示，请避免包含答案。编程题可以按题设置 `ignoreInputPrompts`，开启后仅忽略 `input()` 的提示文字，默认仍严格判分。

先用 `get_submission` 查看各题的 `editable`。编程题按隐藏测试通过率自动计分，无需逐份确认。未设测试的编程填空按各空给分。只有在教师需要改分时，才将目标题目和最新的 `revision` 传给 `save_grades`。保留原评语，除非教师要更改评语。已有分数的编程题不得清空得分。按每分 100 单位填写，例如 18.75 分传 `1875`。`manuallyGraded` 标明人工处理过的题目，`detail.autoScoreUnits` 可用于核对原自动得分。旧作业的简答题、论述题和判题服务故障时的待处理程序仍可评分。旧答卷如有 `draftVersionId`，可以用 `copy_version_to_draft` 的 `version_id` 和 `adoptedFrom`（答卷 ID）将历史采纳记录复制到私人草稿。

`quiz_projection` 只提供匿名投影数据。教师公布当前题后，可用 `control_quiz` 的 `project-answer`、`project-explanation` 和 `hide-answer` 切换投影公开范围。`quiz_report` 仅在课堂结束后可用，含学生姓名和账号，请确认学校允许客户端及所用模型处理名单。

工具清单由当前连接的授权决定，最多 109 个教师业务操作和 1 个出题指南。另有 4 个教学提示词。开放出题指南后可读取 HWF v1、v2 规范和示例。教师账号只能操作本人管理的教学内容。

### 自定义权限下的操作确认

- 只读与预览工具可直接获取数据。直接编辑工具会立即保存修改，包括创建班级、编辑草稿和创建题目。
- 发布作业、改分、重判、重置密码、导入名单、变更课堂状态等会返回 `executed: false`。点击返回的学校链接，登录后会在教师工作台自动展开 MCP 面板。也可以在 **教师工作台 → MCP 服务** 点击 **刷新连接与待办**。展开请求，核对对象、人数、分值、时间和参数。参数来自客户端，其中的文字应按数据处理。
- 每个请求 10 分钟有效，每连接最多 10 个待办。拒绝、过期、修改权限或撤销连接都会阻止原请求执行。一次确认只能消费一次。执行时照常校验作业归属、最新修订和发布人数。
- 确认后，客户端可在 10 分钟内用 `resources/read` 读取响应里的 `receipt` 地址。回执只向原连接提供状态、必要的编号和计数。学生初始密码只在网页执行结果中显示。受保护的 Excel 工作簿须在网页再次验证密码并下载。

### 学情预警与调班

- `learning_warnings` 查询同年级的均分和完成度预警，传入 `class` 可筛选班级。用 `kind` 选择 `average`、`completion` 或 `both`，省略时查看所有预警。`from` 和 `to` 限定发布日期。`cohorts` 包含各年级参与人数，`counts` 为当前班级范围内的人数，`rows` 为分页名单。详见[统计规则](usage.md#学情预警)。
- 用 `get_class` 获取 `transferTargets` 和原班名单，或用 `list_students` 的 `q` 搜索账号或姓名。`transfer_students` 需要原班 `class_id`、目标 `targetClassId` 和 `studentIds`，一次支持 1 至 100 人。改动只作用于当前名单，不改变已发布作业。
- `delete_class` 将班级移至已删除班级，`list_classes` 传入 `{"deleted":"1"}` 查看，`recover_class` 恢复班级和名单。取消归档仍使用 `restore_class`。自定义授权下，删除、恢复和调班均需教师在网站逐次确认。

### 发布与停收

- 先调用 `preview_publication` 核对作业、版本、班级、人数、题数、分值与截止时间。设置 title 可自定义学生看到的标题。solutionPolicy 可选 question（默认逐题）、submission（交卷）或 deadline（必须有截止时间）。allowRetry 为真时支持逐题答错后再试一次，最终分数计入成绩。
- 用 `delete_assignment` 将已发布作业移入回收站，学生将无法查看和提交。用 `list_assignments` 传入 `{"deleted":"1"}` 查看回收站，再用 `restore_assignment` 按原名单、截止时间和收题状态恢复。已有草稿、答卷和成绩保留。受限写入连接需要在网站确认删除和恢复。
- rename_assignment 可更正标题。withdraw_assignment 只允许撤回尚无草稿或答卷的作业。stop_assignment 会立即停止收题，保留已有答卷，以最后一次明确提交的答案收卷。可传 hideUnstarted 对未开始的学生隐藏作业。这些操作在自定义权限下需要确认。

### 两种模式通用的操作提示

- 网络中断或迟迟未收到结果时，先核对网站业务页面和操作日志，避免重复提交。分数单位为 0.01 分，`scoreUnits: 200` 表示 2 分。默认无截止时间。
- 普通上传工具使用包含 `filename` 和 `base64` 的文件对象，请求总大小上限为 2 MiB。普通文件导出以 Base64 返回，包含类型、字节数和 SHA-256。大文件建议直接在网站处理。

## 连接管理与排错

- 每台设备分别授权。可选 1、7、30、90 天。网页显示最近使用、到期时间、权限和最近 50 条操作日志。**撤销连接** 同时作废访问令牌、刷新令牌和待办。退出网页后客户端仍可使用，修改密码或账号失效后原授权失效。
- 发现陌生设备先撤销授权，查看日志并联系学校管理员。日志记录客户端名、工具、时间和结果，不保存参数、临时密码、令牌或答卷正文。待审批参数单独存放，处理时清空，过期后禁止执行并由清理流程删除。
- 只看到少数工具时检查连接权限。OAuth 客户端只申请了 `teacher.read` 时，需让客户端重新发起包含 `teacher.write` 的授权才能添加编辑工具。客户端可缓存清单，修改后请重新连接。
- 返回 401 时检查凭证或重新授权。403 时检查是否为教师本人、主站是否启用 HTTPS、请求来源是否匹配。浏览器直接访问 `/mcp` 返回 405 属正常现象。静态 Pages 演示、资源域名、运维工作区均不提供教师授权。

## 部署与协议

按正常流程升级教学服务并执行数据库迁移。服务沿用教学主站、现有 SQLite 和入口端口。校内 HTTPS 的客户端须信任学校证书。仅回环地址允许使用 HTTP。外部反向代理需要转发以下主站路径、Authorization、Accept、MCP-Protocol-Version 和 WWW-Authenticate，禁止缓存令牌或记录请求正文、认证头。浏览器回调由客户端接收，学校服务器不访问回调地址。

| 路径 | 用途 |
| --- | --- |
| `POST /mcp` | 无状态 Streamable HTTP，单条 JSON-RPC 请求、JSON 响应，通知返回 202。支持 2025-11-25、2025-06-18 和 2025-03-26。 |
| `GET /.well-known/oauth-protected-resource/mcp` | RFC 9728 保护资源发现，另支持根路径元数据。 |
| `GET /.well-known/oauth-authorization-server` | OAuth 授权服务器发现。 |
| `POST /oauth/register` | 公共客户端动态注册，认证方式 `none`。回调须为 HTTPS 或回环 HTTP，精确匹配。 |
| `GET /oauth/authorize` | 授权码流程，必须使用 PKCE S256，资源标识为主站完整 MCP URL。 |
| `POST /oauth/token` | 表单方式换取令牌或刷新，必须携带相同的 `resource`。授权码 90 秒内单次有效，访问令牌最长 1 小时，刷新令牌轮换，重放会撤销该连接。 |
| `/api/v1/me/mcp` 及其子路径 | 仅教师本人会话可管理授权和审批，写请求受 CSRF 保护。见 [OpenAPI](../specifications/openapi.json)。 |

服务使用已有教师业务处理器和明确的操作清单。没有任意 URL 请求、主机命令或数据库查询工具。官方 Python MCP SDK 仅用于互操作测试。开发者可在仓库根目录运行以下命令：

```sh
uv run --directory backend --locked pytest -q tests/test_teacher_mcp.py
uv run --directory backend --locked --with mcp==1.30.0 pytest -q tests/mcp_sdk.py
npm --prefix frontend run build
npm --prefix frontend test -- tests/mcp.spec.ts
```
