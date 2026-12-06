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

从静止位置 0 向目标 1 求解阻尼振子，按位置误差和剩余速度确定自然停稳时间。工具将曲线等距采样成 CSS `linear()`，并生成时长。微交互采用 120–200 ms，组件 250–400 ms，页面和 sheet 350–550 ms。CSS 中的过渡把自然时长限制到场景区间时，整条曲线一起重定时；按钮按下单独限为 100 ms。由执行器驱动的运动不截断时长，弹簧自然停稳即结束（见下节）。

以下是生成器对常用场景给出的进入时长，单位为 ms。快速空间令牌可用于微交互或组件，二者使用不同的时长区间。

| 引擎 | 按压释放 | 快速透明度 | 选中指示器 | 翻面、换题 | 页面位移、sheet | 普通透明度 | 页面交叉淡化 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| MD3E | 200 | 142 | 350 | 400 | 550 | 250 | 350 |
| Konsta | 200 | 158 | 383 | 400 | 550 | 250 | 350 |
| Miuix | 200 | 150 | 325 | 400 | 533 | 250 | 350 |

## 执行器

所有空间运动由同一个弹簧执行器驱动（`frontend/src/ui/motion/spring.ts`）。执行器为每个元素按通道记录弹簧状态，通道包括 x、y、缩放和不透明度，状态包括当前位置、速度和目标。一次运动按阻尼振子的解析解采样成线性关键帧，交给 WAAPI 在合成线程播放，只写 `transform` 和 `opacity`。

运动进行中再次调用 `springTo` 时，执行器从解析解读出此刻的精确位置和速度，从那里继续。被打断的路由、弹窗、指示器和题目都会就地转向，不跳变也不停顿。拖动时用 `place` 跟手。松手后把手指速度作为弹簧初速度，交给 `springTo`。

运动期间，元素通过 `beginMotion` 标记为运动中（`data-moving`）。正在移动的玻璃使用稳定底色。新路由和弹窗中的 `@liquidui/vue` 玻璃在运动结束后挂载，组件随后由 LiquidUI 管理折射和尺寸适配。滚动期间悬浮标签栏使用稳定底色。

CSS 只负责主题与引擎的交叉淡化、弹窗遮罩、列表重排、加载态和按压类微交互，并使用同一组生成的令牌。

## 场景

| 场景 | 运动 | 令牌 | 打断与减弱动效 |
| --- | --- | --- | --- |
| push / back | 淡出再淡入，沿共享轴移动。旧页沿反方向移 20–28 px，用 effects fast 快速淡出。新页在旧页淡出约一半后，从运动方向一侧移入 40 px（手机 56 px）并淡入 | 旧页 spatial default + effects fast，新页 spatial slow + effects default | 再次导航时，各层从当前位置和速度接手。减弱时直接切换 |
| 进入作答 | 当前页上淡入加载层：作业名称卡片配旋转进度环、呼吸的文档图标和三个依次起伏的圆点。数据就绪且至少显示 600 ms 后淡出，作答页随即推入 | 卡片 spatial default，遮罩 effects default，退出 effects fast | 关闭动效时不强制停留，加载超过 150 ms 才显示静态卡片 |
| 同级页面 | 旧页快速淡出，新页在交接后上移 12 px 并淡入 | spatial default + effects default | 同上 |
| 创建、编辑（sheet 路由） | 旧页缩到 .97 并淡出，新页在交接后上移 72–96 px 并淡入 | spatial slow + effects default | 同上 |
| 共享作业 | 列表图标的副本飞入并放大到详情页的标题符号；列表标题的副本移到标题位置并淡出，详情标题从同一位置淡入。页面其余部分淡出再淡入 | spatial slow + effects default | 只配对相同作业 ID。副本在落位后移除 |
| sheet、窄屏底部弹窗 | 从屏幕下方升起，原路沉下。可从标题栏向下拖动：拖过高度的三分之一，或以每秒 900 px 以上的速度松手即关闭，关闭沿用松手时的速度；否则弹回 | spatial slow + effects default | 关闭途中重新打开会反向。Esc 遵守 busy。减弱时直接完成 |
| 普通弹窗 | 从 96% 放大并淡入，反向退出。遮罩同步淡入淡出 | spatial default + effects default | 同上 |
| 导航指示器、悬浮标签栏 | 选中块弹簧移动到目标项。Liquid Glass 标签栏按住时放大到 1.06 | spatial fast | 快速再选时从当前速度续动。布局变化时直接定位 |
| 分段控件 | 选中块位置走弹簧，尺寸用同一条曲线过渡 | spatial fast | 同上 |
| 换题 | 旧题快速淡出并沿反方向移 14 px；新题在交接后从前进方向移入 24 px。卡片背景层随新高度伸缩，按钮区跟随其下沿 | spatial default + effects default，旧题 effects fast | 换题途中再换，各部分从当前位置继续 |
| 列表 | 首次进入页面时，前六项依次上移 8 px 并淡入，相隔 30 ms。筛选、翻页和搜索只做增删淡化与重排 | effects default、spatial default | 减弱时直接排布 |

## 页面渲染与重叠

路由切换时，旧页按当前的绘制位置固定在视口（`position: fixed`，只保留可见高度）。新页在文档流中就位，路由器可以立即重置或恢复滚动，不受旧页影响。

新页先以起始姿态渲染并绘制一帧，再开始运动。新页首次布局和绘制的开销因此落在运动开始之前，而不在动画帧里。

页面之间一律采用「淡出再淡入」，不做交叉淡化。旧页滚动到很远的位置，或卡片是半透明毛玻璃时，也不会出现两页内容叠在一起。自动化测试会在每一帧检查，新旧两层的不透明度不会同时超过 0.5。

## 可访问性

- 动效关闭时，路由、弹窗、指示器和换题都直接到位，`document.getAnimations()` 为空。
- 旧层立即设为 inert 和 aria-hidden，并移除其中的 ID。焦点进入新页的 h1。
- 弹窗关闭后焦点回到触发它的元素。拖动关闭与 Esc 关闭遵守同样的 busy 规则。

## 复测

从仓库根目录运行 `npm --prefix frontend run build:pages`，再用 `npm --prefix frontend run preview:pages` 启动演示。下面的命令在 4 倍 CPU 降速下逐个运行 24 个场景（iOS 引擎，毛玻璃和 Liquid Glass，浅色和深色，390 px 和 1440 px；每组分别测 push、换题、sheet）。每个场景的 Chrome trace 和汇总的 results.json 写到指定目录。传入 `--check` 时，出现长帧、非零 CLS 或超时会让命令失败。

```sh
node frontend/scripts/profile-motion.mjs http://localhost:4173/Banira/ /tmp/banira-motion --check
```

主线程的长帧指标会把新页面的 Vue 渲染算进去，即使这段时间没有任何动画在跑。要判断可见的流畅度，请用 Chrome DevTools 打开 trace，查看合成器帧（PipelineReporter）中的丢帧。
