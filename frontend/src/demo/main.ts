import { h } from 'vue'
import { createWebHashHistory } from 'vue-router'
import { readDeviceAppearance, switchInterface } from '../app/interfaceMode'
import { createBaniraRouter } from '../app/router'
import { createDemoController } from './controller'

const router = createBaniraRouter(createWebHashHistory(import.meta.env.BASE_URL))
const { controller, role, choose } = createDemoController(router)
async function start() {
  const appearance = controller.viewer.value?.appearance ?? readDeviceAppearance()
  if (appearance.uiEngine === 'html') {
    switchInterface(controller, location.hash.slice(1) || '/', 'html')
    return
  }
  const [{ mountBanira }, { default: DemoToolbar }] = await Promise.all([import('../app/mount'), import('./DemoToolbar.vue')])
  mountBanira(controller, '#app', router, {
    toolbar: () => [h(DemoToolbar, { role: role.value, onChoose: choose })],
  })
}

void start().catch(() => {
  document.querySelector('#app')?.prepend('界面加载失败，请重试或打开极简 HTML。')
})
