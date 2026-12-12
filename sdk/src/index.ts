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
let parentOrigin: string | undefined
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
  if (parentOrigin) window.parent.postMessage(message, parentOrigin)
  else if (type === 'READY') {
    for (const origin of trusted) if (origin) window.parent.postMessage(message, origin)
  }
}

function publish(event: EventName, value: unknown) {
  for (const callback of listeners.get(event) ?? []) callback(value)
}

function receive(event: MessageEvent) {
  if (event.source !== window.parent || !trusted.includes(event.origin) || (parentOrigin && parentOrigin !== event.origin)) return
  const data = messageHeader(event.data)
  if (!data || !isRecord(data.payload) || typeof data.channelId !== 'string') return
  if (!channelId && data.type === 'INIT' && data.channelId.length === 36) {
    const value = data.payload
    if (!bounded(value, maxAnswerBytes * 2 + 64 * 1024) || !Array.isArray(value.questions)
      || value.questions.length > maxQuestions || !isRecord(value.answers) || !isRecord(value.theme)
      || typeof value.deadlineAt !== 'string') return
    context = value as unknown as HomeworkContext
    answers = { ...context.answers }
    parentOrigin = event.origin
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
      publish('DRAFT_STATUS', { status: data.payload.status, restored: true })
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
}

const readyPing = window.setInterval(() => send('READY'), 280)
const deadline = window.setTimeout(() => {
  stopWaiting()
  window.removeEventListener('message', receive)
  rejectReady(new Error('Homework SDK initialization timed out'))
}, 12_000)

window.addEventListener('message', receive)
window.addEventListener('pagehide', () => {
  stopWaiting()
  window.removeEventListener('message', receive)
  listeners.clear()
  channelId = undefined
  parentOrigin = undefined
  context = undefined
  answers = {}
}, { once: true })
send('READY')

window.HomeworkSDK = {
  ready: () => ready,
  getAnswer: id => Object.hasOwn(answers, id) ? structuredClone(answers[id]) : undefined,
  setAnswer(id, value) {
    const question = context?.questions.find(item => item.id === id)
    if (!channelId || context?.readOnly || !question || !validAnswer(question, value) || !bounded(value, maxAnswerBytes)) {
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
