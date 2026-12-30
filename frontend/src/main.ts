import { readDeviceAppearance, switchInterface } from './app/interfaceMode'
import { createBaniraRouter, loadLogin } from './app/router'
import { createServiceController } from './app/serviceController'

const router = createBaniraRouter()
const { controller, initialize } = createServiceController(router)

async function start() {
  await initialize()
  const appearance = controller.viewer.value?.appearance ?? readDeviceAppearance()
  if (appearance.uiEngine === 'html') {
    switchInterface(controller, location.pathname + location.search + location.hash, 'html')
    return
  }
  // A student opening an assignment link may go offline without ever visiting the login route.
  const [{ mountBanira }] = await Promise.all([
    import('./app/mount'),
    controller.viewer.value?.studentSession && loadLogin(),
  ])
  mountBanira(controller, '#app', router)
}

void start().catch(() => {
  const app = document.querySelector('#app')
  app?.prepend('界面加载失败，请重试或打开极简 HTML。')
})
