# Claude 交接

Claude 接续 **Miuix 和 Konsta UI 的视觉走查及改进**。MD3 Expressive 是默认界面。三套样式和零 CSS 的极简入口共享师生权限、Flask API 和后台任务。 [下一阶段实施记录](next-stage-plan.md#实施记录)

## 接入点

- [controller.ts](../frontend/src/app/controller.ts) 声明页面输入、操作和响应。接入新引擎时共享 [serviceController.ts](../frontend/src/app/serviceController.ts) 和 [draftSession.ts](../frontend/src/app/draftSession.ts) 的实例。
- [ui/components/](../frontend/src/ui/components/) 提供按钮、通知、弹窗、表单、表格和分页入口。M3UI Vue 使用正式包 `@m3ui-vue/m3ui-vue`。主题与基础布局令牌位于 [MD3E 样式](../frontend/src/ui/engines/md3e/styles.css)。
- [BaniraUi.vue](../frontend/src/app/BaniraUi.vue) 负责渲染和外观令牌通知，[appearance.ts](../frontend/src/stores/appearance.ts) 负责设备与账号模式。将 UI 引擎偏好接入账号接口及设备默认值。数据库偏好表已经预留 `ui_engine`，HTML SDK 的主题类型已列出 `md3e`、`miuix`、`konsta`。
- 样式界面共用页面模型。业务页面通过公共组件接入界面库。 [前端路由](../frontend/src/app/router.ts) · [业务页面](../frontend/src/views/)

## 组件覆盖

| 控件 | MD3 Expressive | Miuix | Konsta UI |
| --- | --- | --- | --- |
| 操作按钮 | `MButton` | `MiuixButton`，路由链接和表单按钮使用原生元素 | `Button`，含路由链接和表单按钮 |
| 设置选项 | `MButton` | `MiuixBasicComponent` | `ListItem` |
| 开关 | `MSwitch` | `MiuixSwitch` | `Toggle` |
| 分段筛选 | `MSegmentedButton` | `MiuixTabRow` | `Button` 组成的选择组 |
| 作答进度 | `MProgressBar` | `MiuixProgressIndicator` | `Progressbar` |
| 顶栏标题 | 文本 | `MiuixTopAppBar` | `BlockTitle` |
| 状态标签 | `MChip` | 文本标签 | `Chip` |
| 文本输入 | 原生输入框 | `MiuixInput`，密码、数值及日期使用原生输入框 | `ListInput` |
| 表单下拉选择 | 原生 `select` | 原生 `select` | `ListInput` 渲染原生 `select` |
| 作答单选和多选 | 原生单选、复选框加答题卡气泡 | 同左 | 同左 |
| 分页 | `MPagination` | `MiuixButton` 组成的上一页和下一页 | `Button` 组成的上一页和下一页 |
| 行内通知 | `MAlert` | 原生状态区域 | 原生状态区域 |

输入框将长度、数值范围和必填约束交给浏览器。MD3E 的文本和密码都使用原生输入框，标签显示在框外。作答单选组支持方向键，多选支持空格切换。表格直接渲染服务端分页结果。作业列表使用 Vue 的 `TransitionGroup`，弹簧曲线由 Motion 计算。Konsta 由工作台根部的单个 Provider 传递明暗主题。极简 HTML 有独立入口。 [组件入口](../frontend/src/ui/components/) · [应用根组件](../frontend/src/app/BaniraUi.vue) · [极简入口](../frontend/lite.html)

### 答题卡样式

- 页面底色和卡片保持中性，主色只用于操作和当前选择。
- 选项字母、题号和判分结果共用答题卡的气泡和格子。对错同时用图标和文字表示。 [共用样式](../frontend/src/ui/base.css) · [答题卡](../frontend/src/views/student/AnswerCard.vue)
- 题干和选项由 `RichContent` 显示，判分后的作答由 `AnswerFeedback` 显示。作答、成绩、错题本、批改、模板和课堂的选项字母与公式保持一致。 [AnswerFeedback.vue](../frontend/src/views/student/AnswerFeedback.vue)
- 与极简入口共用的视图不得直接引入样式，带样式的组件用 `defineAsyncComponent` 加载。

### 弹窗与底部面板

| 组件库 | 评估 |
| --- | --- |
| M3UI Vue | `MDialog` 和 `MBottomSheet` 提供 Escape 和滚动锁定。它们挂载到 `body`，界面作用域和模态焦点隔离仍需接入。 |
| Miuix Vue | `MiuixDialog` 和 `MiuixBottomSheet` 提供遮罩关闭，底部面板支持拖拽。键盘关闭、焦点隔离和关闭后恢复焦点仍需接入。 |
| Konsta UI | `Sheet` 提供外观与遮罩。模态顶层、焦点管理和拖拽关闭由调用方处理。 |

`AppDialog` 使用 `showModal()` 获得浏览器顶层与背景交互隔离，负责忙碌时的关闭限制和触发元素焦点恢复。底部面板共用这套对话框行为。 [对话框组件](../frontend/src/ui/components/AppDialog.vue)

## 接下来的开发任务

1. [x] **接入 Miuix 与 Konsta UI 组件。** Miuix 按需加载 `miuix-vue@0.1.1` 组件。Konsta 按需加载 `konsta@5.5.0` 的界面组件和独立样式表，Tailwind 从实际使用的组件生成样式。 [前端依赖](../frontend/package.json) · [Miuix 适配](../frontend/src/ui/engines/miuix/) · [Konsta 适配](../frontend/src/ui/engines/konsta/)
2. [x] **建立可切换的组件层。** 共用布局在 `ui/base.css`，引擎令牌与控件在 `ui/engines/<engine>/`，加载器为 `ui/engines/index.ts`。 以现有组件的属性、事件和插槽为接口，将 MD3E 专用实现移入引擎目录。把页面共用的布局规则与各引擎的颜色、形状和动画令牌拆开。切换时复用当前路由、页面实例、账号会话和草稿状态。完成后先跑通现有 MD3E 流程。 [组件入口](../frontend/src/ui/components/) · [应用根组件](../frontend/src/app/BaniraUi.vue)
3. [ ] **走查 Miuix 与 Konsta UI。** 检查两套引擎在 320/390 px、深色及放大字体时的间距、标题和截断。优先检查编辑器、导出、课堂、复习和 AI 页面。组件库已有稳定实现时沿用库组件。 [页面目录](../frontend/src/views/) · [师生使用指南](usage.md)
4. [x] **打通账号偏好和运行时切换。** 在设置页加入引擎选项，用 `uiEngine` 对接现有 `ui_engine` 字段，连通 `GET /auth/me` 和 `GET/PUT /me/preferences`。新账号与缺失偏好的旧账号默认使用 MD3E。旧客户端保存其他外观选项时保留已存的引擎。游客使用设备偏好，登录后使用各自的账号偏好。目标引擎的脚本和样式加载成功后再启用，引擎资源加载失败时保留当前界面并显示错误。同步更新 OpenAPI 契约。 [设置页](../frontend/src/views/settings/SettingsView.vue) · [偏好接口](../backend/banira/api/account.py) · [契约生成脚本](../scripts/openapi.py)
5. [ ] **补充交卷确认期间的切换用例。** 自动化已覆盖原生答题、完整 Python 源码、未保存的教师编辑以及 HTML iframe 的引擎同步。继续验证交卷确认打开时由另一个入口切换引擎。检查焦点和答卷快照，同一次交卷沿用原请求 ID。 [草稿会话](../frontend/src/app/draftSession.ts) · [HTML 桥接](../frontend/src/app/htmlBridge.ts) · [SDK 协议](../sdk/src/protocol.ts)
6. [ ] **为两套主题逐页补验收。** 现有 Playwright 使用真实服务覆盖四套界面，并验证资源加载失败、账号偏好、键盘和阻断外网。在剩余页面补充主题专属的窄屏、可访问性和加载出错检查。 [浏览器测试](../frontend/tests/) · [CI 工作流](../.github/workflows/ci.yml)

## 验收

1. 三套引擎覆盖登录、个人和全部师生页面，设置可切换引擎。默认使用 MD3E。
2. 按需加载引擎资源，验证全局样式、暗色主题、弹窗与预加载失败场景。
3. 在同一路由切换时保留筛选、题号和答案。HTML iframe 通过 `THEME_CHANGED` 更新颜色和引擎，交卷确认和请求维持完整。
4. 扩展 [Playwright 流程](../frontend/tests/course.spec.ts) 覆盖 Miuix、Konsta UI、切换、键盘操作、窄屏和离线资源。现有业务测试、迁移和真实接口可直接复用。

## 接下来的发布与部署任务

- **审查与发布。** 依次审查 P0 到 P7。检查迁移和回退说明、构建校验文件与工作流产物。确认部署窗口后，由维护者发布正式标签。 [下一阶段实施记录](next-stage-plan.md#实施记录) · [发布步骤](../deploy/README.md#发布新版本)
- **校内试运行。** 确认服务器、DNS、双域名证书与数据留存规则。在目标设备验证低性能模式、离线恢复、课堂轮询和并发判分。按拟采用的 Compose 或 systemd 方式演练停机恢复。 [部署与运维](deployment.md) · [性能记录](implementation-report.md#下一阶段验证)
- **模型验收。** 由学校批准服务商或私有模型后，使用合成教学题检查出域字段、拒答、用量与删除规则。按现场结果评估是否启用。 [模型部署](deployment.md#可选-ai-服务)
- **专项练习授权。** 现有专项练习使用本人已公开的题目。如需开放教师指定练习素材，补充教师授权与范围设置，再验证现行考核排除规则和已保存练习。 [练习设计](next-stage-plan.md#12-功能-09错题本与专项练习p4)
