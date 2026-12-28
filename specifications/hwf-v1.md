# Homework Format v1

HWF 使用 UTF-8 JSON。题目和选项按纯文本呈现，分值为整数最小单位，100 单位等于 1 分。题目 ID 在版本内唯一，选项与空格 ID 在各自题目内唯一。发布后版本与判分规则固定。

## JSON 作业

[JSON Schema](hwf-v1.schema.json) 定义公开结构及题型字段。[示例作业](../examples/native-hwf.json) 可直接导入。

| 题型 | 学生答案 | 教师私有规则 |
|---|---|---|
| `single_choice` | 选项 ID | `grading.answer` 为选项 ID |
| `multiple_choice` | 选项 ID 数组 | `grading.answers` 为去重选项集合，`mode` 为 `exact` |
| `true_false` | 布尔值 | `grading.answer` 为布尔值 |
| `fill_blank` | 空格 ID 到字符串的对象 | `grading.blanks` 包含每空的 `accepted`、`scoreUnits`、可选 `trim` 与 `caseSensitive` |
| `programming` | 空格 ID 到字符串的对象 | `grading.blanks` 同填空，另可设 `ignoreSpaces`；`grading.tests` 为测试用例列表，每项含 `input`、`output` 和 `scoreUnits` |

空答可以省略或使用 `null`。填空各空独立得分，未答部分计零分。

### 标准答案与解析

每道题可选填 `explanation`（解析，纯文本，最多 20000 字符），和 `grading` 一样只保存在服务端。学生确认提交本题后，本题答案锁定并返回可公开的标准答案和解析。整份交卷后在成绩页显示各题已有的得分、标准答案和解析。标准答案取自 `grading`：选择题和判断题为正确选项，填空和编程题为每空 `accepted` 中的第一个答案。编程题的测试用例始终不公开。

### 知识点

知识点是可选的。每道题可选填 `knowledgePoints`：考查的知识点名称数组，最多 8 个，每个 1–40 个字符，例如 `["循环", "输入输出"]`。导入时去掉首尾空白、合并连续空白，并忽略大小写重复和空项。知识点只用于学情分析（不影响判分，也不显示给学生）：标注了同一知识点的题目会在分析页和导出的分析报告中放在一起比较。导入后教师还可以在模板详情页或发布作业页修改，修改立即作用于已有成绩的统计。

### 编程题（补全程序）

编程题给出一段 Python 程序，`code` 中的 `{{空格 ID}}` 是学生要补全的位置；每个空格 ID 在代码中出现且只出现一次。`blanks` 列出这些空格，可选的 `samples` 列出公开给学生的输入输出示例（最多 10 组）。

为兼容旧文件，空格与测试用例的 `scoreUnits` 之和仍须等于 `maxScoreUnits`。计分取决于是否配置隐藏测试。

- 没有隐藏用例时，各空按 `accepted` 中的可接受答案及本空分值计分，规则同填空题。`ignoreSpaces: true` 时比对前去掉所有空白。
- 有隐藏用例时，所有空格填完后，服务器在隔离的 Python 3.12 沙箱运行程序。每组以 `input` 作为标准输入，逐行比对 `output`，忽略行尾空格和末尾空行。各组等权，得分为 `maxScoreUnits × 通过组数 ÷ 总组数`，最后四舍五入为整数。通过全部用例直接得满分。空格匹配和单组标注分值不影响得分。未填完的程序跳过测试，得 0 分。
- 沙箱没有文件系统和网络，单次运行限时 2 秒、内存 64 MB、输出 64 KB。学生只能看到通过组数及判定类别。判题服务不可用时保留待处理状态，允许教师评分。

### 已移除的题型

`short_answer`（简答）和 `essay`（论述）不再被接受，含这两种题型的文件导入时会报错。此前已导入的版本仍可作答、交卷和人工批改。填空默认去首尾空格并区分大小写，所有空格分值之和须等于本题满分。正式作答使用同一份答案契约，JSON 和 HTML 共用服务端判分。

## HTML ZIP

- `manifest.json` 包含 `schemaVersion: 1`、`renderer: "html"`、`title`、可选 `description`、`entry` 和 `questionsFile`。
- `entry` 指向 `public/` 内的 HTML 文件。相对路径可引用同包经过接收的 CSS、经典 JS、图片和 WOFF2 字体。
- `questionsFile` 指向 `public/` 外的私有 JSON。顶层为 `{ "questions": [...] }`，题目契约与原生作业相同。
- 两份文件也可分别上传，单页 HTML 会成为 `index.html`。UTF-8 单页可用经典脚本标签和平台 SDK，资源服务通过 CSP 哈希许可已导入的内联脚本。配套 JSON 可包含 `title`、`description`、`schemaVersion` 和 `renderer`。

默认限制为 JSON 或单 HTML 2 MiB、ZIP 20 MiB、资源解压合计 50 MiB、500 条 ZIP 目录项、200 题、单个文本答案 20,000 字符和整份答卷 2 MiB。入口与题目均通过校验后才生成版本。公开作业资源可能被分配到的学生读取，标准答案、判分逻辑和真实师生数据应放在教师私有范围内。

交互稿见 [SDK 用法](../sdk/README.md) 和 [条件分支示例](../examples/html/public/index.html)。
