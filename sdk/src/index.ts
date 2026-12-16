import { bounded, isRecord, maxAnswerBytes, maxQuestions, messageHeader, protocolVersion, validAnswer } from './protocol'
import type { AnswerMap, AnswerValue, HomeworkContext, Theme } from './protocol'

type Callback = (payload: unknown) => void
type EventName = 'DRAFT_STATUS' | 'THEME_CHANGED' | 'SUBMIT_RESULT' | 'ERROR'
type HomeworkSdk = {
  ready: () => Promise<HomeworkContext>
  getAnswer: (questionId: string) => AnswerValue | undefined
  setAnswer: (questionId: string, value: AnswerValue) => void
  saveDraft: () => void
  submit: () => void
  on: (event: EventName, callback: Callback) => () => void
}

declare global {
  var __BANIRA_PARENT_ORIGIN__: string | undefined
  var __BANIRA_OPS_PARENT_ORIGIN__: string | undefined
  interface Window { HomeworkSDK: HomeworkSdk }
}

const trusted = [globalThis.__BANIRA_PARENT_ORIGIN__, globalThis.__BANIRA_OPS_PARENT_ORIGIN__]
let active: MessagePort | undefined
const pending = new Set<MessagePort>()
let channelId: string | undefined
let context: HomeworkContext | undefined
let answers: AnswerMap = {}
const listeners = new Map<EventName, Set<Callback>>()
let resolveReady: (value: HomeworkContext) => void
let rejectReady: (reason: Error) => void
const ready = new Promise<HomeworkContext>((resolve, reject) => {
  resolveReady = resolve
  rejectReady = reject
})
void ready.catch(() => undefined)

function send(type: string, payload?: unknown) {
  if (window.parent === window) return
  const message = { type, protocolVersion, ...(channelId ? { channelId, payload } : {}) }
  if (active) active.postMessage(message)
  else if (type === 'READY') {
    for (const origin of trusted) {
      if (!origin || !/^https?:\/\//.test(origin) || new URL(origin).origin !== origin) continue
      // A fresh port for each permitted destination and handshake attempt.
      // An unrelated parent receives neither the port nor any business data.
      const { port1, port2 } = new MessageChannel()
      pending.add(port1)
      port1.onmessage = event => receive(event, port1)
      window.parent.postMessage(message, origin, [port2])
    }
  }
}

function publish(event: EventName, value: unknown) {
  for (const callback of listeners.get(event) ?? []) callback(value)
}

function validLocks(ids: unknown): ids is string[] {
  return Array.isArray(ids) && ids.length <= maxQuestions && ids.every(id => typeof id === 'string' && id.length <= 128)
}

function receive(event: MessageEvent, port: MessagePort) {
  if (active ? active !== port : !pending.has(port)) return
  const data = messageHeader(event.data)
  if (!data || !isRecord(data.payload) || typeof data.channelId !== 'string') return
  if (!channelId && data.type === 'INIT' && data.channelId.length === 36) {
    const value = data.payload
    if (!bounded(value, maxAnswerBytes * 2 + 64 * 1024) || !Array.isArray(value.questions)
      || value.questions.length > maxQuestions || !isRecord(value.answers) || !isRecord(value.theme)
      || typeof value.deadlineAt !== 'string' || (value.lockedQuestionIds !== undefined && !validLocks(value.lockedQuestionIds))) return
    context = value as unknown as HomeworkContext
    answers = { ...context.answers }
    active = port
    channelId = data.channelId
    stopWaiting()
    resolveReady(structuredClone(context))
    return
  }
  if (!context || data.channelId !== channelId) return
  if (data.type === 'THEME_CHANGED' && bounded(data.payload, 2048)) {
    context.theme = data.payload as unknown as Theme
    publish('THEME_CHANGED', context.theme)
  } else if (data.type === 'DRAFT_STATUS' && typeof data.payload.status === 'string') {
    const restored = data.payload.answers
    if (isRecord(restored) && bounded(restored, maxAnswerBytes)) {
      const values: [string, AnswerValue][] = []
      for (const question of context.questions) {
        const answer = restored[question.id]
        if (Object.hasOwn(restored, question.id) && validAnswer(question, answer)) values.push([question.id, answer])
      }
      answers = Object.fromEntries(values)
      if (validLocks(data.payload.lockedQuestionIds)) context.lockedQuestionIds = data.payload.lockedQuestionIds
      publish('DRAFT_STATUS', { status: data.payload.status, restored: true, lockedQuestionIds: context.lockedQuestionIds?.slice() })
    } else if (bounded(data.payload, 256)) {
      publish('DRAFT_STATUS', data.payload)
    }
  } else if ((data.type === 'SUBMIT_RESULT' || data.type === 'ERROR')
    && typeof data.payload.status === 'string' && bounded(data.payload, 256)) {
    publish(data.type, data.payload)
  }
}

function stopWaiting() {
  window.clearTimeout(deadline)
  window.clearInterval(readyPing)
  for (const port of pending) if (port !== active) port.close()
  pending.clear()
}

const readyPing = window.setInterval(() => send('READY'), 280)
const deadline = window.setTimeout(() => {
  stopWaiting()
  rejectReady(new Error('Homework SDK initialization timed out'))
}, 12_000)

window.addEventListener('pagehide', () => {
  stopWaiting()
  listeners.clear()
  channelId = undefined
  active?.close()
  active = undefined
  context = undefined
  answers = {}
}, { once: true })
send('READY')

window.HomeworkSDK = {
  ready: () => ready,
  getAnswer: id => Object.hasOwn(answers, id) ? structuredClone(answers[id]) : undefined,
  setAnswer(id, value) {
    const question = context?.questions.find(item => item.id === id)
    if (!channelId || context?.readOnly || context?.lockedQuestionIds?.includes(id) || !question || !validAnswer(question, value) || !bounded(value, maxAnswerBytes)) {
      throw new TypeError('Unknown question or invalid answer')
    }
    answers = { ...answers, [id]: structuredClone(value) }
    send('ANSWER_UPDATE', { questionId: id, value })
  },
  saveDraft() { if (channelId && !context?.readOnly) send('SAVE_DRAFT_REQUEST') },
  submit() { if (channelId && !context?.readOnly) send('SUBMIT_REQUEST') },
  on(event, callback) {
    const registered = listeners.get(event) ?? new Set<Callback>()
    registered.add(callback)
    listeners.set(event, registered)
    return () => registered.delete(callback)
  },
}
