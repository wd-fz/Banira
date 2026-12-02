import { h } from 'vue'
import { createWebHashHistory } from 'vue-router'
import { mountBanira } from '../app/mount'
import { createBaniraRouter } from '../app/router'
import { createDemoController } from './controller'
import DemoToolbar from './DemoToolbar.vue'

const router = createBaniraRouter(createWebHashHistory(import.meta.env.BASE_URL))
const { controller, role, choose } = createDemoController(router)
mountBanira(controller, '#app', router, {
  toolbar: () => [h(DemoToolbar, { role: role.value, onChoose: choose })],
})
