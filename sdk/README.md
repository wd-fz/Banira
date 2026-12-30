# Banira Homework SDK

`npm ci` 后运行 `npm run build` 生成 `dist/banira.js`。资源服务在 `/sdk/banira.js` 提供经典脚本，并从平台配置注入可信主站 Origin。请将作业脚本保存为公开目录中的本地文件。

```html
<script src="/sdk/banira.js" defer></script>
<script src="activity.js" defer></script>
```

```js
const sdk = window.HomeworkSDK
const context = await sdk.ready()
const currentAnswer = sdk.getAnswer('branch')
sdk.setAnswer('branch', 'no')
sdk.saveDraft()
sdk.submit()
const unsubscribe = sdk.on('THEME_CHANGED', updateTheme)
```

`ready()` 返回公开题目、当前作答、截止时间和主题。无截止时间时 `deadlineAt` 为空字符串。`lockedQuestionIds` 是已提交的题号列表，作业应禁用对应输入框。单题提交由主页面确认，`DRAFT_STATUS` 恢复事件会带回最新的锁定列表。SDK 和服务器都会拒绝修改已提交的题目。教师预览时 `readOnly` 为 `true`，作答区可以显示预览字段。通过 `getAnswer` 读取状态，`setAnswer` 校验题目 ID 与答案类型。 `submit()` 请求主页面打开交卷确认。需要更新部件时可订阅 `DRAFT_STATUS`、`THEME_CHANGED`、`SUBMIT_RESULT` 和 `ERROR`，调用返回的函数解除订阅。采用服务端草稿后，`DRAFT_STATUS` 的 `restored` 为 `true`，此时可重新读取答案并刷新控件。

## 消息协议

| 消息 | 方向 | 载荷 |
|---|---|---|
| `READY` | 作业 → 平台 | `protocolVersion: 1`；当前文档向指定父 Origin 发送独立的 MessagePort |
| `INIT` | 平台 → 作业 | 新 `channelId`、题目、当前作答、截止时间、主题、可选预览状态 |
| `ANSWER_UPDATE` | 作业 → 平台 | 题目 ID 与对应答案 |
| `SAVE_DRAFT_REQUEST` | 作业 → 平台 | 请求同步已有变更 |
| `SUBMIT_REQUEST` | 作业 → 平台 | 请求正式提交确认 |
| `DRAFT_STATUS` | 平台 → 作业 | 保存状态；选择服务端版本时可回送本人的草稿 |
| `THEME_CHANGED` | 平台 → 作业 | 引擎 `md3e`、`miuix` 或 `html`，以及颜色模式、动画偏好、主题色（预设名或十六进制色值）和实际配色 `tokens`。不传递取色图片 |
| `SUBMIT_RESULT` | 平台 → 作业 | 成功或失败状态 |
| `ERROR` | 平台 → 作业 | 有限错误码 |

iframe 使用 `sandbox="allow-scripts"`。平台绑定 iframe 窗口、opaque Origin、当前协议、随机通道和消息大小，SDK 只向明确的可信父 Origin 传递端口。主站验证发送窗口、opaque Origin 和协议后，INIT、答案及通知都经同一 MessageChannel 传输。请继续使用资源服务提供的 /sdk/banira.js，升级后重新加载已打开的作业。资源独立提供，限制脚本、表单、连接和资源来源。换页时通道失效。作业应在教学前审核，教师脚本可以执行该隔离环境允许的浏览器行为。更多上下文见 [格式规范](../specifications/hwf-v1.md)。
