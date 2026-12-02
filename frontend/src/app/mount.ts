import { createPinia } from 'pinia'
import { createApp, h } from 'vue'
import type { Slots } from 'vue'
import type { Router } from 'vue-router'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/noto-sans-sc'
import '../ui/engines/md3e/styles.css'
import '../ui/shell.css'
import '../ui/motion/motion.css'
import BaniraUi from './BaniraUi.vue'
import type { UiController } from './controller'
import { createBaniraRouter } from './router'

export function mountBanira(controller: UiController, target: string | Element, router: Router = createBaniraRouter(), slots?: Slots) {
  const app = createApp({ render: () => h(BaniraUi, { controller }, slots) })
  return app.use(createPinia()).use(router).mount(target)
}
