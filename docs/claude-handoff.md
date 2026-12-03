# Claude 交接

Claude 接手 **Miuix、Konsta UI 和三套 UI 的运行时切换**。当前工作台采用 MD3 Expressive，师生流程已连接 Flask、SQLite、独立资源端和 HTML SDK。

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
| 分段筛选 | `MSegmentedButton` | `MiuixTabRow` | `Segmented` / `SegmentedButton` |
| 作答进度 | `MProgressBar` | `MiuixProgressIndicator` | `Progressbar` |
| 顶栏标题 | 文本 | `MiuixTopAppBar` | `Navbar` |
| 状态标签 | `MChip` | 文本标签 | `Chip` |
| 文本输入 | `MTextField`，密码使用原生输入框 | `MiuixInput`，密码、数值及日期使用原生输入框 | `ListInput` |
| 表单下拉选择 | 原生 `select` | 原生 `select` | `ListInput` 渲染原生 `select` |
| 作答单选和多选 | `MRadio` / `MCheckbox` | `MiuixRadioButton` / `MiuixCheckbox` | `Radio` / `Checkbox` |
| 分页 | `MPagination` | `MiuixButton` 组成的上一页和下一页 | `Button` 组成的上一页和下一页 |
| 行内通知 | `MAlert` | 原生状态区域 | 原生状态区域 |

输入框将长度、数值范围和必填约束交给浏览器。MD3E 的原生密码框避开库的溢出文本提示。作答单选组支持方向键，多选支持空格切换。表格直接渲染服务端分页结果。作业列表使用 Vue 的 `TransitionGroup`，弹簧曲线由 Motion 计算。Konsta 由工作台根部的单个 Provider 传递明暗主题。极简 HTML 有独立入口。 [组件入口](../frontend/src/ui/components/) · [应用根组件](../frontend/src/app/BaniraUi.vue) · [极简入口](../frontend/lite.html)

### 弹窗与底部面板

| 组件库 | 评估 |
| --- | --- |
| M3UI Vue | `MDialog` 和 `MBottomSheet` 提供 Escape 和滚动锁定。它们挂载到 `body`，界面作用域和模态焦点隔离仍需接入。 |
| Miuix Vue | `MiuixDialog` 和 `MiuixBottomSheet` 提供遮罩关闭，底部面板支持拖拽。键盘关闭、焦点隔离和关闭后恢复焦点仍需接入。 |
| Konsta UI | `Dialog` 和 `Sheet` 提供外观与遮罩。模态顶层、焦点管理和拖拽关闭由调用方处理。 |

`AppDialog` 使用 `showModal()` 获得浏览器顶层与背景交互隔离，负责忙碌时的关闭限制和触发元素焦点恢复。工作台的底部面板与 Liquid Glass 渲染都连接到这层。 [对话框组件](../frontend/src/ui/components/AppDialog.vue)

## 接下来的开发任务

1. [x] **接入 Miuix 与 Konsta UI 组件。** Miuix 按需加载 `miuix-vue@0.1.1` 组件。Konsta 按需加载 `konsta@5.5.0` 的界面组件和独立样式表，Tailwind 从实际使用的组件生成样式。 [前端依赖](../frontend/package.json) · [Miuix 适配](../frontend/src/ui/engines/miuix/) · [Konsta 适配](../frontend/src/ui/engines/konsta/)
2. [x] **建立可切换的组件层。** 共用布局在 `ui/base.css`，引擎令牌与控件在 `ui/engines/<engine>/`，加载器为 `ui/engines/index.ts`。 以现有组件的属性、事件和插槽为接口，将 MD3E 专用实现移入引擎目录。把页面共用的布局规则与各引擎的颜色、形状和动画令牌拆开。切换时复用当前路由、页面实例、账号会话和草稿状态。完成后先跑通现有 MD3E 流程。 [组件入口](../frontend/src/ui/components/) · [应用根组件](../frontend/src/app/BaniraUi.vue)
3. [ ] **补齐 Miuix 与 Konsta UI 页面。** 已覆盖导航、表单、弹窗、状态、表格、分段筛选和窄屏底栏；仍需逐页走查加载、空列表和出错状态。 两套引擎分别实现导航、表单、弹窗、状态、表格和窄屏交互。以登录、教师班级管理、学生原生作答为首批页面，随后覆盖导入发布、HTML 作答、交卷确认、成绩、批改、学情和个人设置。逐页检查加载、空列表和出错状态。 [页面目录](../frontend/src/views/) · [师生使用指南](usage.md)
4. [x] **打通账号偏好和运行时切换。** 在设置页加入引擎选项，用 `uiEngine` 对接现有 `ui_engine` 字段，连通 `GET /auth/me` 和 `GET/PUT /me/preferences`。新账号与缺失偏好的旧账号默认使用 MD3E。旧客户端保存其他外观选项时保留已存的引擎。游客使用设备偏好，登录后使用各自的账号偏好。目标引擎的脚本和样式加载成功后再启用，引擎资源加载失败时保留当前界面并显示错误。同步更新 OpenAPI 契约。 [设置页](../frontend/src/views/settings/SettingsView.vue) · [偏好接口](../backend/banira/api/account.py) · [契约生成脚本](../scripts/openapi.py)
5. [ ] **验证切换中的作答与交卷。** 已验证：切换后题号、未保存答案保留，HTML iframe 经 `THEME_CHANGED` 收到新引擎。待补：交卷确认打开时切换、教师端未保存表单和列表筛选。 用原生作答页验证切换时保留题号、未保存答案和草稿冲突处理状态。用 HTML 作答页验证当前 iframe 通过 `THEME_CHANGED` 接收新引擎和主题令牌。已有的交卷确认与在途交卷请求继续有效，同一次交卷沿用原请求 ID。教师端同时验证列表筛选和未保存表单。 [草稿会话](../frontend/src/app/draftSession.ts) · [HTML 桥接](../frontend/src/app/htmlBridge.ts) · [SDK 协议](../sdk/src/protocol.ts)
6. [ ] **扩充自动化验收并更新交付文档。** 已加入：作答中切换、HTML iframe 引擎同步、引擎加载失败与重试、刷新恢复账号偏好、键盘选择。待补：三套引擎各自跑完整师生路径。 为每套引擎准备独立的测试账号或临时库，跑通教师发布到学生查成绩的两种作业路径。加入引擎加载失败、刷新恢复账号偏好、键盘操作、窄屏和阻断外网的切换测试。GitHub Actions 的三套用例均通过后更新用户指南、构建说明和实现报告。 [浏览器测试](../frontend/tests/course.spec.ts) · [CI 工作流](../.github/workflows/ci.yml) · [验证命令](../README.md#示例与验证)

## 验收

1. 三套引擎覆盖登录、个人和全部师生页面，设置可切换引擎。默认使用 MD3E。
2. 按需加载引擎资源，验证全局样式、暗色主题、弹窗与预加载失败场景。
3. 在同一路由切换时保留筛选、题号和答案。HTML iframe 通过 `THEME_CHANGED` 更新颜色和引擎，交卷确认和请求维持完整。
4. 扩展 [Playwright 流程](../frontend/tests/course.spec.ts) 覆盖 Miuix、Konsta UI、切换、键盘操作、窄屏和离线资源。现有业务测试、迁移和真实接口可直接复用。

## 后续开发候选

三引擎验收后，由维护者依据原 MVP 计划和学校反馈排期。

- **学校试运行准备。** 确认服务器、内网 DNS、证书和数据保留要求。在主站和独立 HTML 资源端的部署环境中演练备份恢复，再用目标教室的设备和网络验证离线访问及并发交卷。 [部署与运维](deployment.md)
- **教师作业工具。** 为新增学生提供显式补发操作，保留原作业版本和既有答卷。随后可选题库复用、知识点标签及可视化编辑器，继续兼容 HWF v1。 [作业格式规范](../specifications/hwf-v1.md)
- **学校集成与管理。** 按需求推进 Excel 导入导出、其他存储服务、联合授课和统一身份认证。根据试运行的实测并发评估是否迁移 PostgreSQL，保留作业版本及历史答卷的可追溯性。 [当前实现报告](implementation-report.md)
