# HWF v2 契约

HWF v2 延续 v1 的 `renderer`、题目和选项 ID、`maxScoreUnits` 以及私有 `grading` 对象。入口按整数 `schemaVersion` 分派。v1 的 JSON、HTML ZIP 和配对 HTML 继续使用原校验器，原生 v1 版本的内容哈希算法保持原样。

## 原生作业

- `descriptionFormat` 指定作业说明的格式，`contentFormat` 指定题干格式。可填 `plain` 或 `markdown`，省略时为 `plain`。
- 选项的 `textFormat` 默认为题干格式，可单独覆盖。Markdown 选项内只渲染行内元素。
- 解析的 `explanationFormat` 默认为 `plain`，与解析一起仅从授权的结果或教师接口返回。
- 编程题的 `programming_full` 使用 `language: "python"`、`starterCode` 和公开 `samples`。作答值为完整代码字符串。最多 10 个私有 `grading.tests`，其 `scoreUnits` 之和必须等于 `maxScoreUnits`。可在 `grading.referenceCode` 内存放教师参考实现。服务端接收交卷后异步判分，提交收据与最终成绩分开。

作业 JSON 仅包含该作业本身。题库来源、发布对象、草稿修订、请求幂等键和判分状态由服务端保存。复制为 v2 草稿不改旧版本。HTML iframe 和 SDK 沿用 v1，HTML 导入遇到 v2 声明时返回校验错误。

富文本字段走安全渲染，原始 HTML 禁用。资源仅从主站分发，题干、选项和公式不影响答案匹配。极简入口以文本显示源内容，教师可通过原生表单编辑。
