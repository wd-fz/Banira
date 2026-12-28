# HWF v2

HWF v2 延续 v1 的 `renderer`、题目和选项 ID、`maxScoreUnits` 以及私有 `grading` 对象。入口按整数 `schemaVersion` 分派。v1 的 JSON、HTML ZIP 和配对 HTML 继续使用原校验器，原生 v1 版本的内容哈希算法保持原样。

## 原生作业

- `descriptionFormat` 指定作业说明的格式，`contentFormat` 指定题干格式。可填 `plain` 或 `markdown`，省略时为 `plain`。
- 选项的 `textFormat` 默认为题干格式，可单独覆盖。Markdown 选项内只渲染行内元素。
- 解析的 `explanationFormat` 默认为 `plain`，与解析一起仅从授权的结果或教师接口返回。

在所有原生题型中，私有 `grading.retryHint` 可填写 1 到 500 字的非空纯文本。仅在发布时开启再试一次，且首次判分未得满分并取得重试机会时，服务端才会把该题提示放入 `retries[].hint`。判分中或判分服务不可用时不返回。提示独立于参考答案公开时间，不能包含答案或隐藏用例。

`programming` 和 `programming_full` 题可设置公开的布尔字段 `ignoreInputPrompts`，默认 `false`。设为 `true` 时，浏览器试运行和服务端判分均只忽略内置 `input("提示")` 本身的提示文字，仍逐行读取输入，保留所有 `print()` 输出及正常报错。代码和测试数据不做文本替换。

编程填空 `programming` 和完整程序 `programming_full` 均按服务器隐藏测试通过率计分。各组等权，最终得分为 `maxScoreUnits × 通过组数 ÷ 总组数` 四舍五入到整数单位。具体分值标注只用于文件校验。无隐藏测试的编程填空仍按各空计分。旧字段 `grading.fullCreditOnPass` 继续接受布尔值，设为真时必须有隐藏用例。无论该字段取值如何，通过全部测试即得满分。

完整编程题 `programming_full` 使用 `language: "python"`、`starterCode` 和可选的公开 `samples`。学生作答为完整代码字符串。每题含 1 至 10 个私有 `grading.tests`，各 `scoreUnits` 之和等于 `maxScoreUnits`。`grading.referenceCode` 可存教师参考程序，`releaseReference` 为真时才按本次发布的答案公开时机显示。完整程序交卷返回持久化收据，由 worker 判分。 [JSON Schema](hwf-v2.schema.json)

作业 JSON 仅包含该作业本身。题库来源、发布对象、草稿修订、请求幂等键和判分状态由服务端保存。复制为 v2 草稿不改旧版本。HTML iframe 和 SDK 沿用 v1，HTML 导入遇到 v2 声明时返回校验错误。

富文本禁用原始 HTML 与图片，数学公式渲染为 MathML。题干、选项和公式的格式不影响答案匹配。极简入口以文本显示源内容，教师可通过原生表单编辑。

判分时，标准输出或错误输出超出字节上限会使该用例判为输出超限（OLE）。恰好达到上限的完整输出仍按既有规则比对。
