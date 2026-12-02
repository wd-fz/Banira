import { bounded, maxAnswerBytes } from '../../../sdk/src/protocol'
import { ApiFailure } from './api'
import type { BaniraApi } from './api'
import type { Answer, Answers, DraftState } from './models'

export interface ServerDraft {
  revision: number
  answers: Answers
  updatedAt?: string
}

interface SubmitSnapshot {
  requestId: string
  baseRevision: number
  answers: Answers
}

interface CachedDraft extends ServerDraft {
  expiresAt: number
  submission?: SubmitSnapshot
}

const prefix = 'banira.draft.'
const ttl = 8 * 60 * 60 * 1000

export function retainDrafts(userId?: string) {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith(prefix) && (!userId || !key.startsWith(`${prefix}${userId}.`))) sessionStorage.removeItem(key)
    }
  } catch { /* Browser storage is optional. */ }
}

function serialized(value: Answers) {
  return JSON.stringify(value, (_key, item) => {
    if (item && typeof item === 'object' && !Array.isArray(item)) {
      return Object.fromEntries(Object.entries(item).sort(([first], [second]) => first.localeCompare(second)))
    }
    return item
  })
}

export function createDraftSession(
  api: BaniraApi,
  userId: string,
  assignmentId: string,
  server: ServerDraft,
  update: (answers: Answers, state: DraftState, retry: boolean) => void,
) {
  const key = `${prefix}${userId}.${assignmentId}`
  const path = `/student/assignments/${encodeURIComponent(assignmentId)}`
  let state: DraftState = server.revision ? { status: 'saved', savedAt: server.updatedAt } : { status: 'idle' }
  let revision = server.revision
  let answers = server.answers
  let remote: ServerDraft | undefined
  let submission: SubmitSnapshot | undefined
  let dirty = false
  let disposed = false
  let timer: number | undefined
  let flight: Promise<void> | undefined
  let submitting = false

  function report() {
    if (!disposed) update(answers, state, Boolean(submission))
  }

  function cache() {
    if (disposed) return
    try {
      if (!dirty && !submission) sessionStorage.removeItem(key)
      else sessionStorage.setItem(key, JSON.stringify({
        answers, revision, submission, expiresAt: Date.now() + ttl,
      } satisfies CachedDraft))
    } catch { /* A full or disabled browser cache does not prevent server saves. */ }
  }

  function cancelTimer() {
    window.clearTimeout(timer)
    timer = undefined
  }

  function schedule() {
    if (timer !== undefined || !dirty || remote || submission || submitting || disposed) return
    timer = window.setTimeout(() => {
      timer = undefined
      void save().catch(() => undefined)
    }, 10_000 + Math.random() * 5_000)
  }

  function fail(error: unknown) {
    if (error instanceof ApiFailure && error.code === 'DRAFT_CONFLICT') {
      if (error.details.answers) remote = error.details as unknown as ServerDraft
      if (remote) state = { status: 'conflict', message: error.message, remoteAnswers: remote.answers }
    } else {
      state = { status: 'error', message: error instanceof ApiFailure ? error.message : '草稿暂未保存，请重试。' }
    }
    cache()
    report()
  }

  function restore() {
    try {
      const entry = JSON.parse(sessionStorage.getItem(key) ?? 'null') as CachedDraft | null
      if (!entry || entry.expiresAt <= Date.now() || !bounded(entry.answers, maxAnswerBytes)) {
        sessionStorage.removeItem(key)
        return
      }
      if (entry.submission) {
        answers = entry.answers
        revision = entry.revision
        submission = entry.submission
        return
      }
      if (serialized(entry.answers) === serialized(server.answers)) {
        sessionStorage.removeItem(key)
        return
      }
      answers = entry.answers
      dirty = true
      if (server.revision !== entry.revision) {
        remote = server
        revision = entry.revision
        state = { status: 'conflict', message: '设备缓存与服务端草稿不同，请选择要保留的内容。', remoteAnswers: server.answers }
      } else {
        state = { status: 'dirty' }
        schedule()
      }
    } catch { /* Invalid or inaccessible cache is ignored. */ }
  }

  function edit(questionId: string, value: Answer) {
    if (submission || submitting || disposed) return
    const edited = { ...answers, [questionId]: value }
    if (!bounded(edited, maxAnswerBytes)) {
      state = { status: 'error', message: '答卷超过大小限制，请缩短答案。' }
      report()
      return
    }
    answers = edited
    dirty = true
    if (!remote) {
      if (!flight) state = { status: 'dirty' }
      schedule()
    }
    cache()
    report()
  }

  async function sync() {
    const snapshot = answers
    state = { status: 'saving' }
    report()
    try {
      const result = await api.change<ServerDraft>(`${path}/draft`, 'PUT', { baseRevision: revision, answers: snapshot })
      revision = result.revision
      dirty = snapshot !== answers
      state = dirty ? { status: 'dirty' } : { status: 'saved', savedAt: result.updatedAt }
      cache()
      report()
      if (dirty) schedule()
    } catch (error) {
      fail(error)
      if (error instanceof ApiFailure && error.status >= 500) schedule()
      throw error
    }
  }

  function save() {
    cancelTimer()
    if (flight) return flight
    if (remote || !dirty || submitting || submission || disposed) return Promise.resolve()
    flight = sync().finally(() => { flight = undefined })
    return flight
  }

  async function resolve(choice: 'local' | 'server') {
    if (!remote || disposed) return
    revision = remote.revision
    if (choice === 'server') {
      answers = remote.answers
      state = { status: 'saved', savedAt: remote.updatedAt }
      remote = undefined
      dirty = false
      cache()
      report()
    } else {
      remote = undefined
      await save()
    }
  }

  async function submit() {
    if (remote) throw new ApiFailure(409, 'DRAFT_CONFLICT', '请先处理草稿冲突。')
    cancelTimer()
    submitting = true
    try {
      await flight?.catch(() => undefined)
      if (remote) throw new ApiFailure(409, 'DRAFT_CONFLICT', '请先处理草稿冲突。')
      submission ??= { requestId: crypto.randomUUID(), baseRevision: revision, answers }
      cache()
      report()
      await api.change(`${path}/submit`, 'POST', submission)
      dirty = false
      submission = undefined
      cache()
    } catch (error) {
      if (error instanceof ApiFailure && error.status >= 400 && error.status < 500) {
        submission = undefined
        fail(error)
      } else {
        state = { status: 'error', message: '提交结果待核对。重试将使用同一份答卷。' }
        cache()
        report()
      }
      throw error
    } finally {
      submitting = false
    }
  }

  function resume() {
    if (dirty && !remote && !submission && !disposed) void save().catch(() => undefined)
  }

  function dispose() {
    disposed = true
    cancelTimer()
    window.removeEventListener('online', resume)
  }

  restore()
  window.addEventListener('online', resume)
  return { edit, save, resolve, submit, report, dispose }
}

export function removeDraft(userId: string, assignmentId: string) {
  try { sessionStorage.removeItem(`${prefix}${userId}.${assignmentId}`) } catch { /* Optional cache. */ }
}
