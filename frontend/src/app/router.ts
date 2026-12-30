import { adminRoutes, teacherRoutes } from './businessRoutes'
import { createRouter, createWebHistory } from 'vue-router'
import type { RouteLocationNormalizedLoaded, RouteLocationRaw, RouterHistory, RouteRecordRaw } from 'vue-router'
import { roleHome, type Role, type Viewer } from './models'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    role?: Role
    section?: string
    bare?: boolean
    /** Answering: on a phone the page's own bars replace the app's, which leaves the screen to the question. */
    focus?: boolean
  }
}

export const loadLogin = () => import('../views/auth/LoginView.vue')

const routes = [
  { path: '/', redirect: { name: 'login' } },
  { path: '/login', name: 'login', component: loadLogin, meta: { title: '登录', bare: true } },
  { path: '/appearance', name: 'appearance', component: () => import('../views/settings/SettingsView.vue'), meta: { title: '外观设置', bare: true } },
  { path: '/change-password', name: 'change-password', component: () => import('../views/auth/PasswordView.vue'), meta: { title: '修改初始密码', bare: true } },
  ...adminRoutes,
  { path: '/student/assignments', name: 'student-assignments', component: () => import('../views/student/AssignmentsView.vue'), meta: { title: '我的作业', role: 'student', section: 'student-assignments' } },
  { path: '/student/assignments/:id/work', name: 'student-attempt', component: () => import('../views/student/AttemptView.vue'), meta: { title: '作答', role: 'student', section: 'student-assignments', focus: true } },
  { path: '/student/assignments/:id/result', name: 'student-result', component: () => import('../views/student/ResultView.vue'), meta: { title: '作业成绩', role: 'student', section: 'student-grades' } },
  { path: '/student/grades', name: 'student-grades', component: () => import('../views/student/HistoryView.vue'), meta: { title: '成绩记录', role: 'student', section: 'student-grades' } },
  { path: '/student/review', name: 'student-review', component: () => import('../views/student/practice/ReviewView.vue'), meta: { title: '复习', role: 'student', section: 'student-review' } },
  { path: '/student/learn', name: 'student-learn', component: () => import('../views/ai/LearningView.vue'), meta: { title: 'AI 学习助手', role: 'student', section: 'student-review' } },
  { path: '/student/learn/:id', name: 'student-learn-session', component: () => import('../views/ai/ConversationView.vue'), meta: { title: '学习会话', role: 'student', section: 'student-review' } },
  { path: '/student/practice/:id', name: 'student-practice', component: () => import('../views/student/practice/PracticeView.vue'), meta: { title: '练习作答', role: 'student', section: 'student-review', focus: true } },
  { path: '/student/practice/history', name: 'student-practice-history', component: () => import('../views/student/practice/PracticeResults.vue'), meta: { title: '练习记录', role: 'student', section: 'student-review' } },
  { path: '/student/practice/results/:id', name: 'student-practice-result', component: () => import('../views/student/practice/PracticeResults.vue'), meta: { title: '练习结果', role: 'student', section: 'student-review' } },
  { path: '/student/live', name: 'student-live', component: () => import('../views/live/ClassroomsView.vue'), meta: { title: '实时课堂', role: 'student', section: 'student-live' } },
  { path: '/student/live/:id', name: 'student-live-room', component: () => import('../views/live/ClassroomView.vue'), meta: { title: '参加课堂', role: 'student', section: 'student-live' } },
  ...teacherRoutes,
  { path: '/settings', name: 'settings', component: () => import('../views/settings/SettingsView.vue'), meta: { title: '个人与外观', section: 'settings' } },
  { path: '/:pathMatch(.*)*', redirect: { name: 'login' } },
] satisfies RouteRecordRaw[]

// Both interfaces must preserve the MCP request through login and an initial password change.
export function accountRedirect(route: RouteLocationNormalizedLoaded, viewer: Viewer | null): RouteLocationRaw | undefined {
  const mcp = typeof route.query.mcp === 'string' ? route.query.mcp : undefined
  const query = mcp && (!viewer || viewer.role === 'teacher') ? { mcp } : {}
  const legacyMcp = route.name === 'settings' && mcp
  if (!viewer) {
    if (route.name === 'change-password' || legacyMcp || (route.name === 'teacher-home' && mcp)) {
      return { name: 'login', query }
    }
  } else if (viewer.mustChangePassword) {
    if (route.name !== 'appearance' && route.name !== 'change-password') return { name: 'change-password', query }
  } else if (route.name === 'login' || route.name === 'change-password' || (legacyMcp && viewer.role === 'teacher')) {
    return { name: roleHome[viewer.role], query }
  }
}

const emptyPage = { render: () => null }

export function createBaniraRouter(history: RouterHistory = createWebHistory(), lite = false) {
  const positions = new Map<string, number>()
  const entries = new Map<number, number>()
  let entry = Number(history.state.position)
  const router = createRouter({
    history,
    // Keep route names and permissions identical without resolving the styled page modules.
    routes: lite ? routes.map(route => route.component ? { ...route, component: emptyPage } : route) : routes,
    scrollBehavior(to, from, savedPosition) {
      if (!savedPosition && to.path === from.path) return
      const back = from.params.id && !to.params.id && (to.meta.section === from.meta.section || to.name === 'student-assignments')
      const top = savedPosition ? entries.get(Number(history.state.position)) ?? savedPosition.top : back ? positions.get(to.fullPath) : 0
      // The outgoing page is pinned in place while it leaves, so the new
      // page can take its scroll position at once.
      return { left: savedPosition?.left ?? 0, top: top ?? 0, behavior: 'instant' } as const
    },
  })
  router.beforeEach((to, from) => {
    if (from.name && to.fullPath !== from.fullPath) { const top = scrollY; positions.set(from.fullPath, top); entries.set(entry, top) }
  })
  router.afterEach((_to, _from, failure) => { if (!failure) entry = Number(history.state.position) })
  return router
}
