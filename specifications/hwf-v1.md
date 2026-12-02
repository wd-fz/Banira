# Homework Format v1

HWF 使用 UTF-8 JSON。题目和选项按纯文本呈现，分值为整数最小单位，100 单位等于 1 分。题目 ID 在版本内唯一，选项与空格 ID 在各自题目内唯一。发布后版本与判分规则固定。

## JSON 作业

[JSON Schema](hwf-v1.schema.json) 定义公开结构及题型字段。[六题型示例](../examples/native-hwf.json) 可直接导入。

| 题型 | 学生答案 | 教师私有规则 |
|---|---|---|
| `single_choice` | 选项 ID | `grading.answer` 为选项 ID |
| `multiple_choice` | 选项 ID 数组 | `grading.answers` 为去重选项集合，`mode` 为 `exact` |
| `true_false` | 布尔值 | `grading.answer` 为布尔值 |
| `fill_blank` | 空格 ID 到字符串的对象 | `grading.blanks` 包含每空的 `accepted`、`scoreUnits`、可选 `trim` 与 `caseSensitive` |
| `short_answer` | 字符串 | 人工评分 |
| `essay` | 字符串 | 人工评分 |

空答可以省略或使用 `null`。填空各空独立得分，客观题的未答部分计零分。主观题空答仍待教师批改。填空默认去首尾空格并区分大小写，所有空格分值之和须等于本题满分。正式作答使用同一份答案契约，JSON 和 HTML 共用服务端判分。

## HTML ZIP

- `manifest.json` 包含 `schemaVersion: 1`、`renderer: "html"`、`title`、可选 `description`、`entry` 和 `questionsFile`。
- `entry` 指向 `public/` 内的 HTML 文件。相对路径可引用同包经过接收的 CSS、经典 JS、图片和 WOFF2 字体。
- `questionsFile` 指向 `public/` 外的私有 JSON。顶层为 `{ "questions": [...] }`，题目契约与原生作业相同。
- 两份文件也可分别上传，单页 HTML 会成为 `index.html`。UTF-8 单页可用经典脚本标签和平台 SDK，资源服务通过 CSP 哈希许可已导入的内联脚本。配套 JSON 可包含 `title`、`description`、`schemaVersion` 和 `renderer`。

默认限制为 JSON 或单 HTML 2 MiB、ZIP 20 MiB、资源解压合计 50 MiB、500 条 ZIP 目录项、200 题、单个文本答案 20,000 字符和整份答卷 2 MiB。入口与题目均通过校验后才生成版本。公开作业资源可能被分配到的学生读取，标准答案、判分逻辑和真实师生数据应放在教师私有范围内。

交互稿见 [SDK 用法](../sdk/README.md) 和 [条件分支示例](../examples/html/public/index.html)。
