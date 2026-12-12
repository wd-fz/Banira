import { createM3UI } from '@m3ui-vue/m3ui-vue'
import { createPinia } from 'pinia'
import { createApp } from 'vue'
import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import { adminRoutes, teacherRoutes } from '../app/businessRoutes'
import '../ui/engines/md3e/styles.css'
import '../ui/base.css'
import Operations from './Operations.vue'
import './operations.css'

const diagnostics = ['overview', 'monitor', 'services', 'database', 'backup', 'network', 'requests', 'logs', 'audit', 'session']
const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    ...adminRoutes,
    ...teacherRoutes,
    ...diagnostics.map(name => ({
      path: '/' + name, name: 'ops-' + name, component: Operations, meta: { diagnostic: name },
    })),
    { path: '/:pathMatch(.*)*', redirect: '/overview' },
  ] satisfies RouteRecordRaw[],
})
createApp(Operations).use(createPinia()).use(createM3UI()).use(router).mount('#ops')
