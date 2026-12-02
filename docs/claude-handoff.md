# Claude 交接

Claude 接手 **Miuix、Konsta UI 和三套 UI 的运行时切换**。工作台已可在 MD3 Expressive 与 iOS 液态玻璃（Konsta UI，引擎标识 `konsta`）之间运行时切换，师生流程已连接 Flask、SQLite、独立资源端和 HTML SDK。Miuix 尚未接入。

## 接入点

- [controller.ts](../frontend/src/app/controller.ts) 声明页面输入、操作和响应。接入新引擎时共享 [serviceController.ts](../frontend/src/app/serviceController.ts) 和 [draftSession.ts](../frontend/src/app/draftSession.ts) 的实例。
- [ui/components/](../frontend/src/ui/components/) 提供按钮、通知、弹窗、表单、表格和分页入口。M3UI Vue 使用正式包 `@m3ui-vue/m3ui-vue`。主题与基础布局令牌位于 [MD3E 样式](../frontend/src/ui/engines/md3e/styles.css)。
- [BaniraUi.vue](../frontend/src/app/BaniraUi.vue) 负责渲染和外观令牌通知，[appearance.ts](../frontend/src/stores/appearance.ts) 负责设备与账号模式。将 UI 引擎偏好接入账号接口及设备默认值。数据库偏好表已经预留 `ui_engine`，HTML SDK 的主题类型已列出 `md3e`、`miuix`、`konsta`。
- [前端路由](../frontend/src/app/router.ts) 和 [业务页面](../frontend/src/views/) 共用相同的页面模型。先确认两个第三方库的真实版本、组件和样式入口，再实现独立的基础控件、导航、交互和主题。
- [引擎注册表](../frontend/src/ui/engines/registry.ts) 按需加载引擎。每个引擎导出一个 `EngineKit`，只提供标记不同的控件（目前是按钮、状态片和开关），其余控件沿用共用实现。[BaniraUi.vue](../frontend/src/app/BaniraUi.vue) 在目标引擎加载成功后才切换 `data-ui-engine`，失败时保留当前界面并显示重试。
- 样式分三层。[shell.css](../frontend/src/ui/shell.css) 是各引擎共用的布局和结构，只读取 `--app-*` 令牌。各引擎目录下的 `styles.css` 设置令牌并改写外观，其 Tailwind 工具类由 [Vite 配置](../frontend/vite.config.ts) 限定在本引擎根内。[motion.css](../frontend/src/ui/motion/motion.css) 是共用动效层，引擎通过 `--motion-*` 令牌调整弹簧曲线和时长。
- iOS 引擎位于 [engines/konsta/](../frontend/src/ui/engines/konsta/)。开关与加载指示来自 `konsta@5.6.0`，主题上下文由 `IosSwitch.vue` 提供，暗色由 Banira 的颜色模式决定。玻璃材质的取值参考 LiquidUI（Glisse），材质分层和无障碍降级参考 ScreenBench 材质层，动效参考 ScreenBench 动效库。

## 接下来的开发任务

先验证依赖并确定组件接口。Miuix 与 Konsta UI 的适配可以随后独立开发，两者接入后再做三引擎回归。

1. [ ] **验证 Miuix 和 Konsta UI 的依赖与样式。** Konsta UI 已完成：`konsta@5.6.0` 的 Vue 组件可直接用于 Vue 3.5、Vite 7 和 Tailwind 4，只扫描用到的组件，颜色令牌以 `@theme inline` 指向 Banira 令牌，避免与 MD3E 的同名工具类互相覆盖。Konsta 的 `Button` 渲染为 `role="button"` 且不支持路由链接，因此按钮由 Banira 自绘。Miuix 待核对。 [前端依赖](../frontend/package.json) · [Vite 配置](../frontend/vite.config.ts)
2. [x] **建立可切换的组件层。** 共用布局已移入 `shell.css`，MD3E 只保留令牌和 M3 特有样式。切换时复用当前路由、页面实例、账号会话和草稿状态。 [组件入口](../frontend/src/ui/components/) · [应用根组件](../frontend/src/app/BaniraUi.vue)
3. [ ] **补齐 Miuix 与 Konsta UI 页面。** iOS 液态玻璃已覆盖导航（浮动玻璃侧栏、渐隐顶栏、窄屏浮动标签栏）、表单、弹窗（窄屏为底部面板）、状态片、分段筛选和表格，现有页面均可使用。Miuix 待实现。 [页面目录](../frontend/src/views/) · [师生使用指南](usage.md)
4. [x] **打通账号偏好和运行时切换。** 设置页和顶部外观菜单可选择引擎。`uiEngine` 已接入 `GET /auth/me` 和 `GET/PUT /me/preferences`，请求中省略 `uiEngine` 时保留已存的引擎，OpenAPI 已更新。新增引擎时在后端 `Appearance` 和前端 `UiEngine` 中同时登记。 [设置页](../frontend/src/views/settings/SettingsView.vue) · [偏好接口](../backend/banira/api/account.py) · [契约生成脚本](../scripts/openapi.py)
5. [ ] **验证切换中的作答与交卷。** 用原生作答页验证切换时保留题号、未保存答案和草稿冲突处理状态。用 HTML 作答页验证当前 iframe 通过 `THEME_CHANGED` 接收新引擎和主题令牌。已有的交卷确认与在途交卷请求继续有效，同一次交卷沿用原请求 ID。教师端同时验证列表筛选和未保存表单。 [草稿会话](../frontend/src/app/draftSession.ts) · [HTML 桥接](../frontend/src/app/htmlBridge.ts) · [SDK 协议](../sdk/src/protocol.ts)
6. [ ] **扩充自动化验收并更新交付文档。** 已加入 iOS 引擎的 Playwright 用例：资源加载失败与重试、键盘操作开关、刷新恢复账号偏好、切回 MD3E。仍需为 iOS 与 Miuix 各跑一遍教师发布到学生查成绩的两种作业路径。 [浏览器测试](../frontend/tests/course.spec.ts) · [CI 工作流](../.github/workflows/ci.yml) · [验证命令](../README.md#示例与验证)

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
