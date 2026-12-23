<script setup lang="ts">
import { computed, defineAsyncComponent, h, onUnmounted, provide, ref, watchEffect } from 'vue'
import type { Component } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { uiControllerKey } from '../app/controller'
import type { Pages, UiController } from '../app/controller'
import { readDeviceAppearance } from '../app/interfaceMode'
import { roleHome, type SchoolRole } from '../app/models'
import { useOperation } from '../app/useOperation'
import LiteAccount from './LiteAccount.vue'
import LiteNotice from './LiteNotice.vue'
import OfflineStatus from '../ui/components/OfflineStatus.vue'

function lazy(loader: () => Promise<{ default: Component }>) {
  return defineAsyncComponent({
    loader,
    loadingComponent: { render: () => h('p', { role: 'status' }, '正在加载…') },
    errorComponent: { render: () => h('p', { role: 'alert' }, '页面加载失败，请刷新重试。') },
  })
}

const LiteAttempt = lazy(() => import('./LiteAttempt.vue'))
const LiteClasses = lazy(() => import('./LiteClasses.vue'))
const LitePublications = lazy(() => import('./LitePublications.vue'))
const LiteReview = lazy(() => import('./LiteReview.vue'))
const LiteStudent = lazy(() => import('./LiteStudent.vue'))
const LiteTemplates = lazy(() => import('./LiteTemplates.vue'))
const AuthorDrafts = lazy(() => import('../views/teacher/editor/DraftsView.vue'))
const AuthorEditor = lazy(() => import('../views/teacher/editor/EditorWorkspace.vue'))
const BankView = lazy(() => import('../views/teacher/editor/BankView.vue'))
const BankItem = lazy(() => import('../views/teacher/editor/BankItemView.vue'))
const Schedule = lazy(() => import('../views/teacher/ScheduleView.vue'))
const Supplement = lazy(() => import('../views/teacher/SupplementView.vue'))
const Admin = lazy(() => import('../views/admin/AdminView.vue'))
const Review = lazy(() => import('../views/student/practice/ReviewView.vue'))
const Practice = lazy(() => import('../views/student/practice/PracticeView.vue'))
const PracticeResults = lazy(() => import('../views/student/practice/PracticeResults.vue'))
const Classrooms = lazy(() => import('../views/live/ClassroomsView.vue'))
const Classroom = lazy(() => import('../views/live/ClassroomView.vue'))
const AiGenerate = lazy(() => import('../views/ai/GenerateView.vue'))
const AiGeneration = lazy(() => import('../views/ai/GenerationView.vue'))
const AiLearn = lazy(() => import('../views/ai/LearningView.vue'))
const AiConversation = lazy(() => import('../views/ai/ConversationView.vue'))
const Exports = lazy(() => import('../views/teacher/ExportsView.vue'))
const nativeForms = new Set([
  'teacher-drafts', 'teacher-editor', 'teacher-bank', 'teacher-bank-item', 'teacher-schedule', 'teacher-supplement',
  'admin-home', 'student-review', 'student-practice', 'student-practice-history', 'student-practice-result',
  'student-live', 'student-live-room', 'teacher-live', 'teacher-live-room', 'teacher-live-projection',
  'student-learn', 'student-learn-session', 'teacher-ai', 'teacher-ai-generation',
  'teacher-discussion', 'teacher-exports',
])

const props = defineProps<{ controller: UiController; choose?: (role: SchoolRole) => unknown }>()
const { viewer, pages } = props.controller
provide(uiControllerKey, props.controller)
const route = useRoute()
const router = useRouter()
const { run, pending, error } = useOperation(props.controller)

const navigation = {
  admin: ['admin-home', 'settings'],
  teacher: ['teacher-home', 'teacher-classes', 'teacher-templates', 'teacher-publish', 'teacher-submissions', 'teacher-analytics', 'teacher-live', 'settings'],
  student: ['student-assignments', 'student-grades', 'student-review', 'student-live', 'settings'],
}

const views: Record<string, Component> = {
  'admin-home': Admin,
  login: LiteAccount,
  appearance: LiteAccount,
  'change-password': LiteAccount,
  settings: LiteAccount,
  'student-assignments': LiteStudent,
  'student-attempt': LiteAttempt,
  'student-grades': LiteStudent,
  'student-result': LiteStudent,
  'student-review': Review,
  'student-practice': Practice,
  'student-practice-history': PracticeResults,
  'student-practice-result': PracticeResults,
  'student-live': Classrooms,
  'student-live-room': Classroom,
  'student-learn': AiLearn,
  'student-learn-session': AiConversation,
  'teacher-live': Classrooms,
  'teacher-live-room': Classroom,
  'teacher-live-projection': Classroom,
  'teacher-home': LitePublications,
  'teacher-classes': LiteClasses,
  'teacher-class': LiteClasses,
  'teacher-templates': LiteTemplates,
  'teacher-template': LiteTemplates,
  'teacher-drafts': AuthorDrafts,
  'teacher-editor': AuthorEditor,
  'teacher-ai': AiGenerate,
  'teacher-ai-generation': AiGeneration,
  'teacher-bank': BankView,
  'teacher-bank-item': BankItem,
  'teacher-publish': LitePublications,
  'teacher-publication': LitePublications,
  'teacher-schedule': Schedule,
  'teacher-supplement': Supplement,
  'teacher-submissions': LiteReview,
  'teacher-grade': LiteReview,
  'teacher-discussion': lazy(() => import('../views/teacher/DiscussionView.vue')),
  'teacher-analytics': LiteReview,
  'teacher-exports': Exports,
}

const canRead = computed(() => route.meta.bare || Boolean(viewer.value && !viewer.value.mustChangePassword
  && (!route.meta.role || route.meta.role === viewer.value.role)))
const page = computed(() => canRead.value ? pages?.[route.name as keyof Pages]?.(route) : undefined)
const dark = matchMedia('(prefers-color-scheme: dark)')
const systemDark = ref(dark.matches)
function updateSystem() { systemDark.value = dark.matches }
dark.addEventListener('change', updateSystem)
onUnmounted(() => dark.removeEventListener('change', updateSystem))

watchEffect(() => {
  const appearance = viewer.value?.appearance ?? readDeviceAppearance()
  const mode = appearance.colorMode === 'system' ? (systemDark.value ? 'dark' : 'light') : appearance.colorMode
  document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', mode)
  props.controller.setTheme?.({
    uiEngine: 'html', colorMode: mode, animations: false, accent: appearance.accent,
    tokens: mode === 'light'
      ? { primary: '#0000ee', surface: '#ffffff', onSurface: '#000000' }
      : { primary: '#9e9eff', surface: '#121212', onSurface: '#ffffff' },
  })
})

watchEffect(() => {
  if (!route.name) return
  document.title = (route.meta.title ?? '信息技术作业') + ' · Banira'
  if (viewer.value?.mustChangePassword && !['appearance', 'change-password'].includes(String(route.name))) {
    void router.replace({ name: 'change-password', query: { mcp: route.query.mcp } })
  } else if (viewer.value && !viewer.value.mustChangePassword && ['login', 'change-password'].includes(String(route.name))) {
    void router.replace(viewer.value.role === 'teacher' && route.query.mcp
      ? { name: 'settings', query: { mcp: route.query.mcp } }
      : { name: roleHome[viewer.value.role] })
  } else if (!viewer.value && route.name === 'change-password') {
    void router.replace({ name: 'login' })
  }
})

async function logout() {
  if (await run({ type: 'logout' })) void router.replace({ name: 'login' })
}
</script>

<template>
  <div data-ui-engine="html" data-motion="reduced">
    <header v-if="route.name !== 'teacher-live-projection' && route.name !== 'teacher-discussion'">
      <p><strong>Banira</strong> · 极简 HTML</p>
      <p v-if="choose">
        前端演示（虚构数据）
        <button type="button" :aria-pressed="viewer?.role === 'student'" @click="choose('student')">学生端</button>
        <button type="button" :aria-pressed="viewer?.role === 'teacher'" @click="choose('teacher')">教师端</button>
        <RouterLink :to="{ name: 'admin-home', query: { tab: 'updates' } }">系统更新演示</RouterLink>
      </p>
      <nav v-if="viewer && !route.meta.bare && canRead" aria-label="主导航">
        <ul>
          <li v-for="name in navigation[viewer.role]" :key="name">
            <RouterLink :to="{ name }">{{ router.resolve({ name }).meta.title }}</RouterLink>
          </li>
        </ul>
      </nav>
      <button v-if="viewer && !choose" type="button" :disabled="pending" @click="logout">退出登录</button>
      <hr>
    </header>
    <main>
      <h1>{{ route.meta.title ?? '信息技术作业' }}</h1>
      <OfflineStatus />
      <LiteNotice :error="error" />
      <p v-if="!canRead">
        {{ viewer ? '此页面需要相应的角色。' : '请先登录。' }}
        <RouterLink :to="{ name: viewer ? roleHome[viewer.role] : 'login' }">{{ viewer ? '返回工作台' : '去登录' }}</RouterLink>
      </p>
      <p v-else-if="page?.status === 'loading'" role="status">正在加载…</p>
      <template v-else-if="page?.status === 'error'">
        <LiteNotice :error="page.message" />
        <button type="button" :disabled="pending" @click="run({ type: 'page:reload', path: route.fullPath })">重新加载</button>
      </template>
      <RouterView v-else v-slot="{ route: current }">
        <component :is="views[String(current.name)]" :key="current.path" :model="page?.data"
          v-bind="nativeForms.has(String(current.name)) ? { lite: true } : {}" />
      </RouterView>
    </main>
  </div>
</template>
