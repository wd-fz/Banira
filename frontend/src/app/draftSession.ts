import { bounded, maxAnswerBytes } from '../../../sdk/src/protocol'
import { ApiFailure } from './api'
import type { BaniraApi } from './api'
import { clearPersonalDrafts, draftPersistence, editedTime, sessionDraftKey } from './draftPersistence'
import type { CachedCopy, SubmitSnapshot } from './draftPersistence'
import type { Answer, AnswerReview, Answers, Attempt, DraftState } from './models'

export interface ServerDraft {
  confirmed?: AnswerReview[]
  retries?: Attempt['retries']
  revision: number
  answers: Answers
  updatedAt?: string
}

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
  update: (answers: Answers, state: DraftState, retry: boolean, confirmed: AnswerReview[], attempts: Attempt['retries'], retryQuestion?: string) => void,
) {
  const store = draftPersistence(userId, assignmentId, options.versionId, options.allowPersonal)
  const path = `/student/assignments/${encodeURIComponent(assignmentId)}`
  let state: DraftState = server.revision ? { status: 'saved', savedAt: server.updatedAt } : { status: 'idle' }
  let revision = server.revision
  let answers = server.answers
  let confirmed = server.confirmed ?? []
  let attempts = server.retries ?? []
  function preserveConfirmed(values: Answers) {
    return { ...values, ...Object.fromEntries(confirmed.map(item => [item.question.id, item.answer])) }
  }
  let remote: ServerDraft | undefined
  let submission: SubmitSnapshot | undefined
  let dirty = false
  let editedAt = Date.now()
  let cachedCopies: CachedCopy[] = []
  let replacedCopies: CachedCopy[] = []
  let disposed = false
  let timer: number | undefined
  let flight: Promise<void> | undefined
  let submitting = false
  let retries = 0

  function report() {
    if (!disposed) update(answers, state, Boolean(submission), confirmed, attempts, submission?.questionId)
  }

  function cache() {
    if (disposed) return
    const snapshot = dirty || submission ? { answers, revision, submission, editedAt } : undefined
    const replaced = replacedCopies
    void store.save(snapshot, replaced).then(saved => {
      if (saved && replacedCopies === replaced) replacedCopies = []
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

  // Retry transient draft writes only. Revalidate the account before every retry.
  function retrySync(error: unknown) {
    if (timer !== undefined || !dirty || remote || submission || submitting || disposed || !navigator.onLine) return
    if (!(error instanceof ApiFailure) || retries >= 3) return
    if (error.status !== 0 && error.status !== 408 && error.status < 500) return
    timer = window.setTimeout(() => {
      timer = undefined
      void resume()
    }, 2_000 * 2 ** retries++)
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

  function copyKey(copy: CachedCopy) {
    const { revision, submission, answers } = copy.entry
    return JSON.stringify([revision, submission?.requestId, serialized(answers)])
  }

  function restoreCopy(copy: CachedCopy) {
    const { entry } = copy
    editedAt = editedTime(entry)
    if (entry.submission) {
      // A pending POST is not a draft acknowledgement. A later explicit
      // rejection may release the snapshot while these answers still need saving.
      answers = entry.answers
      revision = entry.revision
      dirty = true
      submission = entry.submission
      state = { status: 'error', message: '提交结果待核对。重试将使用同一份答卷。' }
      return
    }
    answers = preserveConfirmed(entry.answers)
    dirty = true
    revision = entry.revision
    if (server.revision !== entry.revision) {
      remote = server
      state = { status: 'conflict', message: '设备缓存与服务端草稿不同，请选择要保留的内容。', remoteAnswers: server.answers }
    } else {
      state = { status: 'dirty' }
      schedule()
    }
  }

  async function restore() {
    const { copies, superseded, failure } = await store.load()
    replacedCopies.push(...superseded)
    const savedAnswers = serialized(server.answers)
    const remaining = []
    for (const copy of copies) {
      if (copy.entry.submission || serialized(copy.entry.answers) !== savedAnswers) remaining.push(copy)
      else replacedCopies.push(copy)
    }
    const distinct = [...new Map(remaining.map(copy => [copyKey(copy), copy])).values()]
    if (!distinct.length) {
      if (replacedCopies.length) cache()
      if (failure) state = { status: 'error', message: '无法读取个人设备的本地草稿。' }
    } else if (distinct.length === 1) {
      replacedCopies.push(...remaining)
      restoreCopy(distinct[0]!)
      cache()
    } else {
      cachedCopies = remaining
      state = {
        status: 'local-conflict',
        choices: distinct.map(copy => ({ id: copy.key, editedAt: editedTime(copy.entry), answers: copy.entry.answers,
          submitted: Boolean(copy.entry.submission) })).sort((a, b) => b.editedAt - a.editedAt),
      }
    }
  }

  function chooseCopy(id: string | null) {
    if (state.status !== 'local-conflict' || disposed) return
    const chosen = cachedCopies.find(copy => copy.key === id)
    if (id !== null && !chosen) return
    state = server.revision ? { status: 'saved', savedAt: server.updatedAt } : { status: 'idle' }
    if (chosen) {
      replacedCopies.push(...cachedCopies.filter(copy => copyKey(copy) === copyKey(chosen) || copy.key === sessionDraftKey(userId, assignmentId)))
      restoreCopy(chosen)
    } else {
      replacedCopies.push(...cachedCopies)
    }
    cachedCopies = []
    cache()
    report()
  }

  function edit(questionId: string, value: Answer) {
    if (submission || submitting || disposed || attempts.some(item => item.pending) || state.status === 'local-conflict' || confirmed.some(item => item.question.id === questionId)) return
    const edited = { ...answers, [questionId]: value }
    if (!bounded(edited, maxAnswerBytes)) {
      state = { status: 'error', message: '答卷超过大小限制，请缩短答案。' }
      report()
      return
    }
    answers = edited
    retries = 0
    editedAt = Date.now()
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
      retries = 0
      revision = result.revision
      confirmed = result.confirmed ?? []
      attempts = result.retries ?? []
      dirty = snapshot !== answers
      if (confirmed.length) answers = preserveConfirmed(answers)
      state = dirty ? { status: 'dirty' } : { status: 'saved', savedAt: result.updatedAt }
      cache()
      report()
      if (dirty) schedule()
    } catch (error) {
      fail(error)
      retrySync(error)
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
    confirmed = remote.confirmed ?? []
    attempts = remote.retries ?? []
    answers = preserveConfirmed(answers)
    retries = 0
    if (choice === 'server') {
      answers = remote.answers
      state = { status: 'saved', savedAt: remote.updatedAt }
      remote = undefined
      dirty = false
      cache()
      report()
    } else {
      // This choice is an edit even when the original local draft was clean.
      // Persist the decision before the network can go away or conflict again.
      remote = undefined
      dirty = true
      editedAt = Date.now()
      state = { status: 'dirty' }
      cache()
      report()
      await save()
    }
  }

  async function submit(questionId?: string) {
    if (submitting) throw new ApiFailure(409, 'SUBMIT_BUSY', '正在核对交卷结果。')
    if (!navigator.onLine) throw new ApiFailure(0, 'OFFLINE', '恢复网络后才能确认交卷。')
    if (state.status === 'local-conflict') throw new ApiFailure(409, 'LOCAL_DRAFT_CONFLICT', '请先选择要恢复的草稿。')
    if (remote) throw new ApiFailure(409, 'DRAFT_CONFLICT', '请先处理草稿冲突。')
    cancelTimer()
    submitting = true
    try {
      await flight?.catch(() => undefined)
      if (remote) throw new ApiFailure(409, 'DRAFT_CONFLICT', '请先处理草稿冲突。')
      submission ??= { questionId, requestId: crypto.randomUUID(), baseRevision: revision, answers }
      cache()
      report()
      const { questionId: target, ...body } = submission
      const url = target ? `${path}/questions/${encodeURIComponent(target)}/submit` : `${path}/submit`
      const result = await api.change<ServerDraft | { id: string }>(url, 'POST', body)
      dirty = false
      submission = undefined
      if ('revision' in result) {
        revision = result.revision
        answers = result.answers
        confirmed = result.confirmed ?? []
        attempts = result.retries ?? []
        state = { status: 'saved', savedAt: result.updatedAt }
        cache()
        report()
        return true
      }
      cache()
      return false
    } catch (error) {
      if (error instanceof ApiFailure && error.status >= 400 && error.status < 500 && error.status !== 408) {
        if (submission && error.code !== 'ALREADY_SUBMITTED') dirty = true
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
    if (!dirty || remote || submission || submitting || disposed) return
    try {
      if (!await options.recheck() || disposed) return
    } catch (error) {
      retrySync(error)
      return
    }
    await save().catch(() => undefined)
  }

  function dispose() {
    disposed = true
    cancelTimer()
    window.removeEventListener('online', resume)
  }

  await restore()
  window.addEventListener('online', resume)
  return { edit, save, resolve, chooseCopy, submit, report, dispose }
}

export function removeDraft(userId: string, assignmentId: string) {
  try { sessionStorage.removeItem(sessionDraftKey(userId, assignmentId)) } catch { /* Optional cache. */ }
  void clearPersonalDrafts(userId, assignmentId).catch(() => undefined)
}
