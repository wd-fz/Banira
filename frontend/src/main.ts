import { mountBanira } from './app/mount'
import { createBaniraRouter } from './app/router'
import { createServiceController } from './app/serviceController'

const router = createBaniraRouter()
const { controller, initialize } = createServiceController(router)
void initialize().finally(() => mountBanira(controller, '#app', router))
