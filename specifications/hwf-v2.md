# HWF v2

HWF v2 延续 v1 的 `renderer`、题目和选项 ID、`maxScoreUnits` 以及私有 `grading` 对象。入口按整数 `schemaVersion` 分派。v1 的 JSON、HTML ZIP 和配对 HTML 继续使用原校验器，原生 v1 版本的内容哈希算法保持原样。

## 原生作业

- `descriptionFormat` 指定作业说明的格式，`contentFormat` 指定题干格式。可填 `plain` 或 `markdown`，省略时为 `plain`。
- 选项的 `textFormat` 默认为题干格式，可单独覆盖。Markdown 选项内只渲染行内元素。
- 解析的 `explanationFormat` 默认为 `plain`，与解析一起仅从授权的结果或教师接口返回。

编程填空题可在私有规则中设置 `grading.fullCreditOnPass`。省略或为假时，全部隐藏用例通过但有空未匹配的作答进入教师复核。设为真时，必须至少提供一个隐藏用例，通过全部用例即得满分。规则不改已有版本。

完整编程题 `programming_full` 使用 `language: "python"`、`starterCode` 和可选的公开 `samples`。学生作答为完整代码字符串。每题含 1 至 10 个私有 `grading.tests`，各 `scoreUnits` 之和等于 `maxScoreUnits`。`grading.referenceCode` 可存教师参考程序，`releaseReference` 为真时才在学生提交本题后公布。完整程序交卷返回持久化收据，由 worker 判分。 [JSON Schema](hwf-v2.schema.json)

作业 JSON 仅包含该作业本身。题库来源、发布对象、草稿修订、请求幂等键和判分状态由服务端保存。复制为 v2 草稿不改旧版本。HTML iframe 和 SDK 沿用 v1，HTML 导入遇到 v2 声明时返回校验错误。

富文本禁用原始 HTML 与图片，数学公式渲染为 MathML。题干、选项和公式的格式不影响答案匹配。极简入口以文本显示源内容，教师可通过原生表单编辑。

判分时，标准输出或错误输出超出字节上限会使该用例判为输出超限（OLE）。恰好达到上限的完整输出仍按既有规则比对。
