# Banira 下一阶段完整开发计划

> 建议存放于仓库 `docs/next-stage-plan.md`，供 Codex Cloud / Claude Code 分阶段实施。本文是拟实施规范，不代表功能已实现。基线：2026-12-04 核查的 `main`，提交 `bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd`。所有新增表名、路由、配置名、版本号与性能指标均为设计提案；实施前核对现有命名、依赖 API 和迁移头。

## 实施记录

P0 的 SQLite、PostgreSQL、Playwright 和双 Origin Release 试部署已通过。迁移 `24b174a75db3` 增加任务表，降级会移除该表。worker 通过短事务认领任务，租约到期可接管。 [P0 PR](https://github.com/wd-fz/Banira/pull/13) · [Release 试部署](https://github.com/wd-fz/Banira/actions/runs/47259831453)

P1 增加 Markdown、MathML、可视化草稿、私人题库和组卷。SQLite、PostgreSQL 和浏览器 CI 通过。极简界面以纯文本显示富文本。 [P1 PR](https://github.com/wd-fz/Banira/pull/14)

P2 增加按需加载的 CodeMirror、独立资源站试运行和后台判分。正式答卷和队列任务一起提交，成绩按判分代数保留历史。已验证部分得分、幂等收据、人工优先、运行时失败转复核和重判。迁移 `8a954b10c2f4`，校内设备与并发判分验收在 P7 记录。 [P2 PR](https://github.com/wd-fz/Banira/pull/15)

P3 增加定时与补发、Excel 预览和班级/作业导出、管理员及备份。迁移从 `bb3917cb55ad` 到 `c4348e57b1df`。SQLite 与 PostgreSQL CI 验证了用户关联、班级、已有答卷、后台备份及新工作表。P7 补齐学情、知识点和私人题库的后台 Excel 导出、限额和密码确认。 [P3 PR](https://github.com/wd-fz/Banira/pull/16)

P4 增加错题本和独立练习、匿名离线页和个人设备恢复。浏览器验证了断网期间保留作答、重连同步、关闭标签页后恢复、退出后跨账号清理和静态缓存范围。数据迁移 `ca3eb1459a0e`。 [P4 PR](https://github.com/wd-fz/Banira/pull/17)

P5 使用 REST 写入与自适应短轮询。作答窗口由服务器计时，投影仅显示聚合，少于五份作答时隐藏分布。SQLite、PostgreSQL 和浏览器 CI 通过。迁移 `ad705e8edc78`。 [P5 PR](https://github.com/wd-fz/Banira/pull/18)

P6 增加默认关闭的出题和学习助手。教师逐题审核后存为草稿。学生可关闭助手、删除会话和使用普通解析。模型请求使用已有 worker，仅发送获准的有限字段。迁移 `e3f65bb4c62e`。Pages 始终关闭 AI。真实模型验收由学校审批后使用合成输入完成。 [P6 PR](https://github.com/wd-fz/Banira/pull/19) · [部署配置](deployment.md#可选-ai-服务)

P7 增加后台 Excel 导出与独立判分子进程，完成旧版合成数据恢复及升级、四界面编程作答、120 人提交、两场独立课堂和 1,000 行 Excel 预览。迁移 `f6b52cc025b0`。实测环境、耗时及校内待验收项见实现报告。 [P7 PR](https://github.com/wd-fz/Banira/pull/20) · [实现报告](implementation-report.md#下一阶段验证)

代码审查补充了任务回写恢复、草稿来源的测试、输出超限判分、密码确认限速、多窗口离线作答、课堂课后公布、AI 审核与有限历史、导出预算及 worker 宿主限制。真实模型和学校部署按现场验收清单进行。

## 0. 开发目标与决策

将 Banira 从高中信息技术作业平台扩展为兼具出题、练习、编程、随堂互动与可选 AI 的校内部署教学平台。不是通用 LMS，不重写现有前后端，不要求外部云服务。

本阶段必须完成用户指定的 13 项：可视化作业编辑器、独立题库与随机组卷、完整 Python 编程题、CodeMirror 在线编辑器、作业补发与定时发布、Excel 批量导入导出、错题本与专项练习、实时课堂测验、Markdown / LaTeX、PWA 与断网草稿恢复、Web 管理后台、AI 出题助手、AI 学习助手。

### 0.1 不可破坏的约束

- 保留 Vue 3 + TypeScript + Vite + Pinia、Flask + SQLAlchemy + Alembic、SQLite 与 PostgreSQL 双支持；不为新功能迁移框架。
- 保留 MD3E（m3ui-vue）、Miuix（miuix-vue）、iOS（Konsta UI）和独立极简 HTML 入口。前三种共用页面、业务状态、控制器和适配组件；极简入口必须能完成核心师生流程，复杂编辑允许简化为原生表单/文本编辑，不引入重型 UI。AI 聊天等可用纯文本交互，不能因极简模式绕开限制。
- 生产环境默认内网可运行；AI、在线依赖下载不是核心业务的必要条件。全部运行时字体、脚本、数学渲染、编辑器资源随发布包分发。保留 GitHub Pages 演示，纯虚构数据，禁止连接真实 AI 密钥或生产接口。
- 保留已发布版本、题目 ID、评分历史、已冻结名单和唯一正式交卷约束；新增功能不得覆写旧成绩。旧 HWF v1 原样可导入、预览、判分、导出；已移除的简答/论述题不恢复为新导入题型，历史版本仍可用。
- 所有学生接口按服务器端对象授权，标准答案、隐藏用例及未获准公开的解析不能进入学生响应、HTML 资源端、离线缓存、日志或 AI 上下文。
- 新功能以小 PR/可独立回滚的迁移交付。每阶段通过测试再进入依赖阶段；新 API 更新 OpenAPI、前端控制器、真实服务、Demo 和必要的极简入口。
- 不在 Codex Cloud 中处理真实学生名单、答卷、学校密码或生产密钥。测试一律使用合成数据。

### 0.2 建议技术增量（先验证兼容性，锁定实际版本）

| 范围 | 方案 |
|---|---|
| 编辑器 | CodeMirror 6，按需加载 Python 语法扩展；原生 textarea 回退 |
| 富文本 | markdown-it（禁用原始 HTML）+ KaTeX（trust=false）+ 安全输出过滤（如 DOMPurify）；本地字体 |
| Excel | openpyxl 读取/写入 .xlsx；复用 CSV 服务层；严格限制文件和解压大小 |
| 离线 | Service Worker + Web App Manifest + IndexedDB；可采用 vite-plugin-pwa/Workbox 生成静态资源清单，业务缓存策略自行控制 |
| 定时/判分/AI | 持久化数据库任务队列及独立 worker；系统部署增加服务；不在每个 WSGI worker 启动调度线程 |
| 实时课堂 | REST 写入 + SSE 状态通知 + 自适应轮询回退，先不引入 Redis/WebSocket |
| AI | 后端 LLM Provider 接口，OpenAI 兼容 HTTP 或管理员配置的本地模型；默认关闭、按角色和场景授权 |

不指定未经验证的库最新版本；先用当前 Node 24、后端锁文件和 CI 做兼容性试验。新增依赖必须有许可审查、锁文件、离线构建产物验证和失败回退。

## 1. 源码基线与改造入口

| 已有模块/文件 | 当前事实及后续接入 |
|---|---|
| `backend/banira/models.py` | User 角色约束仅 teacher/student；Homework→Version→Question/AnswerKey/Asset；Assignment→AssignmentTarget/AssignmentStudent/AssignmentStudentClass；Draft、Submission、Answer、Grade、GradingLog、AuditLog。保留这些模型作为正式作业主链。 |
| `backend/banira/hwf.py`、`specifications/hwf-v1.schema.json` | 现有 JSON Schema 与 ZIP/HTML 导入验证，新增编辑器、题库、AI 必须共用验证入口。 |
| `backend/banira/scoring.py`、`sandbox.py` | 现有程序补全、标准输入输出比对和 WASM Python 3.12 沙箱；扩展新题型、评分任务及复核。 |
| `backend/banira/api/student.py` | 当前先判分，再进入写事务重检资格、deadline、revision、requestId/hash 和唯一提交。长任务改造须特别解决截止时刻及重复交卷。 |
| `backend/banira/api/teacher.py` | 现有发布预览、冻结名单、延长截止时间、评分、成绩 CSV；抽取发布业务供立即/定时/补发共用。 |
| `backend/banira/api/homework.py`、`storage.py` | 现有导入、版本和 WebDAV；复用安全资产存储、导入事务、私有规则。 |
| `backend/banira/auth.py`、`api/account.py`、`api/classes.py` | 会话撤销、角色/对象权限、账号与班级操作；扩展 admin 及 Excel，不能仅靠前端菜单隐藏。 |
| `backend/banira/analytics.py`、`queries.py` | 现有教师学情、知识点分析；保持正式统计口径，新增练习及课堂独立统计。 |
| `frontend/src/app/{models,controller,serviceController,router,api,draftSession}.ts` | 共用页面契约、真实接口、路由与草稿会话；新增功能遵循此结构。当前 draftSession 使用按用户/作业划分的 sessionStorage、8 小时有效期、修订冲突与提交快照。 |
| `frontend/src/ui/python/`、`views/student/ProgramInput.vue` | 浏览器 MicroPython/Pyodide Worker 已存在，完整代码编辑复用执行器。 |
| `frontend/src/ui/components/`、`ui/engines/`、`src/lite/` | 统一组件层、三套主题和独立低性能模式；保留 AppDialog 原生模态及现有玻璃/弹簧能力。 |
| `sdk/src/protocol.ts`、`htmlBridge.ts` | 维持 HTML iframe 隔离和主题桥接，扩展题型时更新 SDK 类型、能力握手与边界测试。 |
| `deploy/`、`.github/workflows/` | 已有 Compose、systemd、Release 构建、Pages、CI、备份恢复文档；增量纳入 worker、迁移、PWA、资源端及 AI 可选配置。 |

当前 HWF 分值使用整数 `scoreUnits`（100 单位=1 分），默认 200 题、答卷 2 MiB、文本答案 20,000 字符；现有编程沙箱文档限制 2 秒/用例、64 MiB 内存、64 KiB 输出。发布后评分规则固定，知识点是可变分析标签。继续保持这一差别：判分不可变、分析标签可审计修改；练习快照也不得反向修改正式版本。

## 2. 开发顺序与交付门槛

| 阶段 | 建议版本 | 功能与先决条件 | 完成标志 |
|---|---|---|---|
| P0 | 0.1.x | 基线回归、后台任务基础、HWF 扩展契约设计、四模式测试 | 原有师生完整链路不退化，迁移/备份可靠 |
| P1 | 0.2 | Markdown/LaTeX、可视化作业编辑器、题库/随机组卷 | 教师完全不写 JSON 也可创建、复用并发布合法作业 |
| P2 | 0.3 | CodeMirror、完整 Python、异步判分 | 断线/并发/截止前提交、沙箱异常、人工复核正确 |
| P3 | 0.4 | 补发、定时发布、Excel、Web 管理后台 | 名单扩展可追溯，计划发布可恢复，管理员权限隔离 |
| P4 | 0.5 | 错题本与专项练习、PWA 草稿恢复 | 练习成绩独立，离线内容和用户隐私受控 |
| P5 | 0.6 | 实时课堂测验 | 全班同步、服务端裁决、重连恢复，无个人公开排名 |
| P6 | 0.7 | AI 出题与学习助手 | 默认禁用，可审查、可限额、无泄露、无 AI 时仍可教学 |
| P7 | 1.0 候选 | 校园试运行、全量迁移回归、安全/容量验收 | 实际设备验证、发布、运维指南、可恢复备份 |

P1 与 P2 可并行开发界面部分，但新 HWF 契约应先冻结；P3 的任务服务依赖 P0；P4 的练习依赖题库和判分服务；P6 依赖编辑器、题库、练习和管理权限。不要把所有功能塞入一个不可审核的 PR。

## 3. P0：公共基础设施

### 3.1 任务与事务

建议新增 `background_jobs`：id、kind、dedupe_key、payload（仅内部 ID）、state、available_at、attempts、max_attempts、lease_owner、lease_until、last_error_code、created_at、updated_at。唯一约束 `(kind,dedupe_key)`，索引 `(state,available_at)`；状态 QUEUED/RUNNING/SUCCEEDED/FAILED/CANCELLED。数据库为事实来源；任务参数不含密码、明文密钥或完整答卷。业务写入与任务入队同一事务，任务执行在事务之外，结果以租约 fencing token/版本 CAS 回写。重启扫描过期 lease；可安全重试、超限进入人工处理。SQLite 用短 `BEGIN IMMEDIATE`/原有写锁助手；PostgreSQL 可用 `FOR UPDATE SKIP LOCKED`。外部调用、程序运行、等待 SSE 不持有写事务。

独立进程 `scripts/manage.py worker run`（拟名），支持 SIGTERM、健康信息、可控并发和每类任务公平限额；Compose/systemd 启动它。定时任务以数据库 UTC 时间/服务端时钟判断，支持故障恢复；前端永远不充当调度器。测试采用可注入时钟，不依赖 sleep 跨分钟等待。

### 3.2 数据契约与错误

沿用现有 `/api/v1`、camelCase JSON、分页、CSRF、`ApiError`、会话及 requestId。新增接口名称以下为提案。列表必须分页，最大页长沿用现有配置；所有写操作验证对象归属和输入，使用 409 处理 revision、重复请求及状态冲突；422 用于业务校验；429 用于限流；403/404 遵循现有权限约定。错误不能泄露私有答案或内部堆栈。OpenAPI 同步，生成脚本不得只改静态 JSON。

### 3.3 HWF v2 最小扩展

保留 `hwf-v1.schema.json`，新增 v2 schema 与按 schemaVersion 分派的校验；新类型 `programming_full` 和文本格式声明只允许 v2。v1 plain 字符串不被自动解析成 Markdown；允许显式将旧 native 版本复制为 v2 草稿，原版本不变。尽量复用原字段、整数分值和 Answer union（完整代码使用 string）。v2 HTML 原生互通需要 SDK 能力与协议兼容测试；本阶段不支持教师用可视化编辑器编辑任意 HTML 脚本，只支持现有导入及预览。若 v2 HTML 宿主/SDK 未实现新能力则明确拒绝相应导入，不能静默误判。

### 3.4 通用 UI/权限

所有业务使用统一组件入口；按需加载大型路由、KaTeX、CodeMirror、AI 页。保留主题切换中的路由、表单、草稿和编辑器光标（尽可能恢复）。增加统一的加载、空状态、失败重试与 403 页面。新管理角色需后端迁移、会话失效和全部角色判断审计。P0 先完成当前交接文档未完成的三引擎全流程、打开弹窗时切换、离线资源及教师未保存表单测试。

验收：原版数据库升级后完整师生 E2E；既有 v1 文件内容哈希不变；SQLite/PostgreSQL 迁移、备份恢复通过；多个 worker 不重复完成业务；worker 崩溃后租约恢复；前三主题和 lite 无绕权；CI 通过才开始功能开发。

## 4. 功能 01：Markdown / LaTeX 渲染（P1）

### 功能

教师可在题干、选项、说明、解析使用普通 Markdown、表格、列表、围栏代码、行内数学 `$...$` 与块数学 `$$...$$`；编辑器支持源码/预览。AI 生成内容也走同一渲染管线。代码题的程序代码和学生输入始终按文本处理。首期不支持原始 HTML、任意 JS、远程图片、任意 iframe 或自定义 LaTeX 宏文件；原有独立 HTML 作业机制保持不变。

### 实现

- v2 添加 `contentFormat: plain|markdown`、`explanationFormat`，选项继承或显式声明格式；description 同理。字段缺失一律 plain。数据库可利用 Question.public 存公开字段，解析格式增加独立元数据/私有字段；不能把解析移动至公开 JSON。
- 新增 `frontend/src/ui/components/RichContent.vue` 及共用解析服务，Markdown HTML 关闭，数学渲染 trust=false，限制宏扩展/长度/尺寸，输出过滤只允许所需 HTML/MathML 标签和安全属性；拒绝 javascript:、危险链接、外部追踪资源。不要对未清理 HTML 使用 v-html。公式错误保留原文并提示。
- 图片首期仅支持学校服务器管理的附件 ID（可放到后续小 PR），校验实际 MIME、尺寸、权限；不把 SVG 或任意 HTML 当可信图片。报告导出及 lite 保持可读：lite 可显示纯文本公式或局部加载数学渲染，不改变零 CSS 模式目标；报告可用同一安全渲染或转义文本。
- 数学符号与 Markdown 不影响答案匹配。现有 plain 题目不因 `*`、`<` 或 `$` 改变显示。

验收：四种界面可阅读题干；公式/中文/代码/长表格正确换行；坏公式不崩溃；恶意 HTML、链接、图片及宏不能执行或外连；v1 字符串原样呈现；截止前解析不出现在 API、缓存和导出报告中。

## 5. 功能 02：可视化作业编辑器（P1）

### 页面与交互

教师端“作业模板”新增“新建作业”“从版本复制为草稿”“编辑草稿”。桌面左侧题目导航、中央编辑、右侧学生预览/校验；移动端分步，lite 使用原生表单。支持题目增删复制、拖拽及键盘排序、题型切换确认、实时总分、知识点和解析、保存状态、导入/导出 HWF、字段级错误定位、发布前学生视角预览。编辑器不直接发布，先保存为不可变 Version，再走现有发布流程。

### 数据模型与接口

`HomeworkDraft(id,owner_id,homework_id?,base_version_id?,schema_version,document_json,revision,created_at,updated_at,archived_at)`；文档包含教师私有规则，严格教师所有者访问。草稿可不完整但限制结构和大小；创建 Version 时调用 HWF 全量校验、哈希及现有导入服务。在数据库事务中校验 revision 和幂等请求，生成新版本号，返回具体版本 ID；重复请求不重复建版本。草稿与 Version 分离，不修改已发布版本。附件有草稿引用/清理机制，版本冻结后不可替换。

拟 API：`GET/POST /teacher/homework-drafts`、`GET/PUT/DELETE /teacher/homework-drafts/{id}`、`POST .../{id}/validate`、`POST .../{id}/commit`、`GET .../{id}/export`、`POST .../from-version`。所有路径以 `/api/v1` 为前缀，下文略。写入使用 `baseRevision`，冲突返回当前版本并允许比较、另存，不静默覆盖。教师预览与实际作答共用题型渲染，但不得误调用学生正式提交接口。

### 题型编辑

- 单选：至少两个有效选项，一个正确；多选：现有 exact 判分与去重答案；判断：布尔值。
- 填空：每空 ID、多个可接受答案、分值、trim/caseSensitive；分值和等于满分。
- 程序补全：代码模板、占位符、空格规则、公开样例、隐藏用例、分值，复用原验证器。
- 完整程序：P2 加入；P1 对尚未支持类型给出明确提示，不产出无法判分的草稿版本。
- 全程以整数单位计算分值；禁止前端浮点累计误差。

验收：教师不写 JSON 完成现有五种题型并发布；HWF round-trip 语义相同；错误字段定位到题号；预览不泄露规则；同一草稿双窗口冲突可恢复；保存 200 题不丢失排序；拖拽有键盘替代；历史作业和标准答案不受新版影响；重复 commit 只生成一次版本。

## 6. 功能 03：独立题库与随机组卷（P1）

### 功能与存储

教师私人题库，按题型、知识点、章节、难度、关键字、状态过滤；从编辑器、历史原生作业或 AI 草稿收录题目，去重提示；支持复用、版本、归档、复制、批量标签。首期不开放跨教师共享，避免改变现有所有权边界，后续另行设计授权。

建议表：`BankQuestion(id,owner_id,title,current_revision_id,archived_at)`；`BankQuestionRevision(id,bank_question_id,version_no,schema_version,public_json,private_rule,explanation,knowledge_snapshot,difficulty,chapter,content_hash,created_at)`；`BankQuestionTag` 可索引标签；`QuestionOrigin(question_id,bank_revision_id)` 记录正式版本来源；`AssemblyRun(id,owner_id,rule_json,seed,algorithm_version,selected_revision_ids,draft_id,created_at)`。历史正式题只通过来源关联，不读取题库最新版替换旧规则。题库私有规则只返回教师授权 DTO，不能混入学生检索。

### 随机组卷规则

教师设置多个抽题组（题型、知识点包含/任一、难度范围、数量、每题分值可选）、禁止重复、固定种子可选。默认“一次组卷生成一份所有学生相同的试卷”，不做每人不同版本，以兼容当前 Assignment.version_id。服务器筛选合法候选后按稳定 ID 排序，使用保存的 seed 和版本化算法做可复现抽样；当组间候选重叠时以约束求解/匹配分配保证不重复，不能简单贪心误报缺题；候选不足时返回各组缺额，不放宽条件、不生成半张试卷。可预览、锁定个别题、重抽未锁定部分。分值覆盖需要按规则重分配或拒绝（填空/编程子分不能凭空按比例舍入）。保存最终选择及题目快照到 HomeworkDraft，最终走功能 02 commit。

拟 API：`/teacher/question-bank` GET/POST，`/{id}` GET/PATCH/DELETE（归档），`/{id}/revisions` GET/POST，`/import-version` POST；`/teacher/assemblies/preview` POST，`/teacher/assemblies` POST，`/{id}` GET。随机种子仅教师可见。

验收：相同候选快照、seed、算法版本得到同一组选题；重叠组正确分配且无重复；缺题提示准确；不同教师无法互读；题库修改/归档不影响已生成试卷；从历史题导入保留判分；组卷总分准确；随机规则与最终快照可追溯。

## 7. 功能 04：CodeMirror 在线编辑器（P2）

新增 `AppCodeEditor.vue`，使用 CodeMirror 6（Python 语法、行号、缩进、括号匹配、撤销/重做、搜索、只读、移动端及键盘操作），不以 Monaco 重型依赖作为默认。通过 `v-model` 与业务状态同步，支持多实例、中文输入法、粘贴、禁用状态、语言主题与系统减弱动画；主题切换使用 compartment/reconfigure 或安全重建并恢复 selection、scroll、undo（尽量保留）。代码编辑不依赖具体 UI 库，只使用现有主题 CSS tokens、AppButton/Notice；按路由/题型异步加载。原生模式/加载失败提供 textarea。不能把 CodeMirror DOM 当答案源。

复用 `frontend/src/ui/python/index.ts` 与 `python.worker.ts` 的执行服务，抽象 `ProgramRunner`（输入、运行、停止、标准输出、错误、耗时、公开样例比对）。独立 Worker 执行，超时终止、输出/输入限制、运行请求 ID 防止过期结果覆盖；默认 MicroPython，提示与服务器 CPython 的差异，可切换 Pyodide；运行环境不能访问主站会话、真实答卷或任意网络，WASM 运行时的 JS 桥接/网络/文件能力必须单独评估隔离，不能只依靠 Worker 即宣称安全。教师可用公开样例及授权的私有用例验证参考代码，不能让私有用例进入学生包。

验收：三主题切换保持代码、光标及草稿；lite 无编辑器依赖；输入法正常；死循环可停止；超过限制的输出被截断；离线已下载的运行时可运行，未下载时清楚提示；普通页面首屏不下载 CodeMirror 或 Pyodide；只读结果不能改变正式答卷。

## 8. 功能 05：完整 Python 编程题（P2）

### HWF v2 契约（提案）

```json
{
  "schemaVersion": 2,
  "renderer": "native",
  "title": "Python 循环练习",
  "questions": [{
    "id": "q1", "type": "programming_full", "content": "输入 n，输出 1 到 n 的和。",
    "contentFormat": "plain", "scoreUnits": 1000, "language": "python",
    "starterCode": "n = int(input())\n",
    "samples": [{"input":"5\n","output":"15\n"}],
    "grading": {
      "tests": [{"input":"10\n","output":"55\n","scoreUnits":500},{"input":"1\n","output":"1\n","scoreUnits":500}],
      "referenceCode": "n = int(input())\nprint(sum(range(1,n+1)))"
    }
  }]
}
```

规则：学生答案为源代码字符串，不是空格对象；初始代码不是标准答案；隐藏 tests 和参考代码仅私有；单文件、标准输入输出、无第三方依赖、无联网、无宿主文件。默认每题最多 10 个隐藏用例、20,000 字符代码、原答卷 2 MiB 上限，单用例 2 秒/64 MiB/64 KiB，任务整体超时和用户并发限额配置化。具体上限为初始提案，实施时统一进 schema、API 和 SDK。运行输出比较保持现有规则（逐行、忽略行尾空格与末尾空行），不引入任意教师自定义判题脚本。

### 正式提交：必须先持久化再判分

当前 `student.submit` 在写锁前同步判分，完整程序可能导致批量交卷长时间等待；不能直接扩大同步运行耗时。将新完整编程题（建议同一机制覆盖现有程序补全）改为持久化异步判分：

1. 服务端记录收到请求时间；在短事务内检查登录、归属、截止、revision、requestId/hash、唯一正式提交；时间裁决使用服务端接收且最终成功持久化的交卷，拒绝过期/冲突请求。禁止客户端自报时间绕过截止。保存不可变 Answer 快照、已知客观分、待判题状态和判分 job，提交事务后返回已接收凭证（建议 202）。
2. `Submission` 原有 PENDING_REVIEW/GRADED 需新增 PENDING_JUDGE（及必要异常展示）并更新 DB CheckConstraint、API/OpenAPI、列表统计、Demo、lite 和迁移；若用独立 judge 状态而保留旧枚举，也必须避免将待机器评分显示成待人工评分。纯客观题继续即时判分兼容原有行为。
3. worker 只读取冻结的 Version/AnswerKey/Answer，调用 `sandbox.py`；无长事务，按用例计算整数分。结果区分 AC/WA/RE/TLE/CE（语法错误可识别时）/MLE（仅当运行时能可靠识别）/SYSTEM_ERROR，未知资源异常不伪装成 MLE。隐藏用例只允许教师在权限范围内查看；学生截止后仅获准显示通过数量、总分、通用诊断和教师允许的参考解答。截止前继续遵守现行披露策略。
4. 事务回写时校验租约、判分代数、Grade.revision；教师人工复核优先，禁止迟到 worker 覆盖已人工锁定评分。系统错误不记成学生零分；可重试，超限进入 PENDING_REVIEW，记录原因。重判新一代任务保留前次结果和 GradingLog，默认不覆盖已人工调整的分数。
5. 成绩页通过短轮询查询现有 `/result` 或新增 `GET /student/assignments/{id}/receipt`，显示“已交卷，判分中”，网络重试复用 requestId 和同一 payload。无提交成功响应时以服务器记录为准，不能创建第二份提交。

### 沙箱和容量

复用已有 WASM 沙箱，但重新验证对完整不可信程序的内存/CPU/输出/进程/网络/宿主目录隔离；后端不得使用 `exec`/`eval` 或直接启动无隔离宿主 Python 执行学生代码。worker 以非特权账户运行，与主站密钥、数据库、资源端的执行权限分离；判分子进程只得到代码、当前用例、限额；设置任务总预算、队列公平性和速率限制，不能让一个学生阻塞全班。沙箱不可用时明确待复核，不伪造通过结果。尽量沿用现有安装、校验和 Release 离线资源。

验收：样例、边界、错误、超时、部分得分正确；空代码零分按规范处理；同一答卷并发请求只产生一次提交与一个有效判分任务；截止前成功接收、截止后完成判分不影响有效性；worker 重启恢复；人工复核不会被晚到任务覆盖；隐藏用例未出现在学生 API/HTML SDK/日志；旧补全题和历史简答兼容；SQLite 与 PostgreSQL 并发下无死锁或丢分。

## 9. 功能 06：作业补发与定时发布（P3）

### 补发

当前名单在发布时冻结。新增显式补发，仍不得自动把班级新增成员加入历史作业。教师在发布详情页点击“补发学生”，列出原目标班级中当前有效、尚未分配该作业的学生；支持多选、全选、预览新增人数及班级关系。首期不允许补发给其他班级或已归档班级，不撤回既有学生，不重置答卷。过截止时间禁止补发，教师若确需补发，应先通过现有流程延长全体截止时间并看到影响范围（后续再单独设计个人期限）。已公开过答案的作业不重新用于计分补发；为此新增不可逆 `solutions_released_at`/等价服务端状态，历史已过截止作业保守处理，避免延长期限重新隐藏已见答案。可复制新作业重新发布，但应提示答案已公开。

拟 API：`POST /teacher/assignments/{id}/supplement/preview`、`POST .../supplement`，请求 studentIds、requestId；服务器重检 assignment 归属、目标班、学生有效性、未截止、答案未公开；在一个事务中去重插入 AssignmentStudent 和 AssignmentStudentClass，补发审计记录包含操作人、时间、人数、目标 ID 及原作业版本。原分母保留历史变更记录，实时统计使用补发后的有效冻结名单，并显示补发时间，便于解释提交率变化。不得回写原发布时刻或已有成绩。

### 定时发布

新增 `ScheduledPublication(id,owner_id,version_id,title,class_ids,release_at,deadline_at,state,assignment_id?,revision,last_error_code,created_at,updated_at)`；状态 SCHEDULED/PUBLISHED/CANCELLED/FAILED，执行由 P0 worker 负责。独立于 Assignment：未到发布时间不生成学生可见正式作业。定时界面支持查看、编辑、取消、立即发布（再确认），修改仅限 SCHEDULED。使用明确时区或 ISO 8601 offset，存 UTC；截止必须晚于计划发布时间；执行时实际当前时刻仍早于截止，否则标为失败并要求教师重新安排，不悄悄延长。默认实际发布时冻结名单（预览时名单只是估算）；界面明确说明。归档班级、失效教师、版本不可用等条件导致任务失败，不自动扩大范围。

抽取现有 `publication_draft` 与 `publish` 的核心为共享服务，显式传递 actor/owner 和时间，worker 不伪造登录会话。完成任务时创建 Assignment、目标与学生快照，并写入 ScheduledPublication.assignment_id/状态同事务；唯一 job/计划引用约束保证重复执行不重复发布。取消和执行竞争用 CAS/锁裁决；已经发布不可取消为草稿。若 worker 延迟，教师看到计划和实际发布时间、告警和重试入口。

拟 API：`GET/POST /teacher/scheduled-publications`，`GET/PATCH /{id}`，`POST /{id}/cancel`、`POST /{id}/publish-now`、`POST /{id}/retry`。立即发布仍用现有接口或共用服务。

验收：新生补发后只新增一份资格，旧成绩和旧答卷不变；重复/并发补发无重复；跨班越权拒绝；过期及已公布答案的作业不能补发；定时作业提前一秒不可见，到时正确发布；服务停机跨越计划时间可恢复；两个 worker 只生成一份作业；取消与执行竞争可解释；计划过截止后进入失败；SQLite/PostgreSQL 与时区测试通过。

## 10. 功能 07：Excel 批量导入导出（P3）

### 导入

保留现有 UTF-8 CSV `username,displayName` 批量创建，增加 `.xlsx`，教师下载官方模板。第一版支持班级学生名单、题库/作业客观题及程序题模板（程序题用单独 tests/samples/blanks 工作表关联题目 ID，禁止把任意 Excel 公式当程序）；不支持 .xls、宏工作簿、外部链接、公式计算。使用 openpyxl 只读模式及文件预检，限制压缩/解压大小、工作表数、行列、单元格长度；拒绝超限、公式、外链、隐藏未声明工作表中的业务输入、重复表头、非法 ID/分值。保留账号前导零：模板将账号列设为文本，数值格式输入警告或拒绝，不擅自转换。对用户上传的文件不执行宏或公式。

拟 `POST /teacher/imports/preview`（kind、文件、classId 等）、`POST /teacher/imports/{id}/commit`、`GET /teacher/imports/{id}/errors`。预览返回行号、字段、错误码、待创建/冲突数量；预览产物短期保存、与当前教师及文件哈希绑定；正式写入时重新校验权限、唯一约束、revision，默认全部成功或不写入；允许用户显式选择“仅有效行”且结果可追溯。学生密码由服务器生成，初始密码仅成功操作当次显示或下载；不在后续错误报告/日志/普通成绩 Excel 保存明文凭据。保留原批量创建服务和会话撤销规则，不通过导入重置已有学生密码。

### 导出

支持班级名单（不含密码）、作业成绩（题目明细与汇总）、知识点统计、学情数据、题库私有导出。教师选择范围、字段、过滤条件，后端按权限和同一统计口径生成 `.xlsx`；既有 HTML 报告与 CSV 保留。冻结名单/评分版本作为导出快照，记录生成时间、满分、状态、口径；待判分不伪装成零分。单元格中任何以 `= + - @`、制表符或换行等危险前缀开始的用户文本均按安全文本写出（数值字段仍是数值），CSV 同样防公式注入。大文件进入后台任务、限额、到期清理，下载需再认证和对象授权，禁止公开持久链接。

拟 API：`GET /teacher/import-templates/{kind}`、`POST /teacher/exports`、`GET /teacher/exports/{id}`、`GET .../{id}/download`；既有成绩 export 可增加 format=xlsx 对小数据直接导出。

验收：中文姓名、前导零账号、重复用户名、缺列、公式、压缩炸弹和非法题型测试；预览不修改数据库；重复提交不重复创建；部分成功模式明确；成绩表与 UI/CSV 的筛选、人数、整数分一致；跨教师下载拒绝；敏感文件不被浏览器缓存；真实名单不进入测试仓库。

## 11. 功能 08：Web 管理后台（P3）

### 权限边界

新增 `admin` 系统管理员角色（现有 User ck_user_role 仅 teacher/student，需要 Alembic 迁移；SQLite batch alter 与 PostgreSQL 都验证）。独立后台 `/admin`，新增显式权限判断，不令 admin 自动继承教师答题、出题、批改权限。默认管理员可管理账号、系统状态和配置，但不直接浏览学生答卷正文或任意教师私有标准答案；紧急数据访问若确有业务需要，后续独立授权、理由和审计，不在本阶段开放。所有管理动作在服务器校验，隐藏导航不是权限机制。

首次管理员通过 CLI 创建，例如 `scripts/manage.py admin create`；不提供公开注册或默认密码。现有教师账号不自动提升。管理员可创建/停用/重置教师账号、查看学生和班级概况、撤销会话、配置功能开关、查看审计日志、后台任务和系统健康。密码重置采用现有临时密码及强制修改流程；角色/停用变更撤销会话；禁止停用或降级最后一个有效管理员，避免自锁。敏感操作要求近期认证并再次确认，所有修改记录 actor、目标、时间、理由、变更摘要（不记录密钥/密码）。

### 运维

后台首页：数据库类型、迁移版本、服务与 worker 心跳、沙箱可用、任务积压、磁盘空间、最近备份时间、当前发布版本（不暴露完整文件路径/连接串）。备份可触发预配置目标的后台任务，显示状态、校验及保留期限；禁止任意路径、任意 shell、直接 SQL、远程代码执行或 Web 恢复覆盖生产数据。恢复仍走现有受控 CLI；管理员可下载经授权的加密/受保护备份（默认不开启网页下载），保留独立设备的离线副本。日志仅结构化过滤输出、限制分页、保留时间；管理员不能删除审计日志来隐瞒操作。

系统设置：学校显示名称、时区（默认部署配置）、AI 启用与模型白名单、课堂限额、任务限额、离线策略等。`SystemSetting` 存非密钥配置与版本；密钥由环境变量或部署秘密管理，Web 只显示是否配置，不回显。新增 `AuditLog` 结构化摘要字段时保留旧记录。拟 API：`/admin/overview`、`/admin/users`、`/admin/users/{id}/reset-password|deactivate|revoke-sessions`、`/admin/settings` GET/PATCH、`/admin/jobs` GET、`/admin/jobs/{id}/retry` POST（限可安全重试类型）、`/admin/audit` GET、`/admin/backups` GET/POST。

验收：教师/学生访问后台 API 被拒绝；管理员无越权读答卷；新旧角色迁移、最后管理员保护、会话撤销、CSRF、近期认证、分页与审计；无明文密钥/凭据泄露；后台任务状态真实；备份、恢复演练和错误提示正确；lite 下可用核心账号与运维状态页，复杂图表可简化。

## 12. 功能 09：错题本与专项练习（P4）

### 数据与学生流程

新增“复习”导航。错题由正式已判分答案中 `scoreUnits < maxUnits` 的题目派生，必须遵守原作业的答案公开时间；未批改、正在判分、截止前的答卷不生成可暴露答案的错题详情。评分修订触发重新计算，避免教师改分后仍被标为错题。按知识点、题型、作业、最近失分筛选；显示自己的答案、得分、获准公开的正确答案/解析。历史题目引用冻结版本，不从题库最新版取答案。学生可标记收藏、已复习或掌握，支持重做、查看个人进步和练习记录。

建议 `ReviewItem(student_id,source_answer_id,status,review_count,last_reviewed_at,next_review_at?,updated_at)`，组合唯一；来源可通过原 Answer/Grade join 派生而非复制整份答卷。`PracticeSet(id,student_id,source,rule_json,created_at,status)`；`PracticeQuestion(id,set_id,position,source_question_id?,bank_revision_id?,public_snapshot,private_rule,explanation,max_units)`；`PracticeAttempt(id,set_id,student_id,request_id,payload_hash,submitted_at,state,score_units)` 与 `PracticeAnswer`。练习用独立表和复用评分服务，不写 Submission/Grade 正式链；可多次练习，每次唯一 requestId 幂等。题库中未公开的正式作业候选默认不可用于学生自助练习；专项题只能来自学生已有获准公开题目、教师明确标记为练习可用且不与仍未截止正式题共享规则/内容的版本、或单独审核的练习题。不得利用错题本间接获取活跃试卷答案。教师可关闭个人自助练习或限制范围。

### 推荐逻辑

先做可解释规则，不急于机器学习：按最近失分率、可用题数、距上次练习时间排序，展示“依据 N 道已判分题目”；样本太少显示数据不足，不作能力定性。错题优先、同知识点不同题其次、适量复习已掌握题。练习生成 5/10/20 题或可用数量，缺题明确提示；不要求连续打卡，不公开学生排名。练习提交后允许立即解析（仅练习授权内容）；完整编程题复用异步判分，任务类型与正式提交分开。

拟 API：`GET /student/review-items`、`PATCH /student/review-items/{id}`、`GET /student/practice/recommendations`、`POST /student/practice/sets`、`GET /student/practice/sets/{id}`、`POST .../{id}/attempts`、`GET /student/practice/attempts/{id}`。教师可增加练习题公开授权接口，所有筛选由后端实施。

验收：截止前错题本不会泄露；待判分无错误统计；教师改分后更新；学生只能查看本人数据；同知识点生成正确题型与数量；练习重做不改变正式分数/提交率/教师统计；可复现的练习快照；隐藏用例、参考代码披露遵循练习规则；样本不足时不编造结论；四模式完成一次复习。

## 13. 功能 10：PWA 与断网草稿恢复（P4）

### 核心取舍

学校有大量共享电脑，不能把所有学生数据持久写进浏览器。PWA 首期提供可安装主站外壳、离线静态资源、网络状态、断网期间继续已打开的作业并恢复草稿；正式提交必须在线成功经服务器确认，禁止后台偷偷自动交卷或修改截止时间。缓存不是授权，离线不开放新的作业或历史私密成绩。默认共享设备模式仅 sessionStorage/内存（沿用现有安全行为），个人设备显式启用持久草稿，明确本地风险、保留时限和一键清除。服务端可禁止持久草稿。无需为使用 PWA 启用个人设备模式。

### Service Worker

主站 HTTPS（开发 localhost），manifest 本地图标，service worker scope 限主站应用路径；Pages Demo 单独 scope/base，绝不注册到资源域或覆盖其他项目。cache-first 只缓存带 hash 的静态 JS/CSS/字体/本地 WASM；导航使用 network-first + 不含账号数据的离线外壳。API、认证、CSRF、私有导出、HTML 作业资源 URL、答案及解析、管理员页面、AI 内容一律不由 SW 持久缓存；明确对资源端及敏感响应 `Cache-Control: no-store`。不能缓存非 200/重定向或带用户数据的 HTML。更新采用提示式激活，不在作答/交卷/编辑过程中强行 reload，保留当前版本资产直到安全升级。离线 HTML iframe 首期仅保持已加载内容；刷新后资源端无法离线访问则明确提示，不试图突破独立 origin。

### 草稿存储改造

抽取 `DraftPersistence` 接口，保留 `sessionStorage` 实现，加 opt-in IndexedDB。记录键 `(deploymentId,userId,assignmentId,versionId)`；数据包括 revision、answers、dirty 标识、updatedAt、expiresAt、submitSnapshot（requestId/baseRevision/原快照）与格式版本。默认建议最长 8 小时且不跨账号暴露；不保存认证 token、密码、标准答案、隐藏 tests 或完整教师题库。加密若使用本地设备密钥，仅能降低部分静态存储风险，不能承诺防止共享浏览器用户或 XSS 读取；默认禁用跨会话持久草稿并严格清理。浏览器重开离线时不显示持久私有作业或草稿，必须在线重新确认同一账号及版本后才恢复；离线继续作答仅限当前已授权并打开的页面。登出、切换账号、收到停用/会话失效、提交成功、到期均清除相应数据；退出前若有未同步草稿显示确认与风险。过期/存储失败/容量不足明确提示，不能显示“已保存”。

复用 `draftSession.ts` 现有 baseRevision 与冲突机制：每次编辑先更新内存并异步写本地，继续按现有 10–15 秒节流请求；网络恢复先校验登录和作业版本，拉取服务器 revision；若不一致由学生选择本地/服务器（可选逐题合并，须明确冲突）；未确认前不覆盖。离线状态禁用正式提交按钮；若在线交卷时响应丢失，恢复后查询 receipt 或使用同一 requestId/hash 重试，不生成新 ID，不因本地显示失败放开编辑；已截止仍可保留本地未提交内容供学生临时查看，但不自动提交，按保留政策清除。跨标签页用 BroadcastChannel（可回退）提示草稿冲突，不作为安全边界。

验收：安装、离线外壳、断网期间答题、重连同步；断网关闭标签页后个人设备 opt-in 可经同账号联网确认恢复；共享电脑默认不持久保存；账号 B 不读 A 的 IndexedDB 业务记录；登出清理；服务端 revision 冲突明确；断线提交不重复；截止后不补交；SW 不缓存 API/私有响应；更新不强制打断答题；无缓存/私密模式也能在线使用；三主题/lite/Pages 范围正确。

## 14. 功能 11：实时课堂测验（P5）

### 教师与学生体验

教师从题库或作业模板选择题目，创建课堂测验；仅授权班级学生参与。首期支持单选、多选、判断、简短填空，不运行代码、不嵌入任意 HTML；每道题单独开放、关闭、公布结果，教师可手动推进或指定时间。学生登录后在“实时课堂”加入，不允许匿名外来者凭短码读取班级数据。教师可投影匿名答题人数和选项分布；开放期间默认只显示总参与数，不显示正确答案和分布以免影响答题。结束后显示匿名统计及个人结果，禁止公开姓名/排名，人数过少时不展示细粒度统计。课堂测验独立于正式作业；首期不计正式成绩、不调用 Submission 写接口。

### 数据及状态

`LiveQuiz(id,owner_id,title,state,version,created_at,started_at,ended_at)`；`LiveQuizTarget` 和 `LiveQuizParticipant` 在开始时冻结授权名单；`LiveQuizQuestion(id,quiz_id,position,source_revision_id?,public_snapshot,private_rule,max_units)`；`LiveRound(id,quiz_id,question_id,state,opens_at,closes_at,revealed_at,revision)`；`LiveResponse(round_id,student_id,answer,request_id,revision,received_at,score_units)`，唯一 `(round_id,student_id)`；`LiveEvent(id,quiz_id,event_type,revision,created_at)` 只存状态更新，不存敏感答案，按会话/角色投影。状态：LOBBY→ACTIVE→ENDED 或 CANCELLED；单轮 READY→OPEN→CLOSED→REVEALED。默认开放期间允许学生修改答案（最后一个合法 revision 生效），关闭后锁定；如选择一次作答模式，服务器唯一写入后拒绝修改。规则创建时固定。教师切题前必须关闭当前题；断线不暂停服务器倒计时；所有判定基于服务器时间，迟到拒绝。客户端以 serverNow 校正显示，不能自报提交时间。

### 通信

拟 `POST /teacher/live-quizzes`、`GET /teacher/live-quizzes/{id}`、`POST .../{id}/start|close|reveal|next|end|cancel`；`GET /student/live-quizzes`、`POST /student/live-quizzes/{id}/join`、`GET .../{id}/state`、`PUT .../{id}/rounds/{roundId}/response`。统一 `GET /live-quizzes/{id}/events` 按角色授权 SSE：仅推送事件序号/状态和角色安全聚合，不传隐藏答案、其他学生标识或未开放题干。使用 Last-Event-ID/单调版本重连，事件已过保留期则返回全量状态；heartbeat、代理超时、缓冲和断开清理。Flask WSGI 若 SSE 长连接占满线程，单独运行可控线程/独立实时服务或优先使用 1–3 秒抖动轮询，不能影响提交、登录及其他业务；无数据库连接或事务在等待事件时长期占用。服务端每次写操作仍由 REST/CSRF 完成。SSE 会话撤销后须及时断开，并在重连检查权限。

### 容量与验收

目标初始压力：120 学生同时加入、在 5 秒内作答及教师连续切题，模拟断线重连；SSE 不可用时轮询自动回退，课堂状态最终一致。以服务器接收并确认的请求为准，轮次截止边界、重复请求、旧 revision、过期事件和越权加入均测试。教师未公布时学生不能得到分布/答案；大屏无个人信息；同时开展两场班级互不串数据；会话停用及时生效；课堂结束后成绩不污染正式作业。实际校园网络和设备仍需实测，压力阈值见 P7。

## 15. 功能 12：AI 出题助手（P6）

### 产品定位

仅为教师生成可编辑 HWF 草稿，不直接进入正式题库或发布。教师输入知识点、题型数量、难度、分值、教材范围和语言；可选择现有题库中自己有权使用且允许传给模型的材料。默认只发送教师主动输入的教学需求，不发送真实学生姓名、成绩、名单、账号、答卷或生产密钥。模型输出经结构化 JSON Schema 校验、题型规则验证、总分检查、选项去重；完整 Python 参考程序与公开/隐藏用例在隔离沙箱中交叉验证，不能把 AI 生成代码当可信代码执行。教师逐题确认并可编辑；明确 AI 可能出错，题目审核通过才写 HomeworkDraft 或 BankQuestionRevision。禁止自动创建正式发布、覆盖题库或擅自改变标准答案。

### 后端设计

新增 `backend/banira/ai/`：Provider 协议（generate structured、chat/stream 可选）、配置验证、输入过滤、schema 修复（最多一次受控重试）、用量/配额、日志与审核服务。拟接口 `POST /teacher/ai/generations`、`GET /teacher/ai/generations/{id}`、`POST .../{id}/cancel`、`POST .../{id}/accept`（指定已审核题目，生成草稿或加入题库）；用 P0 worker 持久化任务，超时失败不阻塞作业核心 API。模型结构化输出视为不可信输入，HWF 验证失败则保留可审查错误但不能进入正式库。AI 不得调用有副作用的工具，不得执行模型输出的命令、URL 或访问其他学生数据。

建议 `AiJob(id,actor_id,purpose,provider_model,state,request_metadata,output_draft?,usage_input?,usage_output?,error_code,created_at,expires_at)`，`AiUsage` 记录聚合用量、成功与失败、不记录明文密钥和默认不保存 prompt/回复到通用日志；草稿和聊天内容采用独立短期保留和授权。管理员设置允许的模型、并发、日/月额度、最大输出和超时；密钥仅服务端部署环境。Provider URL 由可信管理员部署配置，禁止普通用户任意输入 URL；外连目的地白名单、HTTPS 或显式可信本地模型配置，限制重定向/SSRF，绝不传主站 Cookie 或内网凭据。AI 关闭时无外网请求。

验收：使用可控假 Provider 自动化测试结构正确/错误、超时、拒绝、额度用尽、恶意输出、模型不可用；真实 Provider 仅用合成题目手动验收，不在 CI 绑定付费密钥。生成草稿通过 HWF 验证，错误或不合理答案由教师审查；未确认前不发布；账号数据不出域；教师不能检索其他教师私有题库；AI 完全关闭仍可手工出题。

## 16. 功能 13：AI 学习助手（P6）

### 学习模式与使用边界

学生在已公开解析的错题、专项练习和独立学习页请求提示、解释概念、分析自己输入的代码错误、变式练习。默认采取逐步提示、鼓励独立尝试，支持“查看下一步”“再练一道”。不做心理诊断、能力贴标签、情感依赖型陪伴、学生画像外传或公开排名；内容适合中学生。AI 只是学习辅助，不能直接修改正式成绩、提交作业或代写考核答案。

正式作业默认禁用 AI；若后续允许教师开启提示，首期仍只提供经教师选择的静态提示，或明确与该考核题目无关的一般知识讲解，不让 AI 获得未截止题目标准答案、隐藏测试或教师私有解析。服务器按上下文类型授权，不以隐藏 AI 按钮实现限制。独立学习助手不得通过传入任意 assignmentId/questionId 获取隐藏信息；同学之间不能读取彼此聊天或答卷。学生自由输入本身可能包含个人信息，提交前告知模型处理范围，提供最少数据模式、关闭/清理入口，必要的安全过滤和年龄适宜防护。学校授权、服务商数据处理条款及隐私评估完成前默认关闭外部 AI；本地模型也须同样权限与内容安全。不得自动向外部发送完整学生答卷或个人档案。

### 上下文与实现

`AiConversation(id,student_id,context_kind,context_id?,created_at,expires_at)`、`AiMessage(id,conversation_id,role,content,created_at)`（仅保留必要学习消息，学校可缩短或关闭历史）。学生每次请求服务端重新验证会话与 context 资格；仅组装公开题干、该学生主动选择的答案片段、已获准公开的解析或公共课程资料，禁止直接将数据库对象、系统提示、隐私字段序列化到 prompt。隔离指令与不可信题目/文本；输出走功能 01 安全渲染。模型没有数据库工具、网络搜索、代码执行、任意 URL 获取权限；运行代码仍走既有明确的沙箱服务。流式输出可用 SSE/分块 HTTP，服务端限流、超时和取消；不适合中学生或不安全内容进行适当拦截与引导。不要用模型判断作为正式评分来源。

拟 API：`POST /student/ai/conversations`、`GET /student/ai/conversations/{id}`、`POST .../{id}/messages`（受控流）、`DELETE .../{id}`、`POST /student/ai/practice-drafts`（仅练习，不进正式库，规则检查后才可用；若无法可靠验证答案则不给自动判分，标为未验证示例）。聊天按账号隔离、明确 AI 标识，管理后台仅查看总量和运行状态，不默认查看学生聊天全文。前端设置中可关闭；AI 服务失败返回普通错题解析及静态学习资料，不影响练习。

验收：攻击式 prompt 不能从后端检索标准答案、其他账号、配置或测试用例；正式作业期间拒绝受限上下文；学生只能访问本人聊天；删除/到期清理生效；停用后请求终止或拒绝；限额及取消有效；错误/不当输出安全处理；AI 不参与正式成绩；关闭 AI 后所有非 AI 师生流程通过；数据出域测试只传明确允许字段。

## 17. 推荐目录结构与路由接入

以下目录为新增模块建议，不要求机械搬迁已有代码。优先抽取业务服务、减少重复，不创建无意义的框架层。

```text
backend/banira/
├── api/
│   ├── homework.py       # 复用导入及版本服务
│   ├── teacher.py        # 保留既有发布/成绩接口
│   ├── student.py        # 正式作答、提交收据
│   ├── editor.py          # 新：可视化草稿
│   ├── bank.py            # 新：题库与组卷
│   ├── schedule.py        # 新：定时与补发（也可并入 teacher.py）
│   ├── practice.py
│   ├── live.py
│   ├── spreadsheet.py
│   ├── admin.py
│   └── ai.py
├── services/              # 新：共享业务逻辑，不依赖 Flask request
│   ├── publications.py
│   ├── homework_versions.py
│   ├── assembly.py
│   ├── judging.py
│   ├── practice.py
│   └── live.py
├── jobs/                  # 新：持久任务、租约、worker
├── ai/                    # 新：provider、额度、安全上下文、输出验证
├── hwf.py
├── scoring.py
├── sandbox.py
└── models.py              # 可在模型增大后按域拆分，保持迁移表名稳定
frontend/src/
├── app/                   # 扩展 models/controller/serviceController/router/api
│   ├── draftSession.ts
│   ├── draftPersistence.ts
│   ├── offline.ts
│   └── liveConnection.ts
├── ui/
│   ├── components/
│   │   ├── RichContent.vue
│   │   ├── AppCodeEditor.vue
│   │   └── ...
│   ├── engines/           # 三套已存在组件库，保留
│   └── python/            # 复用现有 Worker
├── views/
│   ├── teacher/
│   │   ├── editor/
│   │   ├── bank/
│   │   ├── live/
│   │   └── ai/
│   ├── student/
│   │   ├── practice/
│   │   ├── live/
│   │   └── ai/
│   └── admin/
├── lite/                  # 对应功能的简化界面
├── demo/                  # 虚构数据和明确演示限制
└── pwa/                   # manifest、缓存策略、更新协调
specifications/
├── hwf-v1.schema.json     # 保留
├── hwf-v1.md
├── hwf-v2.schema.json     # 新
├── hwf-v2.md
└── openapi.json           # 按现有生成方式更新
```

拟前端路由（接入前核对 router.ts 与实际路径命名）：

| 角色 | 新增页面 |
|---|---|
| teacher | 作业草稿列表/编辑、题库、组卷、定时发布、导入预览、课堂列表/控制台/投影、AI 出题任务 |
| student | 错题本、专项练习、练习历史、课堂参与/结果、AI 学习页 |
| admin | 总览、账号、系统设置、任务、审计、备份 |
| shared | 离线提示、更新提示、草稿恢复、不可用状态、富文本与代码组件 |

新页必须由共享 controller 声明查询、操作和状态；现有 serviceController 连接真实 API，Demo 实现与该契约一致的虚构行为。不得把新功能仅写在 Demo；不具备后端的 Demo 功能标注模拟、不假装发送到真实模型或正式交卷。lite 走同一权限与服务，不复制一套数据库逻辑。

## 18. 数据库迁移与兼容矩阵

以下为建议迁移顺序，依据实际 Alembic head 排序，不硬编码 revision ID。

| 迁移 | 内容 | 数据兼容要求 |
|---|---|---|
| M01 | 后台任务表及索引 | 空表，旧版备份可迁移 |
| M02 | 编辑草稿、题库、组卷、来源关联 | 无需将历史所有题复制到题库；显式导入 |
| M03 | v2 格式元数据、完整编程题、判分任务/状态 | 旧 Version.schema_version 保持 1，原 Answer 形状不变；更新提交状态约束 |
| M04 | 定时发布、补发审计、答案已公开状态 | 原 Assignment 与历史名单不重建；保守回填已截止作业的答案公开状态，延长期限历史不明时禁止计分补发 |
| M05 | 导入/导出作业记录（如需要持久化）、admin role、系统设置 | 旧教师/学生角色不改变；管理员 CLI 创建；SQLite 与 PostgreSQL 都验证 |
| M06 | 练习集、练习答卷、错题复习记录 | 从正式成绩派生，避免批量复制答案；正式统计不 join 练习表 |
| M07 | 课堂测验、轮次、参与者、答题和事件 | 与正式作业独立 |
| M08 | AI 任务、额度、会话及消息 | 默认关闭；保留期限与删除测试 |

迁移前备份（当前版本的数据库和附件一起）；执行升级后 `check-data` 并校验重要表行数、Version 内容哈希、正式提交唯一性、用户角色、附件 SHA256。旧版本若不认识新状态/角色，禁止直接回滚二进制连接新数据库；使用升级前完整备份恢复并明确可能丢失升级后的写入。迁移是否可降级需逐条注明，不能假称全部无损。备份应覆盖新任务与练习数据，恢复后清理过期 lease、处理待发布计划与未完成评分任务；恢复不会自动重发 AI 外部调用，必须根据任务幂等能力决定是否人工确认。

## 19. 跨功能安全与隐私验收

### 19.1 权限矩阵

| 对象 | 学生 | 教师 | 管理员 |
|---|---|---|---|
| 正式答卷 | 本人、按公开状态查看 | 自己负责的作业 | 默认无正文访问 |
| 题库/编辑草稿 | 不可访问 | 自己所有 | 默认无内容访问 |
| 练习 | 本人 | 仅获授权的聚合（首期可不实现） | 无正文 |
| 课堂 | 冻结名单内的本人数据 | 自己的课堂及授权统计 | 系统状态不含答案 |
| AI 出题 | 不可访问 | 自己的任务 | 运行用量，不默认读取正文 |
| AI 学习 | 本人 | 默认不可读取聊天 | 默认仅聚合用量 |
| 账号/系统设置 | 本人偏好 | 本班/自己创建的账号（原权限） | 受控系统级操作 |

所有新 API 都测试同角色跨对象访问、不同角色访问、未登录、已撤销会话、CSRF、无效输入及分页。对外层数据授权后还要检查嵌套 ID、附件、导出文件、任务 ID、SSE 订阅及 AI 上下文；不能只检查第一个对象。

### 19.2 安全专项

- HWF/ZIP、Markdown/KaTeX、Excel、CodeMirror 内容、AI 生成文本全部视为不可信输入；保持现有 HTML Origin 与 CSP、postMessage 校验；新增 schema/SDK 测试不能放宽 iframe 能力。
- 运行时不将隐藏 tests、题库答案、私有解析放入前端、浏览器离线缓存、错误响应或 AI 提示。自动化使用可识别的虚构秘密标记，扫描学生响应、静态 bundle、缓存及日志。
- 任务、判分、定时发布、补发、Excel commit、练习提交都应使用明确的幂等策略；多进程竞争需数据库约束，而非单进程内存标志。
- 代码执行限额、队列限额、SSE 连接限额、Excel 上传限额、AI 额度、请求体上限可配置；错误不能引发全站不可用。真实运行时权限以集成测试验证，不能仅依赖注释。
- 日志只保存必要标识和统计，秘密/密码/答卷正文不进普通日志；备份及导出按学校数据保留要求设置访问和清理，禁止真实学生信息用于公开 Demo、截图、issue 或模型测试。
- 不增加学生监控（摄像头、键盘监控、持续截图、浏览器指纹），不为错题本、课堂或 AI 引入隐私侵入式反作弊。

## 20. 测试、性能目标与交付

### 20.1 测试分层

| 层级 | 工具和验证 |
|---|---|
| 后端单元 | pytest：HWF schema、题型判分、抽题分配、时钟状态机、Excel 校验、任务重试、权限投影、AI 输出校验 |
| 后端集成 | 真实 Flask + SQLite/PostgreSQL、迁移、并发请求、沙箱运行、持久任务及备份恢复；使用现有测试配置 |
| 前端 | 现有 ESLint / vue-tsc / Vite；增加适合纯函数的单元测试（若引入 Vitest 则锁版本），编辑器和草稿状态测试 |
| SDK | 保留现有类型检查、构建、协议测试；v1/v2 握手、恶意消息、答案长度、主题切换、隔离资源端 |
| E2E | Playwright 真实服务：师生全流程 + 三样式引擎和 lite；网络故障、浏览器存储、键盘、320/390 px 与桌面、暗色、外网阻断 |
| 部署 | Compose 与 systemd、独立资源 Origin HTTPS、worker 重启、版本升级、备份恢复、Release 打包和 Pages Demo |
| AI | 假 Provider 的确定性测试；真实 Provider 使用合成输入独立手工验收，不依赖 CI 外网/密钥 |

### 20.2 核心端到端验收场景

1. 从 v0.1 备份升级，原用户、班级、冻结版本和历史答卷数量及内容不变。
2. 教师用编辑器创建带数学题干、选择、填空、程序补全、完整程序的作业，保存为版本；新题型之前发布的 v1 作业仍正确判分。
3. 教师将题目收入题库、编辑题目新版、按知识点组卷；旧试卷不改变，组卷可复现。
4. 教师 Excel 导入合成学生名单，先校验错误再正式写入，下载成绩表的汇总与页面一致。
5. 定时发布重启前已入队、重启后只创建一次作业；新增学生补发后历史名单保留、旧答卷不改。
6. 学生在三主题和 lite 完成选择、填空及完整 Python，主题切换不丢代码和答案；执行超时可停止。
7. 学生提交完整程序，服务器先确认接收；后台判分完成后更新成绩；同 requestId 重试一次结果、篡改内容返回冲突。
8. 教师评分复核与判分任务竞争，人工评分不被晚到任务覆盖；失败任务不误记零分。
9. 学生网络中断后继续已打开作业；恢复网络同步；另一窗口产生 revision 冲突时由用户选择；同设备换账号不会显示前一账号草稿。
10. 断线交卷重连核对结果；过期答卷不被 SW/客户端自动补交。
11. 截止后学生错题重做和专项练习，正式成绩及教师正式统计保持一致；截止前解析与隐藏用例无法通过新接口获取。
12. 教师课堂开始、学生加入并答题、教师关闭/公布、学生重连、结束；大屏匿名、跨班越权拒绝。
13. 管理员创建教师、撤销会话、检查任务状态；教师无权访问管理接口；后台没有任意命令/SQL/路径操作。
14. AI 关闭无外网依赖；开启后教师生成可验证草稿并确认，学生对已公开错题获得讲解；正式题和其他用户数据无法进入 AI 上下文。
15. 从带新功能数据的备份恢复，确认历史成绩、题库、计划任务、判分和附件一致；服务健康检查成功。

### 20.3 性能目标与实测口径

仓库旧实现报告记录 60/120 名虚构学生同时提交的测试成功，120 人提交 P95 约 1.108 秒；该结果不代表真实学校网络或完整编程题的性能。新版本以回归测试与实际机房测量为准。

| 项目 | 建议门槛及条件 |
|---|---|
| 普通正式提交 | 120 并发、合成数据、同基线机器，零丢卷/重复卷；P95 不高于 2 秒（不计浏览器网络），如超出则报告分析并优化 |
| 完整程序交卷确认 | 120 并发、规定请求体/测试题，接收持久化 P95 目标 ≤2 秒；不把后台总判分耗时混入确认延迟 |
| 判分吞吐 | 报告用例数量、worker 数、CPU、队列 P50/P95/最大等待及错误率；120 名学生各 5 用例的样本任务均最终完成或明确待人工复核；按学校实际容量设置并发，不承诺未经测试的完成秒数 |
| 实时课堂 | 120 学生并发，5 秒答题窗口的压力用例、两场隔离；状态事件 P95 目标 ≤2 秒（轮询回退 ≤5 秒），零跨班数据 |
| Excel | 1000 行合成名单/题库预览，目标 5 秒内或返回后台任务；报告文件大小、内存和实际时间 |
| 前端 | 核心路由不加载 AI、CodeMirror、Pyodide、KaTeX 等非必需资源；阻断外网核心流程正常；记录压缩 bundle 变化和目标机房性能 |
| PWA | 缓存配额、过期清理、升级回归；共享设备登出后的私有草稿/敏感缓存为零（应用可控存储范围） |

表中列出初期目标。合成测试在 Codex Cloud/GitHub Actions 上运行，实测记录包括机器规格、请求范围和判分吞吐。学校按目标设备和网络复测。 [实测记录](implementation-report.md#下一阶段验证)

### 20.4 CI、部署、文档

沿用 README 的验证命令：后端 Ruff/pytest；SDK typecheck/build/test；前端 lint/typecheck/build/Playwright；生成示例 HTML ZIP；PostgreSQL 专用测试库。增加 HWF v2 fixtures、组卷和 Excel fixtures、worker 与课堂并发测试、PWA 隔离测试。CI 执行真实接口，禁止以 Mock API 代替集成测试；外部 AI 则用假 Provider。新增组件库或运行时依赖锁文件，发布包包含全部本地静态资源。Compose/systemd 增加 worker 服务及健康/停止流程，备份时协调 worker 暂停写入，恢复后安全重新调度。已有发布工作流测试两个 HTTPS Origin，继续保留并加入 worker、任务恢复检查。离线部署若要求完全无网安装，另提供镜像/依赖预打包并验证；现有 Compose 首次构建需要外网，不应宣称已支持全离线安装。

更新 `README.md`、`docs/usage.md`、`docs/deployment.md`、`docs/implementation-report.md`、`docs/claude-handoff.md`、`deploy/README.md`、HWF 与 SDK、OpenAPI。每阶段记录实际运行的命令、通过/失败数量、性能条件、未解决问题及回滚方法。

## 21. Codex Cloud 执行清单

### 21.1 分阶段任务

- [x] P0：读 AGENTS.md、锁文件、现有测试/迁移；建立基线，补三引擎回归；确认 HWF v2、任务状态、权限契约。
- [x] P1a：安全 Markdown/LaTeX、plain 兼容、SDK/报告/lite。
- [x] P1b：可视化草稿、HWF 校验与版本提交、导入导出、预览。
- [x] P1c：题库版本化、检索、收录、可复现随机组卷。
- [x] P2a：CodeMirror、ProgramRunner、原生输入回退、主题与键盘。
- [x] P2b：完整编程题、后台判分、提交收据、异常复核与沙箱。
- [x] P3a：冻结名单补发、答案公开规则、定时发布和任务恢复。
- [x] P3b：Excel 模板、预览、提交、后台导出、文件安全及下载权限。
- [x] P3c：管理员角色迁移、账号、系统配置、任务与备份后台。
- [x] P4a：错题本、专项组卷、练习记录与正式成绩隔离。
- [x] P4b：PWA、IndexedDB 个人设备授权、草稿冲突、断线处理及清理。
- [x] P5：实时课堂状态机、短轮询、匿名投影和两场课堂的并发测试。
- [x] P6a：AI Provider、限额、教学数据范围、教师出题审核。
- [x] P6b：AI 学习上下文、正式考核限制、删除和普通解析回退。
- [x] P7 工程验收。四模式、SQLite/PostgreSQL、恢复演练、性能报告、Pages 与 Release 候选。
- [ ] P7 现场验收。用学校设备、内网与批准的模型验证，再安排正式发布。

### 21.2 每个 PR 的 Definition of Done

- 功能真实连接持久化后端、校验、权限及页面；没有仅演示的占位接口。
- 更新契约、schema、迁移、SDK/类型、服务控制器、Demo 及 lite（如适用）。
- 新增正向、错误、越权、并发/幂等测试；历史版本回归通过。
- 遵守隐私、安全、无障碍、暗色及主题切换，不引入外部 CDN 运行时依赖。
- 无未经批准的大范围重构；说明新增依赖、迁移、配置和兼容性。
- CI 实际通过，列出未运行的测试及原因；不伪造测试结果、性能数字或第三方 API。
- 修改文档、示例和验收清单，提交可审查的小 PR；未完成项不得勾选。

### 21.3 建议直接给 Codex 的执行提示词

```text
完整阅读 AGENTS.md、docs/next-stage-plan.md 和现有实现。以仓库当前 main 为准，逐项核对计划与实际源码差异，先建立回归基线，再从 P0 开始实施。禁止重建前后端或删除已有功能。保持 Vue 3 三 UI 引擎、极简 HTML、HWF v1、独立 HTML Origin、SQLite/PostgreSQL、正式交卷幂等以及历史成绩兼容。
本次仅实施指定阶段及必要前置依赖。实现真实 API、数据迁移、页面、权限与测试；更新契约和文档，运行实际验证命令，报告真实结果及剩余风险。遇到第三方库限制，应先验证并保留安全回退，不编造 API。所有测试只使用虚构数据。不要将 AI、联网或外部服务设为基础教学的必要条件。
完成后提供可审查的 PR、迁移/回滚说明、验收清单以及下一阶段依赖。不得以“以后再补”掩盖本阶段必需功能，不得虚构 CI 或测试结果。
```

## 22. 源码依据与未决事项

本计划基于以下固定提交源码（不是只根据 README 推测）：

- [当前基线提交](https://github.com/wd-fz/Banira/commit/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd)
- [数据模型](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/backend/banira/models.py)
- [学生 API](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/backend/banira/api/student.py) / [教师 API](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/backend/banira/api/teacher.py)
- [HWF v1](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/specifications/hwf-v1.md)
- [草稿会话](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/frontend/src/app/draftSession.ts)
- [交接文档](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/docs/claude-handoff.md) / [使用指南](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/docs/usage.md)
- [部署说明](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/deploy/README.md) / [旧实现报告](https://github.com/wd-fz/Banira/blob/bc156c54b7a5b834065d9174e6f694b047bf4cc8b796bfde4de54dd8863983fd/docs/implementation-report.md)

本次阅读了关键源码、目录及文档，没有独立构建仓库或执行新功能测试，也未向仓库提交文件。新依赖的实际版本/API、校内服务器资源、学校数据保留和 AI 供应商政策、HWF v2 细节与真实性能需在实施阶段确认。默认决策：私有题库、整班同一随机试卷、发布时冻结定时名单、已公开答案禁止补发、完整程序异步判分、共享机房设备默认不持久草稿、课堂不计正式成绩、AI 默认关闭、管理员不默认读学生正文。这些是可审查的设计建议，不是用户明确指定的既有行为；若学校有不同需求，应在对应阶段 PR 中显式调整并补充测试。
