import { createApp } from 'vue'
import { createWebHashHistory } from 'vue-router'
import { createBaniraRouter } from '../app/router'
import LiteApp from './LiteApp.vue'

const router = createBaniraRouter(createWebHashHistory(), true)

async function start() {
  if (import.meta.env.MODE === 'pages') {
    const { createDemoController } = await import('../demo/controller')
    const { controller, choose } = createDemoController(router)
    createApp(LiteApp, { controller, choose }).use(router).mount('#app')
  } else {
    const { createServiceController } = await import('../app/serviceController')
    const { controller, initialize } = createServiceController(router, { lite: true })
    await initialize()
    createApp(LiteApp, { controller }).use(router).mount('#app')
  }
}

void start().catch(() => {
  const app = document.querySelector('#app')
  if (app) app.textContent = '暂时无法打开工作台，请刷新重试。'
})
