import { bounded, maxAnswerBytes } from '../../../sdk/src/protocol'
import { ApiFailure } from './api'
import type { BaniraApi } from './api'
import { clearPersonalDrafts, draftPersistence, sessionDraftKey } from './draftPersistence'
import type { SubmitSnapshot } from './draftPersistence'
import type { Answer, Answers, DraftState } from './models'

export interface ServerDraft {
  revision: number
  answers: Answers
  updatedAt?: string
}

const ttl = 8 * 60 * 60 * 1000

function serialized(value: Answers) {
  return JSON.stringify(value, (_key, item) => {
    if (item && typeof item === 'object' && !Array.isArray(item)) {
      return Object.fromEntries(Object.entries(item).sort(([first], [second]) => first.localeCompare(second)))
    }
    return item
  })
}

export async function createDraftSession(
  api: BaniraApi,
  userId: string,
  assignmentId: string,
  options: { versionId: string; allowPersonal: boolean; recheck: () => Promise<boolean> },
  server: ServerDraft,
  update: (answers: Answers, state: DraftState, retry: boolean) => void,
) {
  const store = draftPersistence(userId, assignmentId, options.versionId, options.allowPersonal)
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
    const snapshot = dirty || submission ? { answers, revision, submission, expiresAt: Date.now() + ttl } : undefined
    void store.save(snapshot).then(saved => {
      if (!saved && !disposed && dirty && !remote && !navigator.onLine) {
        state = { status: 'error', message: '草稿仅保留在此窗口，请联网同步后再关闭。' }
        report()
      }
    })
  }

  function cancelTimer() {
    window.clearTimeout(timer)
    timer = undefined
  }

  function schedule() {
    if (timer !== undefined || !dirty || remote || submission || submitting || disposed || !navigator.onLine) return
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

  async function restore() {
    const { entry, failure } = await store.load()
    if (!entry) {
      if (failure) state = { status: 'error', message: '无法读取个人设备的本地草稿。' }
      return
    }
    if (entry.submission) {
      answers = entry.answers
      revision = entry.revision
      submission = entry.submission
      return
    }
    if (serialized(entry.answers) === serialized(server.answers)) {
      void store.save()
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
    if (remote || !dirty || submitting || submission || disposed || !navigator.onLine) return Promise.resolve()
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
    if (!navigator.onLine) throw new ApiFailure(0, 'OFFLINE', '恢复网络后才能确认交卷。')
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

  async function resume() {
    if (!dirty || remote || submission || disposed) return
    try {
      if (await options.recheck() && !disposed) await save()
    } catch { /* An interrupted resync can be retried from the same draft. */ }
  }

  function dispose() {
    disposed = true
    cancelTimer()
    window.removeEventListener('online', resume)
  }

  await restore()
  window.addEventListener('online', resume)
  return { edit, save, resolve, submit, report, dispose }
}

export function removeDraft(userId: string, assignmentId: string) {
  try { sessionStorage.removeItem(sessionDraftKey(userId, assignmentId)) } catch { /* Optional cache. */ }
  void clearPersonalDrafts(userId, assignmentId).catch(() => undefined)
}
