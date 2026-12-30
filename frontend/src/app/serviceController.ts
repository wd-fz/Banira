import { createStudentSession } from './studentSession'
import { teacherMcp } from './mcp'
import { ref, shallowRef, watch } from 'vue'
import type { RouteLocationNormalized, RouteLocationNormalizedLoaded, Router } from 'vue-router'
import { adminTabs, type AdminPage, type AdminTab, type UpdatePage } from './admin'
import { ApiFailure, createApi, type BaniraApi } from './api'
import type { Outcome, Pages, Resource, UiAction, UiController } from './controller'
import { downloadBlob } from './download'
import { createDraftSession, removeDraft } from './draftSession'
import { clearPersonalDrafts, retainSessionDrafts, setPersonalDrafts } from './draftPersistence'
import type { ServerDraft } from './draftSession'
import { configureSchoolTimeZone } from './format'
import { createHtmlBridge } from './htmlBridge'
import type { AssemblyPreview, BankQuestion, TeacherDraft } from './homeworkEditor'
import type { Attempt, SourceFiles, StudentResult, TemplateDetail, Viewer } from './models'
import type { SpreadsheetPreview } from './publications'
import type { PracticeResult, PracticeSet, Recommendation, ReviewItem } from './practice'
import type { ListPage } from './models'
import type { LiveReceipt } from './live'

type PageName = keyof Pages
type PageData = Pages[PageName]
type Payload = Omit<Extract<Outcome, { ok: true }>, 'ok'>
const refreshablePages = new Set<PageName>([
  'teacher-live-room', 'teacher-live-projection', 'student-live', 'student-live-room',
  'teacher-ai-generation', 'student-learn-session',
  'teacher-exports', 'teacher-home',
])

function param(route: RouteLocationNormalized) {
  return encodeURIComponent(String(route.params.id ?? ''))
}

function query(route: RouteLocationNormalized, names: string[]) {
  const fields = new URLSearchParams()
  for (const name of names) {
    if (typeof route.query[name] === 'string') fields.set(name, route.query[name])
  }
  const encoded = fields.toString()
  return encoded ? `?${encoded}` : ''
}

const endpoints: Record<PageName, (route: RouteLocationNormalized) => string> = {
  'admin-home': route => `/admin/${adminTab(route)}${query(route, ['page', 'q', 'role', 'state'])}`,
  'student-assignments': route => `/student/assignments${query(route, ['page', 'status', 'q'])}`,
  'student-attempt': route => `/student/assignments/${param(route)}`,
  'student-grades': route => `/student/grades${query(route, ['page'])}`,
  'student-result': route => `/student/assignments/${param(route)}/result`,
  'student-review': route => `/student/review-items${query(route, ['page', 'knowledge', 'kind', 'assignment', 'status', 'due'])}`,
  'student-practice': route => `/student/practice/sets/${param(route)}`,
  'student-practice-result': route => `/student/practice/attempts/${param(route)}`,
  'student-practice-history': route => `/student/practice/attempts${query(route, ['page'])}`,
  'student-live': route => `/student/live-quizzes${query(route, ['page'])}`,
  'student-live-room': route => `/student/live-quizzes/${param(route)}/state`,
  'student-learn': route => `/student/ai/conversations${query(route, ['page'])}`,
  'student-learn-session': route => `/student/ai/conversations/${param(route)}${query(route, ['page'])}`,
  'teacher-live': route => `/teacher/live-quizzes${query(route, ['page'])}`,
  'teacher-live-room': route => `/teacher/live-quizzes/${param(route)}`,
  'teacher-live-projection': route => `/teacher/live-quizzes/${param(route)}/projection`,
  'teacher-home': () => '/teacher/dashboard',
  'teacher-classes': route => `/teacher/classes${query(route, ['page', 'deleted'])}`,
  'teacher-class': route => `/teacher/classes/${param(route)}${query(route, ['page', 'q'])}`,
  'teacher-templates': route => `/teacher/homeworks${query(route, ['page'])}`,
  'teacher-template': route => `/teacher/homeworks/${param(route)}/versions`,
  'teacher-drafts': route => `/teacher/homework-drafts${query(route, ['page'])}`,
  'teacher-editor': route => `/teacher/homework-drafts/${param(route)}`,
  'teacher-ai': route => `/teacher/ai/generations${query(route, ['page'])}`,
  'teacher-ai-generation': route => `/teacher/ai/generations/${param(route)}`,
  'teacher-bank': route => `/teacher/question-bank${query(route, ['page', 'q', 'kind', 'chapter', 'knowledge', 'difficulty', 'status'])}`,
  'teacher-bank-item': route => `/teacher/question-bank/${param(route)}${query(route, ['page'])}`,
  'teacher-publish': route => `/teacher/assignments${query(route, ['page', 'deleted'])}`,
  'teacher-publication': route => `/teacher/assignments/${param(route)}`,
  'teacher-schedule': route => `/teacher/scheduled-publications${query(route, ['page'])}`,
  'teacher-supplement': route => `/teacher/assignments/${param(route)}/supplement${query(route, ['page'])}`,
  'teacher-submissions': route => `/teacher/submissions${query(route, ['page', 'assignment', 'status', 'class', 'q'])}`,
  'teacher-grade': route => `/teacher/submissions/${param(route)}${query(route, ['status', 'class', 'q'])}`,
  // One dataset serves every analytics view and filter, which the page computes itself.
  'teacher-discussion': route => `/teacher/analytics/assignments/${param(route)}/discussion${query(route, ['class', 'from', 'to', 'basis'])}`,
  'teacher-analytics': () => '/teacher/analytics',
  'teacher-warnings': route => `/teacher/analytics/warnings${query(route, ['class', 'kind', 'from', 'to', 'page'])}`,
  'teacher-exports': route => `/teacher/exports${query(route, ['page'])}`,
}

function adminTab(route: RouteLocationNormalized): AdminTab {
  return adminTabs.find(tab => tab === route.query.tab) ?? 'overview'
}

/** The lite interface has no client-side analytics: it reads each assignment's or student's figures from the server. */
function liteAnalytics(route: RouteLocationNormalized) {
  const mode = route.query.mode === 'student' ? 'students' : 'assignments'
  const id = mode === 'students' ? route.query.student : route.query.assignment
  const base = '/teacher/analytics'
  return typeof id === 'string' && id ? `${base}/${mode}/${encodeURIComponent(id)}${query(route, ['class', 'from', 'to'])}` : base
}

function upload(file: File, questionsFile?: File) {
  const form = new FormData()
  form.append('file', file)
  if (questionsFile) form.append('questionsFile', questionsFile)
  return form
}

export function createServiceController(router: Router, options: {
  lite?: boolean
  api?: BaniraApi
  operationsIdentity?: Viewer
} = {}) {
  const endpoint = (name: PageName, route: RouteLocationNormalized) =>
    options.lite && name === 'teacher-analytics' ? liteAnalytics(route) : endpoints[name](route)
  const api = options.api ?? createApi()
  const viewer = shallowRef<Viewer | null>(null)
  const ready = ref(false)
  const active = shallowRef<{ path: string; name: PageName; resource: Resource<PageData>; url?: string }>()
  const requestSubmit = shallowRef<string | null>(null)
  let loading: AbortController | undefined
  type Preparation = { route: RouteLocationNormalized; result?: Awaited<ReturnType<typeof readPage>> }
  let prepared: Preparation | undefined
  let draft: Awaited<ReturnType<typeof createDraftSession>> | undefined
  let attemptId: string | undefined
  let previewId: string | undefined
  let sourceFiles: SourceFiles | undefined

  function attempt() {
    const page = active.value
    return page?.name === 'student-attempt' && page.resource.status === 'ready' ? page.resource.data as Attempt : undefined
  }

  function patchAttempt(change: Partial<Attempt>) {
    const page = active.value
    const value = attempt()
    if (page && value) active.value = { ...page, resource: { status: 'ready', data: { ...value, ...change } } }
  }

  function templateDetails() {
    const page = active.value
    return page?.name === 'teacher-template' && page.resource.status === 'ready'
      ? { path: page.path, data: page.resource.data as TemplateDetail } : undefined
  }

  function restoredAnswers() {
    const item = attempt()
    return { answers: item?.answers, lockedQuestionIds: item?.confirmed?.map(entry => entry.question.id) ?? [] }
  }

  const bridge = createHtmlBridge({
    content() {
      const current = attempt()
      if (current?.editable && current.assignment.renderer === 'html') return {
        questions: current.questions.filter(question => question.type !== 'programming_full'),
        ...restoredAnswers(), answers: current.answers, deadlineAt: current.assignment.deadlineAt ?? '',
      }
      const version = previewId ? templateDetails()?.data.versions.find(item => item.id === previewId) : undefined
      if (version?.renderer === 'html') return {
        questions: version.questions.filter(question => question.type !== 'programming_full'),
        answers: {}, deadlineAt: '', readOnly: true,
      }
    },
    answer(questionId, value) { draft?.edit(questionId, value) },
    status(status) {
      const resource = attempt()?.html
      if (resource) patchAttempt({ html: { ...resource, status, message: status === 'error' ? 'HTML 作业未能建立连接。' : undefined } })
      const template = previewId && templateDetails()
      if (template) storePage('teacher-template', template.path, {
        ...template.data, versions: template.data.versions.map(version => version.id === previewId && version.html
          ? { ...version, html: { ...version.html, status } } : version),
      })
    },
    save() { void draft?.save().catch(() => undefined) },
    submit() { requestSubmit.value = attemptId ?? null },
  })

  function setIdentity(account: Viewer | null) {
    prepared = undefined
    if (account?.id !== viewer.value?.id) {
      loading?.abort()
      disposeAttempt()
      sourceFiles = undefined
      active.value = undefined
    }
    retainSessionDrafts(account?.id)
    const clearing = account?.personalDraftsAllowed ? clearPersonalDrafts(account.id, undefined, true) : clearPersonalDrafts()
    api.setAccount(account?.id)
    configureSchoolTimeZone(account?.schoolTimeZone)
    viewer.value = account
    return clearing.catch(() => undefined)
  }

  const studentSession = options.operationsIdentity ? undefined : createStudentSession(viewer, api,
    () => { void draft?.save().catch(() => undefined) },
    () => {
      api.resetToken()
      void setIdentity(null)
      void router.replace({ name: 'login' })
    },
  )

  function disposeAttempt() {
    bridge.attach(null)
    draft?.dispose()
    draft = undefined
    attemptId = undefined
    previewId = undefined
    requestSubmit.value = null
  }

  function storePage(name: PageName, path: string, data: PageData) {
    if (name === 'teacher-template' || name === 'teacher-templates') data = { ...data, sourceFiles }
    active.value = { name, path, resource: { status: 'ready', data } }
  }

  function canRead(route: RouteLocationNormalized, account: Viewer | null): account is Viewer {
    return Boolean(account && !account.mustChangePassword && route.meta.role === account.role && Object.hasOwn(endpoints, route.name as PageName))
  }

  async function updatePage(route: RouteLocationNormalized, signal?: AbortSignal): Promise<AdminPage> {
    const [status, history] = await Promise.all([
      api.get<UpdatePage['status']>('/admin/updates/status', { signal }),
      api.get<UpdatePage['history']>('/admin/updates/requests' + query(route, ['page']), { signal }),
    ])
    return { tab: 'updates', data: { status, history } }
  }

  async function learningStatus(signal?: AbortSignal) {
    try {
      return await api.get<{ enabled: boolean; canEnable?: boolean }>('/ai/status', { signal })
    } catch {
      return { enabled: false, canEnable: false }
    }
  }

  async function practiceResult(url: string, signal?: AbortSignal) {
    const [result, status] = await Promise.all([api.get<PracticeResult>(url, { signal }), learningStatus(signal)])
    return { ...result, aiEnabled: status.enabled }
  }

  async function readPage(route: RouteLocationNormalized, signal: AbortSignal) {
    const name = route.name as PageName
    const url = endpoint(name, route)
    try {
      if (name === 'student-attempt') {
        const [data, server] = await Promise.all([
          api.get<Omit<Attempt, 'answers' | 'draft'>>(url, { signal }),
          api.get<ServerDraft>(`${url}/draft`, { signal }),
        ])
        return { kind: 'attempt' as const, data, server }
      }
      if (name === 'teacher-bank-item') {
        const root = `/teacher/question-bank/${param(route)}`
        const [item, revisions] = await Promise.all([
          api.get<BankQuestion>(root, { signal }),
          api.get<Pages['teacher-bank-item']['revisions']>(`${root}/revisions${query(route, ['page'])}`, { signal }),
        ])
        return { kind: 'page' as const, data: { item, revisions } satisfies Pages['teacher-bank-item'] }
      }
      if (name === 'student-practice-result') {
        return { kind: 'page' as const, data: await practiceResult(url, signal) }
      }
      if (name === 'student-review') {
        const [items, recommendations, status] = await Promise.all([
          api.get<ListPage<ReviewItem>>(url, { signal }),
          api.get<{ items: Recommendation[] }>('/student/practice/recommendations', { signal }),
          learningStatus(signal),
        ])
        return { kind: 'page' as const, data: { items, recommendations: recommendations.items,
          aiEnabled: status.enabled, canEnableAI: status.canEnable } satisfies Pages['student-review'] }
      }
      if (name === 'student-live') {
        const quizzes = await api.get<Pages['student-live']['quizzes']>(url, { signal })
        return { kind: 'page' as const, data: { quizzes } satisfies Pages['student-live'] }
      }
      if (name === 'admin-home') {
        if (adminTab(route) === 'updates') return { kind: 'page' as const, data: await updatePage(route, signal) }
        const data = await api.get<AdminPage['data']>(url, { signal })
        return { kind: 'page' as const, data: { tab: adminTab(route), data } as AdminPage }
      }
      return { kind: 'page' as const, data: await api.get<PageData>(url, { signal }) }
    } catch (error) {
      return { kind: 'error' as const, error }
    }
  }

  // Only a confirmed route can install a new draft, iframe bridge or error.
  // The route object identifies this particular visit, even on back/forward.
  async function preparePage(to: RouteLocationNormalized, signal: AbortSignal) {
    prepared = undefined
    const account = viewer.value
    if (!ready.value || !canRead(to, account) || reusable(to)) return
    const entry: Preparation = { route: to }
    prepared = entry
    const result = await readPage(to, signal)
    if (!signal.aborted && prepared === entry) entry.result = result
  }

  /** A query change the endpoint ignores (analytics tabs and filters) keeps the data already on screen. */
  function reusable(route: RouteLocationNormalized) {
    const current = active.value
    const name = route.name as PageName
    return current?.name === name && current.resource.status === 'ready' && current.url === endpoint(name, route)
  }

  async function load(preserve = false) {
    loading?.abort()
    const route = router.currentRoute.value
    const name = route.name as PageName
    const account = viewer.value
    if (!canRead(route, account)) {
      disposeAttempt()
      active.value = undefined
      return
    }
    const controller = new AbortController()
    loading = controller
    const { signal } = controller
    const path = route.fullPath
    if (!preserve && reusable(route)) {
      active.value = { ...active.value!, path }
      return
    }
    const staged = !preserve && prepared?.route === route ? prepared.result : undefined
    // A refresh after a write also invalidates any overlapping destination read.
    if (preserve || prepared?.route === route) prepared = undefined
    disposeAttempt()
    if (!staged && (!preserve || active.value?.path !== path)) active.value = { name, path, resource: { status: 'loading' } }
    try {
      const result = staged ?? await readPage(route, signal)
      if (signal.aborted) return
      if (result.kind === 'error') throw result.error
      if (result.kind === 'attempt') {
        const { data, server } = result
        const id = data.assignment.id
        if (!data.editable) {
          removeDraft(account.id, id)
          if (['PENDING_JUDGE', 'PENDING_REVIEW', 'GRADED'].includes(data.assignment.status)) {
            await router.replace({ name: 'student-result', params: { id } })
            return
          }
        }
        const nextDraft = data.editable
          ? await createDraftSession(api, account.id, id, {
            versionId: data.assignment.versionId ?? id,
            allowPersonal: Boolean(account.personalDraftsAllowed),
            recheck: async () => {
              const identity = await api.get<Viewer | { viewer: null }>('/auth/me')
              if ('viewer' in identity || identity.id !== account.id || identity.mustChangePassword) {
                setIdentity(null)
                void router.replace({ name: 'login' })
                return false
              }
              if (!identity.personalDraftsAllowed) await setPersonalDrafts(account.id, false).catch(() => undefined)
              return true
            },
          }, server, (answers, state, submissionRetry, confirmed, retries, retryQuestion) => {
            if (attemptId !== id) return
            patchAttempt({ answers, draft: state, submissionRetry, confirmed, retries, retryQuestion })
            bridge.send('DRAFT_STATUS', { status: state.status === 'local-conflict' ? 'conflict' : state.status })
          })
          : undefined
        if (signal.aborted) {
          nextDraft?.dispose()
          return
        }
        storePage(name, path, { ...data, confirmed: server.confirmed, retries: server.retries, answers: server.answers, draft: { status: 'idle' } })
        attemptId = id
        draft = nextDraft
        draft?.report()
      } else {
        storePage(name, path, result.data)
        active.value = { ...active.value!, url: endpoint(name, route) }
      }
    } catch (error) {
      if (signal.aborted) return
      if (error instanceof ApiFailure && error.status === 401) {
        await setIdentity(null)
        return
      }
      active.value = { name, path, resource: { status: 'error', message: error instanceof Error ? error.message : '无法加载页面。' } }
      throw error
    }
  }

  watch([() => router.currentRoute.value.fullPath, () => viewer.value?.id, () => viewer.value?.mustChangePassword, ready], () => {
    if (ready.value) void load().catch(() => undefined)
  }, { immediate: true })

  async function refresh() {
    try { await load(true) } catch { /* A completed write remains completed if the next read fails. */ }
  }

  async function sessionAction(path: string, data: object) {
    const user = await api.change<Viewer>(path, 'POST', data)
    api.resetToken()
    setIdentity(user)
  }

  function currentDraft(id: string) {
    if (!draft || attemptId !== id) throw new ApiFailure(409, 'ATTEMPT_CLOSED', '当前作业已不可继续编辑。')
    return draft
  }

  async function effect(action: UiAction): Promise<Payload> {
    switch (action.type) {
      case 'login':
        await sessionAction('/auth/login', { username: action.username, password: action.password })
        return {}
      case 'logout':
        await api.change('/auth/logout', 'POST')
        studentSession?.notifyLogout()
        api.resetToken()
        await setIdentity(null)
        return {}
      case 'profile:save':
        setIdentity(await api.change('/me', 'PATCH', { displayName: action.displayName }))
        return { message: '昵称已保存。' }
      case 'profile:avatar':
        setIdentity(await api.change('/me/avatar', 'POST', upload(action.file)))
        return { message: '头像已更新。' }
      case 'profile:password':
        await sessionAction('/me/password', { currentPassword: action.currentPassword, newPassword: action.newPassword })
        return { message: '密码已更新。' }
      case 'profile:appearance': {
        const appearance = await api.change<Viewer['appearance']>('/me/preferences', 'PUT', action.appearance)
        if (viewer.value) setIdentity({ ...viewer.value, appearance })
        return { message: '外观已保存。' }
      }
      case 'page:reload':
        await load(true)
        return {}
      case 'result:refresh': {
        const route = router.currentRoute.value
        if ((route.name !== 'student-result' && route.name !== 'student-practice-result') || route.fullPath !== action.path) return {}
        const account = viewer.value?.id
        const result = route.name === 'student-practice-result'
          ? await practiceResult(endpoints[route.name](route))
          : await api.get<StudentResult>(endpoints[route.name](route))
        if (viewer.value?.id === account && router.currentRoute.value === route && active.value?.path === action.path) {
          const current = active.value
          active.value = { ...current, resource: { status: 'ready', data: result } }
        }
        return {}
      }
      case 'draft:save':
        await currentDraft(action.assignmentId).save()
        return {}
      case 'draft:resolve':
        await currentDraft(action.assignmentId).resolve(action.choice)
        if (action.choice === 'server') bridge.send('DRAFT_STATUS', { status: 'saved', ...restoredAnswers() })
        return {}
      case 'draft:choose-cache': {
        currentDraft(action.assignmentId).chooseCopy(action.id)
        const item = attempt()
        if (item && item.draft.status !== 'local-conflict') {
          bridge.send('DRAFT_STATUS', { status: item.draft.status, ...restoredAnswers() })
        }
        return {}
      }
      case 'submit': {
        try {
          if (await currentDraft(action.assignmentId).submit(action.questionId)) {
            bridge.send('DRAFT_STATUS', { status: 'saved', ...restoredAnswers() })
            return { partial: true }
          }
          if (viewer.value) removeDraft(viewer.value.id, action.assignmentId)
          bridge.send('SUBMIT_RESULT', { status: 'success' })
          disposeAttempt()
          return {}
        } catch (error) {
          if (error instanceof ApiFailure && error.code === 'ALREADY_SUBMITTED') {
            if (viewer.value) removeDraft(viewer.value.id, action.assignmentId)
            disposeAttempt()
            return {}
          }
          bridge.send('SUBMIT_RESULT', { status: 'error' })
          throw error
        }
      }
      case 'html:reload': {
        const result = await api.get<Pick<Attempt, 'html' | 'editable'>>(`/student/assignments/${encodeURIComponent(action.assignmentId)}`)
        patchAttempt(result)
        return {}
      }
      case 'class:create':
        return mutate('/teacher/classes', 'POST', { name: action.name, grade: action.grade })
      case 'class:edit':
        return mutate(`/teacher/classes/${action.classId}`, 'PATCH', { name: action.name, grade: action.grade })
      case 'class:delete':
        return mutate(`/teacher/classes/${action.classId}`, 'DELETE')
      case 'class:recover':
        return mutate(`/teacher/classes/${action.classId}/recover`, 'POST')
      case 'class:restore':
        return mutate(`/teacher/classes/${action.classId}/restore`, 'POST')
      case 'class:archive':
        return mutate(`/teacher/classes/${action.classId}`, 'PATCH', { archive: true })
      case 'student:create':
        return mutate(`/teacher/classes/${action.classId}/students`, 'POST', { username: action.username, displayName: action.displayName })
      case 'student:batch':
        return mutate(`/teacher/classes/${action.classId}/students/batch`, 'POST', upload(action.file))
      case 'student:transfer':
        return mutate(`/teacher/classes/${action.classId}/students/transfer`, 'POST', {
          targetClassId: action.targetClassId, studentIds: action.studentIds,
        })
      case 'student:remove':
        return mutate(`/teacher/classes/${action.classId}/students/${action.studentId}`, 'DELETE')
      case 'student:reset-password':
        return mutate(`/teacher/students/${action.studentId}/reset-password`, 'POST')
      case 'student:reactivate':
        return mutate(`/teacher/students/${action.studentId}/reactivate`, 'POST')
      case 'student:deactivate':
        return mutate(`/teacher/students/${action.studentId}/deactivate`, 'POST')
      case 'template:import':
        return mutate(action.templateId ? `/teacher/homeworks/${action.templateId}/versions/import` : '/teacher/homeworks/import',
          'POST', upload(action.file, action.questionsFile))
      case 'editor:create':
        return { draft: await api.change<TeacherDraft>('/teacher/homework-drafts', 'POST', { document: action.document }) }
      case 'editor:import':
        return { draft: await api.change<TeacherDraft>('/teacher/homework-drafts/import', 'POST', upload(action.file)) }
      case 'editor:copy': {
        const suffix = action.adoptedFrom ? '?' + new URLSearchParams({ adoptedFrom: action.adoptedFrom }) : ''
        return { draft: await api.change<TeacherDraft>(`/teacher/homework-drafts/from-version/${action.versionId}${suffix}`, 'POST') }
      }
      case 'editor:save':
        return { draft: await api.change<TeacherDraft>(`/teacher/homework-drafts/${action.id}`, 'PUT', {
          baseRevision: action.baseRevision, document: action.document,
        }, undefined, document.visibilityState === 'hidden'), message: '草稿已保存。' }
      case 'editor:validate':
        return api.change(`/teacher/homework-drafts/${action.id}/validate`, 'POST', {
          baseRevision: action.baseRevision, document: action.document,
        })
      case 'editor:commit':
        return api.change(`/teacher/homework-drafts/${action.id}/commit`, 'POST', {
          baseRevision: action.baseRevision, requestId: action.requestId,
        })
      case 'editor:archive':
        return mutate(`/teacher/homework-drafts/${action.id}`, 'DELETE', { baseRevision: action.baseRevision })
      case 'bank:create': {
        const { question, difficulty, chapter } = action
        const bankItem = await api.change<BankQuestion & { message: string }>('/teacher/question-bank', 'POST', { question, difficulty, chapter })
        await refresh()
        return { bankItem, message: bankItem.message }
      }
      case 'bank:revise': {
        const { revision, question, difficulty, chapter } = action
        return mutate(`/teacher/question-bank/${action.id}`, 'PATCH', { revision, question, difficulty, chapter })
      }
      case 'bank:archive':
        return mutate(`/teacher/question-bank/${action.id}`, 'DELETE')
      case 'bank:tag':
        return mutate('/teacher/question-bank/tag', 'POST', { ids: action.ids, knowledge: action.knowledge })
      case 'bank:import-version':
        return mutate('/teacher/question-bank/import-version', 'POST', { versionId: action.versionId, questionIds: action.questionIds })
      case 'bank:add-to-draft':
        return { draft: await api.change<TeacherDraft>('/teacher/question-bank/add-to-draft', 'POST', {
          draftId: action.draftId, baseRevision: action.baseRevision, revisionId: action.revisionId,
        }) }
      case 'assembly:preview':
        return { assembly: await api.change<AssemblyPreview>('/teacher/assemblies/preview', 'POST', action.input) }
      case 'assembly:create':
        return api.change('/teacher/assemblies', 'POST', action.input)
      case 'storage:browse': {
        const params = new URLSearchParams({ path: action.path })
        if (action.cursor) params.set('cursor', action.cursor)
        const result = await api.get<SourceFiles>(`/teacher/storage/${action.sourceId}/files?${params}`)
        if (action.cursor && sourceFiles?.path === result.path && sourceFiles.sourceId === result.sourceId) {
          result.files = [...sourceFiles.files, ...result.files]
        }
        sourceFiles = result
        const page = active.value
        if (page?.resource.status === 'ready') storePage(page.name, page.path, page.resource.data)
        return {}
      }
      case 'storage:import':
        return mutate(`/teacher/storage/${action.sourceId}/import`, 'POST', { fileId: action.fileId, templateId: action.templateId })
      case 'publish:preview': {
        const { type: _type, ...body } = action
        return { publicationPreview: await api.change<import('./models').PublicationPreview>('/teacher/assignments/preview', 'POST', body) }
      }
      case 'publish:confirm': {
        const { type: _type, ...body } = action
        return mutate('/teacher/assignments', 'POST', body)
      }
      case 'publish:delete':
        // The detail URL stops resolving on deletion. The view navigates to the list.
        return api.change<Payload>('/teacher/assignments/' + action.assignmentId, 'DELETE')
      case 'publish:restore':
        return mutate('/teacher/assignments/' + action.assignmentId + '/restore', 'POST')
      case 'publish:withdraw':
        return mutate('/teacher/assignments/' + action.assignmentId + '/withdraw', 'POST')
      case 'publish:stop':
        return mutate('/teacher/assignments/' + action.assignmentId + '/stop', 'POST', { hideUnstarted: action.hideUnstarted })
      case 'publish:rename':
        return mutate('/teacher/assignments/' + action.assignmentId + '/title', 'PATCH', { title: action.title })
      case 'publish:deadline':
        return mutate(`/teacher/assignments/${action.assignmentId}`, 'PATCH', { deadlineLocal: action.deadlineLocal })
      case 'knowledge:save':
        return mutate(`/teacher/versions/${action.versionId}/knowledge`, 'PUT', { questions: action.questions })
      case 'grade:save':
        return mutate(`/teacher/submissions/${action.submissionId}/grades`, 'PUT', { revision: action.revision, grades: action.grades })
      case 'grade:rejudge':
        return mutate(`/teacher/submissions/${action.submissionId}/rejudge`, 'POST')
      case 'schedule:create':
        return mutate('/teacher/scheduled-publications', 'POST', action.input)
      case 'schedule:edit':
      case 'schedule:retry':
        return mutate(`/teacher/scheduled-publications/${action.id}${action.type === 'schedule:retry' ? '/retry' : ''}`,
          action.type === 'schedule:retry' ? 'POST' : 'PATCH', { ...action.input, revision: action.revision })
      case 'schedule:cancel':
      case 'schedule:publish':
        return mutate(`/teacher/scheduled-publications/${action.id}/${action.type === 'schedule:cancel' ? 'cancel' : 'publish-now'}`,
          'POST', { revision: action.revision })
      case 'supplement:preview':
        return api.change(`/teacher/assignments/${action.id}/supplement/preview`, 'POST', { studentIds: action.studentIds })
      case 'supplement:confirm':
        return mutate(`/teacher/assignments/${action.id}/supplement`, 'POST', {
          studentIds: action.studentIds, requestId: action.requestId,
        })
      case 'excel:preview': {
        const form = upload(action.file)
        form.set('kind', action.kind)
        if (action.classId) form.set('classId', action.classId)
        return { spreadsheet: await api.change<SpreadsheetPreview>('/teacher/imports/preview', 'POST', form) }
      }
      case 'excel:school-status': {
        const query = action.id ? `?id=${encodeURIComponent(action.id)}` : ''
        const { spreadsheet } = await api.get<{ spreadsheet: SpreadsheetPreview | null }>(`/teacher/imports/school${query}`)
        if (action.id && spreadsheet?.school?.state === 'COMPLETED' && router.currentRoute.value.name === 'teacher-classes') await refresh()
        return { spreadsheet: spreadsheet ?? undefined }
      }
      case 'excel:commit':
        return mutate(`/teacher/imports/${action.id}/commit`, 'POST', { validRowsOnly: action.validRowsOnly })
      case 'admin:create':
        return mutate('/admin/users', 'POST', { username: action.username, displayName: action.displayName, password: action.password, reason: action.reason })
      case 'admin:account':
        return mutate(`/admin/users/${action.id}/${action.operation}`, 'POST', { password: action.password, reason: action.reason })
      case 'admin:ai-save':
        return mutate('/admin/ai', 'PUT', { ...action.input, password: action.password, reason: action.reason })
      case 'admin:ai-test':
        return api.change<Payload>('/admin/ai/test', 'POST', { profile: action.profile, revision: action.revision,
          password: action.password, reason: action.reason })
      case 'admin:ai-usage':
        return { aiUsage: (await api.get<import('./aiAdmin').AIAdmin>('/admin/ai' + (action.previous ? '?month=previous' : ''))).usage }
      case 'ai:report-list':
        return { reports: await api.get(`/teacher/ai/reports?kind=${action.kind}&page=${action.page}&pageSize=5`) }
      case 'ai:report-preview':
        return { reportPreview: await api.change('/teacher/ai/reports/preview', 'POST', action.input) }
      case 'ai:report-start':
        return { report: await api.change('/teacher/ai/reports', 'POST', action.input) }
      case 'ai:report-get':
        return { report: await api.get(`/teacher/ai/reports/${action.id}`) }
      case 'ai:report-cancel':
        return { report: await api.change(`/teacher/ai/reports/${action.id}/cancel`, 'POST') }
      case 'ai:report-publish':
        return api.change<Payload>(`/teacher/ai/reports/${action.id}/publish`, 'POST', { comments: action.comments })
      case 'grade:comment':
        return mutate(`/teacher/submissions/${action.submissionId}/comment`, 'PUT', { revision: action.revision, comment: action.comment })
      case 'admin:settings':
        return mutate('/admin/settings', 'PATCH', { ...action.settings, password: action.password, reason: action.reason })
      case 'admin:update-check':
        return api.change<Payload>('/admin/updates/check', 'POST', { requestId: action.requestId })
      case 'admin:update-request':
        return api.change<Payload>('/admin/updates/requests', 'POST', action.input)
      case 'admin:update-cancel':
        return api.change<Payload>('/admin/updates/requests/' + action.id + '/cancel', 'POST',
          { expectedRevision: action.expectedRevision, password: action.password, reason: action.reason })
      case 'admin:update-poll': {
        const route = router.currentRoute.value
        if (route.name !== 'admin-home' || route.fullPath !== action.path || adminTab(route) !== 'updates') return {}
        const account = viewer.value?.id
        try {
          const data = await updatePage(route)
          if (viewer.value?.id === account && router.currentRoute.value === route) storePage('admin-home', action.path, data)
        } catch (error) {
          if (error instanceof ApiFailure && error.status === 401 && viewer.value?.id === account) setIdentity(null)
          throw error
        }
        return {}
      }
      case 'excel:export':
        return mutate('/teacher/exports', 'POST', action.input)
      case 'excel:download': {
        const workbook = await api.change<Blob>(`/teacher/exports/${action.id}/download`, 'POST', { password: action.password },
          response => {
            if (!response.headers.get('content-type')?.startsWith('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')) {
              throw new ApiFailure(response.status, 'EXPORT_UNAVAILABLE', '暂时无法读取工作簿。')
            }
            return response.blob()
          })
        return { workbook }
      }
      case 'admin:backup':
        return mutate(action.retryId ? `/admin/jobs/${action.retryId}/retry` : '/admin/backups',
          'POST', { password: action.password, reason: action.reason })
      case 'review:mark':
        return mutate(`/student/review-items/${action.id}`, 'PATCH', { state: action.state })
      case 'practice:create':
        return { practiceSet: await api.change<PracticeSet>('/student/practice/sets', 'POST', {
          topic: action.topic, count: action.count, reviewId: action.reviewId,
        }) }
      case 'practice:submit':
        return { practiceResult: await api.change<PracticeResult>(`/student/practice/sets/${action.id}/attempts`, 'POST', {
          requestId: action.requestId, answers: action.answers,
        }) }
      case 'page:refresh': {
        const route = router.currentRoute.value
        const account = viewer.value
        const name = route.name as PageName
        if (route.fullPath !== action.path || !refreshablePages.has(name) || !canRead(route, account)) return {}
        const result = await readPage(route, new AbortController().signal)
        const current = active.value
        if (viewer.value?.id !== account.id || router.currentRoute.value !== route || current?.path !== action.path) return {}
        if (result.kind === 'error') {
          if (result.error instanceof ApiFailure && [403, 404].includes(result.error.status)) {
            active.value = { ...current, resource: { status: 'error', message: result.error.message } }
          }
          throw result.error
        }
        if (result.kind === 'page') storePage(name, route.fullPath, result.data)
        return {}
      }
      case 'live:questions': {
        const args = new URLSearchParams({ page: String(action.page ?? 1) })
        if (action.q) args.set('q', action.q)
        if (action.version) args.set('version', action.version)
        return { liveQuestions: await api.get<NonNullable<Payload['liveQuestions']>>(`/teacher/live-quizzes/questions?${args}`) }
      }
      case 'live:create': {
        const { id } = await api.change<{ id: string }>('/teacher/live-quizzes', 'POST', action.input)
        return { quizId: id }
      }
      case 'live:report':
        return { quizReport: await api.get<NonNullable<Payload['quizReport']>>(`/teacher/live-quizzes/${action.id}/report`) }
      case 'live:control':
        await api.change(`/teacher/live-quizzes/${action.id}/control`, 'POST', {
          revision: action.revision, durationSeconds: action.durationSeconds, action: action.action,
        })
        await refresh()
        return {}
      case 'live:join':
        await api.change(`/student/live-quizzes/${action.id}/join`, 'POST')
        await refresh()
        return {}
      case 'live:answer':
        return { liveReceipt: await api.change<LiveReceipt>(`/student/live-quizzes/${action.id}/rounds/${action.roundId}/response`, 'PUT', {
          requestId: action.requestId, baseRevision: action.baseRevision, answer: action.answer,
        }) }
      case 'ai:generate': {
        const { id } = await api.change<{ id: string }>('/teacher/ai/generations', 'POST', action.input)
        return { generationId: id }
      }
      case 'ai:cancel-generation':
        return mutate(`/teacher/ai/generations/${action.id}/cancel`, 'POST')
      case 'ai:accept':
        return api.change<{ draftId: string }>(`/teacher/ai/generations/${action.id}/accept`, 'POST', {
          questionIds: action.questionIds,
        })
      case 'ai:conversation': {
        const { id } = await api.change<{ id: string }>('/student/ai/conversations', 'POST', action.input)
        return { conversationId: id }
      }
      case 'ai:ask': {
        const endpoint = action.input.mode === 'variation' ? 'practice-drafts' : 'messages'
        return mutate(`/student/ai/conversations/${action.id}/${endpoint}`, 'POST', action.input)
      }
      case 'ai:cancel-message':
        return mutate(`/student/ai/conversations/${action.id}/messages/${action.messageId}/cancel`, 'POST')
      case 'ai:delete-conversation':
        return api.change<{ message: string }>(`/student/ai/conversations/${action.id}`, 'DELETE')
      case 'ai:learning-settings':
        return mutate('/student/ai/settings', 'PATCH', { allowed: action.allowed })
    }
  }

  async function mutate(path: string, method: 'POST' | 'PATCH' | 'PUT' | 'DELETE', body?: object | FormData) {
    const response = await api.change<Payload>(path, method, body)
    await refresh()
    return response
  }

  const pages = Object.fromEntries(Object.keys(endpoints).map(name => [name, (route: RouteLocationNormalizedLoaded) => {
    const current = active.value
    if (current?.name === name && current.path === route.fullPath) return current.resource
    return { status: 'loading' }
  }])) as UiController['pages']

  const controller: UiController = {
    viewer, pages, preparePage, requestSubmit, studentSession,
    operations: Boolean(options.operationsIdentity),
    mcp: options.operationsIdentity ? undefined : teacherMcp(api),
    async download(path) {
      try {
        await api.get(path, {}, undefined, async response => {
          const disposition = response.headers.get('Content-Disposition') ?? ''
          const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1]
          const simple = /filename="?([^";]+)"?/i.exec(disposition)?.[1]
          const filename = encoded ? decodeURIComponent(encoded) : (simple ?? 'banira-export')
          downloadBlob(filename, await response.blob())
        })
      } catch (failure) {
        return failure instanceof ApiFailure ? failure.message : '无法下载文件，请重试。'
      }
    },
    clearSubmitRequest() { requestSubmit.value = null },
    setAnswer(id, question, value) { if (id === attemptId) draft?.edit(question, value) },
    setFrame(id, frame) {
      if (id === attemptId) {
        bridge.attach(frame)
      } else if (frame && templateDetails()?.data.versions.some(version => version.id === id && version.html)) {
        previewId = id
        bridge.attach(frame)
      } else if (!frame && previewId === id) {
        bridge.attach(null)
        previewId = undefined
      }
    },
    setTheme: bridge.setTheme,
    async execute(action): Promise<Outcome> {
      try {
        return { ok: true, ...await effect(action) }
      } catch (error) {
        if (error instanceof ApiFailure) {
          if (error.code === 'LOGIN_REQUIRED' || error.code === 'SESSION_CHANGED') {
            setIdentity(null)
            api.resetToken()
            if (!options.operationsIdentity) void router.replace({ name: 'login' })
          }
          return { ok: false, message: error.message, code: error.code, issues: error.details.issues,
            currentDraft: error.details.current as TeacherDraft | undefined }
        }
        return { ok: false, message: '操作暂时无法完成，请重试。' }
      }
    },
  }

  async function initialize() {
    try {
      if (options.operationsIdentity) {
        await setIdentity(options.operationsIdentity)
        return
      }
      const result = await api.get<Viewer | { viewer: null }>('/auth/me')
      setIdentity('id' in result ? result : null)
    } catch {
      setIdentity(null)
    } finally {
      ready.value = true
    }
  }

  return { controller, initialize }
}
