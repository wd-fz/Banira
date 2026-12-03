# Banira 动效

动效表达操作的方向和层级。应用在目标路由的数据准备好后才开始切换。系统或账号关闭动效时，直接更新画面，保留相同的焦点、键盘和滚动行为。

## 弹簧令牌

下表每格依次给出刚度 k 和阻尼比 ζ，质量为 1。Konsta 与 Miuix 的空间令牌用响应时间 R（秒）定义，转换式为 k = (2π/R)²。实际阻尼 c = 2ζ√k。空间令牌控制位移、旋转和缩放，效果令牌控制透明度，包括用透明图层实现的变色。

| 引擎 | spatial fast | spatial default | spatial slow | effects fast | effects default | effects slow |
| --- | --- | --- | --- | --- | --- | --- |
| MD3E | 800 / .60 | 380 / .80 | 200 / .80 | 3800 / 1 | 1600 / 1 | 800 / 1 |
| Konsta | R .30 / .78 | R .45 / .98 | R .50 / 1 | 3000 / 1 | 1350 / 1 | 700 / 1 |
| Miuix | R .26 / .88 | R .36 / .94 | R .42 / .98 | 3600 / 1 | 1550 / 1 | 760 / 1 |

Material 3 的 Expressive motion scheme 允许空间弹簧越过终点，效果弹簧采用临界阻尼。官网也给出了 Web 三次贝塞尔近似值。Banira 根据官方弹簧参数采样，保留不同引擎的回弹形状。Konsta 的默认响应接近 SwiftUI smooth，按压释放和选中使用较活泼的 fast。Miuix 的响应更短、回弹更小。后两套参数是本项目的设计取值。[Material 3 动效规格](https://m3.material.io/styles/motion/overview/specs) · [AndroidX 官方 Expressive 令牌](https://github.com/androidx/androidx/blob/androidx-main/compose/material3/material3/src/commonMain/kotlin/androidx/compose/material3/tokens/ExpressiveMotionTokens.kt)

从静止位置 0 向目标 1 求解阻尼振子，按位置误差和剩余速度确定自然停稳时间。工具将曲线等距采样成 CSS `linear()`，并生成时长。微交互采用 120–200 ms，组件 250–400 ms，页面和 sheet 350–550 ms。把自然时长限制到场景区间时，整条曲线一起重定时。退出取进入时长的 70%。按钮按下单独限为 100 ms。持续手势使用同一求解器的 `createSpring`，重新设置目标时保留当前位置和速度。

以下是生成器对常用场景给出的进入时长，单位为 ms。快速空间令牌可用于微交互或组件，二者使用不同的时长区间。

| 引擎 | 按压释放 | 快速透明度 | 选中指示器 | 翻面、换题 | 页面位移、sheet | 普通透明度 | 页面交叉淡化 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| MD3E | 200 | 142 | 350 | 400 | 550 | 250 | 350 |
| Konsta | 200 | 158 | 383 | 400 | 550 | 250 | 350 |
| Miuix | 200 | 150 | 325 | 400 | 533 | 250 | 350 |

## 场景

| 场景 | 起止状态、方向 | 令牌及节奏 | 中断及减弱动效 |
| --- | --- | --- | --- |
| push / back | 手机新页从右 / 左一屏进入，旧页向反向移动 27% 并淡出。桌面新页位移 40 px，保持同样视差 | spatial slow，透明度 effects default，页面档 | 新导航从可见层当前位置接手。减弱时直接切换 |
| 同级页面、引擎、明暗 | 同一位置交叉淡化，导航框架保持可操作 | effects slow，页面档 | 允许重选，减弱时直接更新 |
| 共享作业 | 点击图标或标题时，将该作业的图标、标题分别移至详情标题区，页面其余部分淡化。操作按钮保留 push | spatial slow + effects default，页面档 | 只配对相同作业 ID。缺少快照时使用双层淡化。减弱时直接切换 |
| 创建、编辑、sheet | 从底部进入，沿原路退出。遮罩同步淡入淡出 | spatial slow + effects default，页面档，退出 × .7 | 关闭与重新打开从当前状态反向。减弱时直接完成 |
| 确认、普通对话框 | 居中从 .96 放大至 1，背景遮罩同步 | spatial default + effects default，组件档 | Esc 尊重 busy，关闭后归还焦点。减弱时直接完成 |
| 指示器、分段、悬浮标签栏 | 选中块移动并适应目标尺寸。液态标签按下轻微放大 | spatial fast，组件档。按下 100 ms | 快速再选从现值续动。减弱时直接定位 |
| 列表、表格、排序 | 首次出现只错开前六项，每项相隔 24 ms。增删淡化，保留项从旧位置移到新位置 | effects fast、spatial default，组件档 | 筛选、翻页和搜索不重播入场。减弱时直接排布 |
| 骨架与内容 | 保留内容区域占位，到达后淡化骨架、显现内容 | effects default，组件档 | 仅当前请求生效。减弱时直接替换 |
| 题目与卡片高度 | 新旧题沿前进 / 后退方向相向移动并交叉淡化，控制区从旧位置平移到新位置 | spatial default + effects default，组件档 | 只允许操作当前题。减弱时直接换题，焦点到题干 |
| 统计卡、搜索 | 卡片绕 Y 轴翻面。搜索输入从放大镜旁裁剪展开 | spatial default，组件档 | 点击反向，Esc 收起搜索。减弱时两面用 100 ms 透明度过渡 |
| 按钮、开关、复选框、通知 | 按下压缩，松开回弹。选中块滑动，通知淡入并轻移 | spatial fast、effects fast，微交互。通知用组件档 | 可再次操作。减弱时即刻呈现 |
| 折叠页头 | 文档滚动带走大标题，紧凑导航停在视口边缘 | 随滚动位置，无定时器 | 停手即停。减弱时沿用普通文档滚动 |

## 合成、滚动与可访问性

- 页面优先使用同文档 View Transitions。支持局部快照时把普通路由限定在 main。共享作业在 document 上配对。一次原生快照采集超过 50 ms 后，普通路由在接下来的 30 秒内使用双层 WAAPI，再试原生快照。仅给正在配对的元素命名。标题保持原字号，分别绘制两份文本。浏览器缺少此 API 时，WAAPI 合成两个真实页面层。缺少 CSS linear() 的旧版浏览器使用同一时长和单调贝塞尔曲线。旧层立即设为 inert 和 aria-hidden，移除 ID。焦点进入新页的 h1。角色变化、bare 页面和同一路径的查询更新直接提交。
- 切换前集中读取旧位置、可见范围和高度，提交后批量读取目标布局。用容器占位稳定短页与长页切换。push 回到顶部，back 恢复列表滚动位置。动画过程中只写 transform、opacity 或 clip-path。避免在每次 pointermove 或动画帧里读写交错。
- 阅读卡片和列表行使用预混合的薄材质底色。悬浮栏和对话框保留真实毛玻璃。运动中的玻璃暂用稳定底色，快照负责层间运动。Liquid Glass 在路由、弹窗、换题和滚动期间合并延后的折射适配，停稳后再适配当前尺寸。`will-change` 的生命周期限于正在播放的动画。
- 以 4 倍 CPU 降速分别录制路由、sheet 和换题，检查 long-animation-frame、逐帧间隔与 layout-shift。CLS 采用排除最近输入的标准定义。报告同时列出超过 50 ms 的帧。60 Hz 的一帧预算是 16.7 ms，120 Hz 是 8.3 ms。

## 复测

从仓库根目录运行 `npm --prefix frontend run build:pages`，用 `npm --prefix frontend run preview:pages` 启动演示。以下命令在 4 倍 CPU 降速下逐个运行 24 个场景，把每次的 Chrome trace 和一份 results.json 写到指定目录。传入 `--check` 时，长帧、非零 CLS 或超时会令命令失败。设置 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 可选择系统 Chromium。

```sh
node frontend/scripts/profile-motion.mjs http://localhost:4173/Banira/ /tmp/banira-motion --check
```

每组使用独立浏览器上下文，预热路由和字体，再从真实指针按下开始，采集至少 900 ms 并等到过渡完成。对照版本使用同一个脚本、相同的构建模式和视口。用 Chrome DevTools Performance 面板打开生成的 trace，可以定位输入处理、布局、绘制或快照耗时。
