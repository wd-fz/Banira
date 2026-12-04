import { createRouter, createWebHistory } from 'vue-router'
import type { RouterHistory, RouteRecordRaw } from 'vue-router'
import type { Role } from './models'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    role?: Role
    section?: string
    bare?: boolean
  }
}

const routes = [
  { path: '/', redirect: { name: 'login' } },
  { path: '/login', name: 'login', component: () => import('../views/auth/LoginView.vue'), meta: { title: '登录', bare: true } },
  { path: '/appearance', name: 'appearance', component: () => import('../views/settings/SettingsView.vue'), meta: { title: '外观设置', bare: true } },
  { path: '/change-password', name: 'change-password', component: () => import('../views/auth/PasswordView.vue'), meta: { title: '修改初始密码', bare: true } },
  { path: '/admin', name: 'admin-home', component: () => import('../views/admin/AdminView.vue'), meta: { title: '管理后台', role: 'admin', section: 'admin-home' } },
  { path: '/student/assignments', name: 'student-assignments', component: () => import('../views/student/AssignmentsView.vue'), meta: { title: '我的作业', role: 'student', section: 'student-assignments' } },
  { path: '/student/assignments/:id/work', name: 'student-attempt', component: () => import('../views/student/AttemptView.vue'), meta: { title: '作答', role: 'student', section: 'student-assignments' } },
  { path: '/student/assignments/:id/result', name: 'student-result', component: () => import('../views/student/ResultView.vue'), meta: { title: '作业成绩', role: 'student', section: 'student-grades' } },
  { path: '/student/grades', name: 'student-grades', component: () => import('../views/student/HistoryView.vue'), meta: { title: '成绩记录', role: 'student', section: 'student-grades' } },
  { path: '/student/review', name: 'student-review', component: () => import('../views/student/practice/ReviewView.vue'), meta: { title: '复习', role: 'student', section: 'student-review' } },
  { path: '/student/learn', name: 'student-learn', component: () => import('../views/ai/LearningView.vue'), meta: { title: 'AI 学习助手', role: 'student', section: 'student-review' } },
  { path: '/student/learn/:id', name: 'student-learn-session', component: () => import('../views/ai/ConversationView.vue'), meta: { title: '学习会话', role: 'student', section: 'student-review' } },
  { path: '/student/practice/:id', name: 'student-practice', component: () => import('../views/student/practice/PracticeView.vue'), meta: { title: '练习作答', role: 'student', section: 'student-review' } },
  { path: '/student/practice/history', name: 'student-practice-history', component: () => import('../views/student/practice/PracticeResults.vue'), meta: { title: '练习记录', role: 'student', section: 'student-review' } },
  { path: '/student/practice/results/:id', name: 'student-practice-result', component: () => import('../views/student/practice/PracticeResults.vue'), meta: { title: '练习结果', role: 'student', section: 'student-review' } },
  { path: '/student/live', name: 'student-live', component: () => import('../views/live/ClassroomsView.vue'), meta: { title: '实时课堂', role: 'student', section: 'student-live' } },
  { path: '/student/live/:id', name: 'student-live-room', component: () => import('../views/live/ClassroomView.vue'), meta: { title: '参加课堂', role: 'student', section: 'student-live' } },
  { path: '/teacher', name: 'teacher-home', component: () => import('../views/teacher/DashboardView.vue'), meta: { title: '教师工作台', role: 'teacher', section: 'teacher-home' } },
  { path: '/teacher/classes', name: 'teacher-classes', component: () => import('../views/teacher/ClassesView.vue'), meta: { title: '班级管理', role: 'teacher', section: 'teacher-classes' } },
  { path: '/teacher/classes/:id', name: 'teacher-class', component: () => import('../views/teacher/ClassView.vue'), meta: { title: '班级详情', role: 'teacher', section: 'teacher-classes' } },
  { path: '/teacher/templates', name: 'teacher-templates', component: () => import('../views/teacher/TemplatesView.vue'), meta: { title: '作业模板', role: 'teacher', section: 'teacher-templates' } },
  { path: '/teacher/templates/:id', name: 'teacher-template', component: () => import('../views/teacher/TemplateView.vue'), meta: { title: '模板详情', role: 'teacher', section: 'teacher-templates' } },
  { path: '/teacher/drafts', name: 'teacher-drafts', component: () => import('../views/teacher/editor/DraftsView.vue'), meta: { title: '作业草稿', role: 'teacher', section: 'teacher-templates' } },
  { path: '/teacher/drafts/:id', name: 'teacher-editor', component: () => import('../views/teacher/editor/HomeworkEditor.vue'), meta: { title: '编辑作业', role: 'teacher', section: 'teacher-templates' } },
  { path: '/teacher/ai', name: 'teacher-ai', component: () => import('../views/ai/GenerateView.vue'), meta: { title: 'AI 出题助手', role: 'teacher', section: 'teacher-templates' } },
  { path: '/teacher/ai/:id', name: 'teacher-ai-generation', component: () => import('../views/ai/GenerationView.vue'), meta: { title: '审核 AI 候选题', role: 'teacher', section: 'teacher-templates' } },
  { path: '/teacher/question-bank', name: 'teacher-bank', component: () => import('../views/teacher/editor/BankView.vue'), meta: { title: '私人题库', role: 'teacher', section: 'teacher-templates' } },
  { path: '/teacher/question-bank/:id', name: 'teacher-bank-item', component: () => import('../views/teacher/editor/BankItemView.vue'), meta: { title: '题库题目', role: 'teacher', section: 'teacher-templates' } },
  { path: '/teacher/publish', name: 'teacher-publish', component: () => import('../views/teacher/PublishView.vue'), meta: { title: '发布作业', role: 'teacher', section: 'teacher-publish' } },
  { path: '/teacher/publish/:id', name: 'teacher-publication', component: () => import('../views/teacher/PublicationView.vue'), meta: { title: '发布详情', role: 'teacher', section: 'teacher-publish' } },
  { path: '/teacher/schedules', name: 'teacher-schedule', component: () => import('../views/teacher/ScheduleView.vue'), meta: { title: '定时发布', role: 'teacher', section: 'teacher-publish' } },
  { path: '/teacher/publish/:id/supplement', name: 'teacher-supplement', component: () => import('../views/teacher/SupplementView.vue'), meta: { title: '补发学生', role: 'teacher', section: 'teacher-publish' } },
  { path: '/teacher/submissions', name: 'teacher-submissions', component: () => import('../views/teacher/SubmissionsView.vue'), meta: { title: '提交与批改', role: 'teacher', section: 'teacher-submissions' } },
  { path: '/teacher/submissions/:id', name: 'teacher-grade', component: () => import('../views/teacher/GradeView.vue'), meta: { title: '批改答卷', role: 'teacher', section: 'teacher-submissions' } },
  { path: '/teacher/analytics', name: 'teacher-analytics', component: () => import('../views/teacher/AnalyticsView.vue'), meta: { title: '学情分析', role: 'teacher', section: 'teacher-analytics' } },
  { path: '/teacher/exports', name: 'teacher-exports', component: () => import('../views/teacher/ExportsView.vue'), meta: { title: 'Excel 导出', role: 'teacher', section: 'teacher-analytics' } },
  { path: '/teacher/live', name: 'teacher-live', component: () => import('../views/live/ClassroomsView.vue'), meta: { title: '实时课堂', role: 'teacher', section: 'teacher-live' } },
  { path: '/teacher/live/:id', name: 'teacher-live-room', component: () => import('../views/live/ClassroomView.vue'), meta: { title: '课堂控制台', role: 'teacher', section: 'teacher-live' } },
  { path: '/teacher/live/:id/projection', name: 'teacher-live-projection', component: () => import('../views/live/ClassroomView.vue'), meta: { title: '课堂投影', role: 'teacher', section: 'teacher-live' } },
  { path: '/settings', name: 'settings', component: () => import('../views/settings/SettingsView.vue'), meta: { title: '个人与外观', section: 'settings' } },
  { path: '/:pathMatch(.*)*', redirect: { name: 'login' } },
] satisfies RouteRecordRaw[]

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
