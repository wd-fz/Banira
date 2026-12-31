# Claude 交接

Material 3 Expressive 是默认工作台。Miuix 采用 HyperOS 风格的分组导航和操作面板。两套工作台和零 CSS 的极简入口共享师生权限、Flask API 和后台任务。 [下一阶段实施记录](next-stage-plan.md#实施记录)

## 接入点

- [controller.ts](../frontend/src/app/controller.ts) 声明页面输入、操作和响应。接入新引擎时共享 [serviceController.ts](../frontend/src/app/serviceController.ts) 和 [draftSession.ts](../frontend/src/app/draftSession.ts) 的实例。
- [ui/components/](../frontend/src/ui/components/) 提供按钮、通知、弹窗、表单、表格和分页入口。M3UI Vue 使用正式包 `@m3ui-vue/m3ui-vue`。主题与基础布局令牌位于 [MD3E 样式](../frontend/src/ui/engines/md3e/styles.css)。
- [BaniraUi.vue](../frontend/src/app/BaniraUi.vue) 负责渲染和外观令牌通知，[appearance.ts](../frontend/src/stores/appearance.ts) 负责设备与账号模式。[配色模块](../frontend/src/ui/materialColors.ts) 使用官方 `@material/material-color-utilities` 动态生成 CSS 变量。Miuix 默认蓝色，可选动态配色。HTML SDK 的界面类型为 `md3e`、`miuix`、`html`。
- 业务层维护页面模型、路由、权限和草稿。工作台分别决定导航、页面结构和操作方式。 [前端路由](../frontend/src/app/router.ts) · [业务页面](../frontend/src/views/)

## 两套工作台的边界

- [AppLayout](../frontend/src/layouts/AppLayout.vue) 保持当前路由和会话挂载。导航顺序只记录目的地和标签，图标、折叠和移动端菜单由 [Material 导航](../frontend/src/ui/engines/md3e/Navigation.vue) 和 [Miuix 导航](../frontend/src/ui/engines/miuix/Navigation.vue) 各自提供。Miuix 脚本和样式均加载成功才切换。
- [作业列表模型](../frontend/src/views/student/assignments.ts) 计算状态、跳转地址、时间和进度。[Material 列表](../frontend/src/ui/engines/md3e/Assignments.vue) 使用重点任务、卡片网格和展开式搜索。[Miuix 列表](../frontend/src/ui/engines/miuix/Assignments.vue) 用常驻搜索、统计行和整行链接，窄屏还可在底部选择全部筛选条件。
- [教师工作台](../frontend/src/views/teacher/DashboardView.vue) 共用[批改入口规则](../frontend/src/views/teacher/dashboard.ts)。有待批改时只看待批改，否则看全部提交。切换界面时保持 MCP 服务面板挂载，避免丢失刚生成的凭据。
- [发布页](../frontend/src/views/teacher/PublishView.vue) 持有唯一的发布草稿和预览流程。[Material 发布表单](../frontend/src/ui/engines/md3e/PublishForm.vue) 在宽屏并排展示两张卡片，[Miuix 发布表单](../frontend/src/ui/engines/miuix/PublishForm.vue) 按内容、范围与时间、作答规则分组。Miuix 的选班面板用临时副本，点「完成」才写回表单。定时发布和课堂测验复用选班规则。
- 作答时保留题目、代码编辑器和 HTML iframe 实例。只切换题号导航、操作控件和视觉排列。结果页和批改页都通过 [ScoreSummary](../frontend/src/ui/components/ScoreSummary.vue) 接收题号和判分结果。Material 展示题号网格，Miuix 从底部列表选题。键盘选题要等对话框关闭并恢复焦点后，再聚焦目标题目。
- [外观页](../frontend/src/views/settings/SettingsView.vue) 将同一份偏好与图片取色状态传给 [Material 设置](../frontend/src/ui/engines/md3e/AppearancePanel.vue) 或 [Miuix 设置](../frontend/src/ui/engines/miuix/AppearancePanel.vue)。颜色模式、风格、规范和字号的显示与交互由各自的组件决定。使用者可查阅[操作对照](usage.md#两套工作台的操作区别)。

## 组件覆盖

| 场景 | Material 3 Expressive | Miuix |
| --- | --- | --- |
| 应用导航 | `MAppBar`、`MNavigationRail`、`MNavigationBar`，小屏侧边抽屉 | `MiuixTopAppBar`、账号侧栏、整行路由链接和底部导航面板 |
| 工作台与操作 | `MCard`、`MShape`、`MFab`、`MButton`、`MIconButton` | `MiuixCard`、`MiuixBasicComponent`、`MiuixArrowPreference`、`MiuixButton`、`MiuixIconButton`、`IconArrowRight`、`IconCheck` |
| 文本与搜索 | `MTextField`、搜索按钮 | `MiuixInput`、`MiuixSearchBar` |
| 单选与多选 | `MRadio`、`MCheckbox` | `MiuixRadioButton`、`MiuixCheckbox` 配合整行原生输入 |
| 分段筛选 | `MSegmentedButton` | `MiuixTabRow`，窄屏作业状态可从面板补选 |
| 设置 | `MButton`、`MSwitch`、`MSlider` | `MiuixSmallTitle`、`MiuixArrowPreference`、`MiuixSwitch`、`MiuixSlider` |
| 进度和状态 | `MProgressBar`、`MChip`、`MAlert` | `MiuixProgressIndicator`、文字状态与行内通知 |
| 列表和分页 | 卡片或带列头的表格、`MPagination` | 分组记录行、`MiuixButton` 上一页和下一页 |

### 保留的原生能力

- 路由入口需要保留真实链接、浏览器历史和新标签页行为。Miuix 的底部导航使用 `RouterLink` 保留每个目的地的 URL，链接行用它包裹非交互式库组件。行内管理操作用独立的按钮。复选框和单选行只有一个键盘焦点，支持空格和方向键。表单提交保留浏览器校验和提交按钮的 `value`。
- 数字、日期、文件和常规下拉选择保留原生控件。MD3E 的普通文本、密码和多行输入使用 `MTextField`。Miuix 的密码输入保留浏览器密码管理器和显示密码功能。需要对照列头和数值的表格继续使用语义化 HTML。只有提供完整记录插槽的 [AppTable](../frontend/src/ui/components/AppTable.vue) 才在 Miuix 切换为列表。
- 题干和选项用 `RichContent`，判分后的作答用 [AnswerFeedback](../frontend/src/views/student/AnswerFeedback.vue)。两套界面保留判分状态文字、长题干换行和公式。题号、选项和判分结果均有非颜色标识。
- [基础样式](../frontend/src/ui/base.css) 保留文档、无障碍、内容和表单的基础规则。常规网格、表单排列、页面间距和导航随引擎加载。新增 Material 库组件时同步核对 [Tailwind 扫描范围](../frontend/src/ui/engines/md3e/styles.css) 和本地图标字形。与极简入口共享的页面异步引入带样式的控件，避免加载样式表或任一组件库。

### 弹窗与底部面板

| 组件库 | 评估 |
| --- | --- |
| M3UI Vue | `MDialog` 和 `MBottomSheet` 提供 Escape 和滚动锁定。它们挂载到 `body`，界面作用域和模态焦点隔离仍需接入。 |
| Miuix Vue | `MiuixDialog` 和 `MiuixBottomSheet` 提供遮罩关闭，底部面板支持拖拽。键盘关闭、焦点隔离和关闭后恢复焦点仍需接入。 |

`AppDialog` 使用 `showModal()` 获得浏览器顶层与背景交互隔离，负责忙碌时的关闭限制和触发元素焦点恢复。底部面板共用这套对话框行为。 [对话框组件](../frontend/src/ui/components/AppDialog.vue)

### 账号与会话

[会话控制器](../frontend/src/app/studentSession.ts) 只对有真实会话的学生启用。倒计时组件由两套工作台和独立极简入口共用，不能把外观样式或组件库静态导入极简入口。涉及页面刷新、后台轮询或离线草稿时，执行 [闲置退出浏览器测试](../frontend/tests/session.spec.ts) 和 [会话后端测试](../backend/tests/test_session_lifetime.py)。

## 灰度验收

两套界面使用同一批示例班级、同一份作业和相同的竹叶绿主题色（`#398747`）。Miuix 开启动态配色。截图时在 Chromium 中模拟全色盲，界面布局和控件状态仍可辨认。所有人名和数据均为测试用例。

![桌面端我的作业，左侧为 Material 的窄导航和卡片网格，右侧为 Miuix 的账号侧栏和整行列表](assets/workbenches-home.png)

![手机端选择两个班级，左侧在表单中勾选，右侧从底部面板选择后确认](assets/workbenches-classes.png)

按 [README 的验证步骤](../README.md#示例与验证) 准备好前端、SDK 和测试环境后，在仓库根目录执行以下命令。

```sh
npm --prefix frontend test -- tests/motion.spec.ts -g 'grayscale|large type|in sync with the URL'
npm --prefix frontend test -- tests/workbench.spec.ts
```

[界面测试](../frontend/tests/motion.spec.ts) 使用演示数据，在 `frontend/test-results/` 下输出按引擎区分的灰度截图。它比较导航宽度、作业排列、题号位置、表单分栏和选班操作，并检查大字号、键盘与焦点。演示站会额外显示角色切换工具栏。第二条命令使用真实 API 和临时数据库，覆盖登录、提交与发布，并用 60 道题和 125% 字号检查跳题、窗口缩放和键盘焦点。Playwright 开始下一次运行时会清理旧的输出目录，需要留图时请先复制。

## 接下来的开发任务

1. [x] **接入 Miuix 组件。** 按需加载 `miuix-vue` 组件及样式。 [前端依赖](../frontend/package.json) · [Miuix 适配](../frontend/src/ui/engines/miuix/)
2. [x] **拆分布局和交互。** 登录、导航、首页、作答、成绩、编辑、发布、学情筛选和外观设置均有分引擎实现。相关入口见上文。
3. [x] **验收灰度与窄屏。** 在相同主题色下核对桌面导航、列表、答题与发布布局。检查 320 和 390 像素宽、深色、125% 字号，以及键盘开关面板与选题焦点。见[界面测试](../frontend/tests/motion.spec.ts)。
4. [x] **打通账号偏好和运行时切换。** 在设置页加入引擎选项，用 `uiEngine` 对接现有 `ui_engine` 字段，连通 `GET /auth/me` 和 `GET/PUT /me/preferences`。新账号与缺失偏好的旧账号默认使用 MD3E。旧客户端保存其他外观选项时保留已存的引擎。游客使用设备偏好，登录后使用各自的账号偏好。目标引擎的脚本和样式加载成功后再启用，引擎资源加载失败时保留当前界面并显示错误。同步更新 OpenAPI 契约。 [设置页](../frontend/src/views/settings/SettingsView.vue) · [偏好接口](../backend/banira/api/account.py) · [契约生成脚本](../scripts/openapi.py)
5. [x] **验证交卷中的界面切换。** [真实交卷测试](../frontend/tests/workbench.spec.ts) 暂缓 Miuix 样式下载，在确认框中提交并丢弃服务端成功回执。待界面切换后，确认框保留键盘焦点，重试使用相同请求编号和答卷内容。完整 Python 源码、未保存的教师编辑和 HTML iframe 切换见[课程测试](../frontend/tests/course.spec.ts)。
6. [ ] **为两套主题逐页补验收。** 现有 Playwright 使用真实服务覆盖三套界面，并验证资源加载失败、账号偏好、键盘和阻断外网。在剩余页面补充主题专属的窄屏、可访问性和加载出错检查。 [浏览器测试](../frontend/tests/) · [CI 工作流](../.github/workflows/ci.yml)

## 验收

1. 三套引擎覆盖登录、个人和全部师生页面，设置可切换引擎。默认使用 MD3E。
2. 按需加载引擎资源，验证全局样式、暗色主题、弹窗与预加载失败场景。
3. 在同一路由切换时保留筛选、题号和答案。HTML iframe 通过 `THEME_CHANGED` 更新颜色和引擎，交卷确认和请求维持完整。
4. 扩展 [Playwright 流程](../frontend/tests/course.spec.ts) 覆盖 Miuix、MD3E、切换、键盘操作、窄屏和离线资源。现有业务测试、迁移和真实接口可直接复用。

## 接下来的发布与部署任务

- **审查与发布。** 依次审查 P0 到 P7。检查迁移和回退说明、构建校验文件与工作流产物。确认部署窗口后，由维护者发布正式标签。 [下一阶段实施记录](next-stage-plan.md#实施记录) · [发布步骤](../deploy/README.md#发布新版本)
- **校内试运行。** 确认服务器、DNS、双域名证书与数据留存规则。在目标设备验证低性能模式、离线恢复、课堂轮询和并发判分。按拟采用的 Compose 或 systemd 方式演练停机恢复。 [部署与运维](deployment.md) · [性能记录](implementation-report.md#下一阶段验证)
- **模型验收。** 由学校批准服务商或私有模型后，使用合成教学题检查出域字段、拒答、用量与删除规则。按现场结果评估是否启用。 [模型部署](deployment.md#可选-ai-服务)
- **专项练习授权。** 现有专项练习使用本人已公开的题目。如需开放教师指定练习素材，补充教师授权与范围设置，再验证现行考核排除规则和已保存练习。 [练习设计](next-stage-plan.md#12-功能-09错题本与专项练习p4)
