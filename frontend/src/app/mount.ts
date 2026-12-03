import { createM3UI } from '@m3ui-vue/m3ui-vue'
import { createPinia } from 'pinia'
import { createApp, h } from 'vue'
import type { Slots } from 'vue'
import type { Router } from 'vue-router'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/noto-sans-sc'
import '../ui/engines/md3e/styles.css'
import '../ui/base.css'
import '../ui/motion/motion.css'
import { installMotionTokens } from '../ui/motion/tokens'
import BaniraUi from './BaniraUi.vue'
import type { UiController } from './controller'
import { createBaniraRouter } from './router'

const material = createM3UI({
  locale: {
    paginationRange: '第 {from}–{to} 项，共 {total} 项',
    paginationPage: '第 {page} 页，共 {pages} 页',
    previousPage: '上一页',
    nextPage: '下一页',
  },
})

export function mountBanira(controller: UiController, target: string | Element, router: Router = createBaniraRouter(), slots?: Slots) {
  installMotionTokens()
  const app = createApp({ render: () => h(BaniraUi, { controller }, slots) })
  return app.use(material).use(createPinia()).use(router).mount(target)
}
