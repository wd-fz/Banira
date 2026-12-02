# Claude 交接

Claude 接手 **Miuix、Konsta UI 和三套 UI 的运行时切换**。当前工作台采用 MD3 Expressive，师生流程已连接 Flask、SQLite、独立资源端和 HTML SDK。

## 接入点

- [controller.ts](../frontend/src/app/controller.ts) 声明页面输入、操作和响应。接入新引擎时共享 [serviceController.ts](../frontend/src/app/serviceController.ts) 和 [draftSession.ts](../frontend/src/app/draftSession.ts) 的实例。
- [ui/components/](../frontend/src/ui/components/) 提供按钮、通知、弹窗、表单、表格和分页入口。M3UI Vue 使用正式包 `@m3ui-vue/m3ui-vue`。主题与基础布局令牌位于 [MD3E 样式](../frontend/src/ui/engines/md3e/styles.css)。
- [BaniraUi.vue](../frontend/src/app/BaniraUi.vue) 负责渲染和外观令牌通知，[appearance.ts](../frontend/src/stores/appearance.ts) 负责设备与账号模式。将 UI 引擎偏好接入账号接口及设备默认值。数据库偏好表已经预留 `ui_engine`，HTML SDK 的主题类型已列出 `md3e`、`miuix`、`konsta`。
- [前端路由](../frontend/src/app/router.ts) 和 [业务页面](../frontend/src/views/) 共用相同的页面模型。先确认两个第三方库的真实版本、组件和样式入口，再实现独立的基础控件、导航、交互和主题。

## 验收

1. 三套引擎覆盖登录、个人和全部师生页面，设置可切换引擎。默认使用 MD3E。
2. 按需加载引擎资源，验证全局样式、暗色主题、弹窗与预加载失败场景。
3. 在同一路由切换时保留筛选、题号和答案。HTML iframe 通过 `THEME_CHANGED` 更新颜色和引擎，交卷确认和请求维持完整。
4. 扩展 [Playwright 流程](../frontend/tests/course.spec.ts) 覆盖 Miuix、Konsta UI、切换、键盘操作、窄屏和离线资源。现有业务测试、迁移和真实接口可直接复用。
