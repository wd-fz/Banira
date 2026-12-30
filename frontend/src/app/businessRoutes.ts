import type { RouteRecordRaw } from 'vue-router'

export const adminRoutes = [
  { path: '/admin', name: 'admin-home', component: () => import('../views/admin/AdminView.vue'), meta: { title: '管理后台', role: 'admin', section: 'admin-home' } },
] satisfies RouteRecordRaw[]

export const teacherRoutes = [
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
  { path: '/teacher/analytics/:id/discussion', name: 'teacher-discussion', component: () => import('../views/teacher/DiscussionView.vue'), meta: { title: '匿名讲评', role: 'teacher', section: 'teacher-analytics' } },
  { path: '/teacher/analytics/warnings', name: 'teacher-warnings', component: () => import('../views/teacher/WarningsView.vue'), meta: { title: '学情预警', role: 'teacher', section: 'teacher-analytics' } },
  { path: '/teacher/analytics', name: 'teacher-analytics', component: () => import('../views/teacher/AnalyticsView.vue'), meta: { title: '学情分析', role: 'teacher', section: 'teacher-analytics' } },
  { path: '/teacher/exports', name: 'teacher-exports', component: () => import('../views/teacher/ExportsView.vue'), meta: { title: 'Excel 导出', role: 'teacher', section: 'teacher-analytics' } },
  { path: '/teacher/live', name: 'teacher-live', component: () => import('../views/live/ClassroomsView.vue'), meta: { title: '实时课堂', role: 'teacher', section: 'teacher-live' } },
  { path: '/teacher/live/:id', name: 'teacher-live-room', component: () => import('../views/live/ClassroomView.vue'), meta: { title: '课堂控制台', role: 'teacher', section: 'teacher-live' } },
  { path: '/teacher/live/:id/projection', name: 'teacher-live-projection', component: () => import('../views/live/ClassroomView.vue'), meta: { title: '课堂投影', role: 'teacher', section: 'teacher-live' } },
] satisfies RouteRecordRaw[]
