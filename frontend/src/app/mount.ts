import { createPinia } from 'pinia'
import { createApp } from 'vue'
import type { Router } from 'vue-router'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/noto-sans-sc'
import '../ui/engines/md3e/styles.css'
import BaniraUi from './BaniraUi.vue'
import type { UiController } from './controller'
import { createBaniraRouter } from './router'

export function mountBanira(controller: UiController, target: string | Element, router: Router = createBaniraRouter()) {
  return createApp(BaniraUi, { controller }).use(createPinia()).use(router).mount(target)
}
