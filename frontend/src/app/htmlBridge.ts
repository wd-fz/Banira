import { bounded, isRecord, maxAnswerBytes, messageHeader, protocolVersion, validAnswer } from '../../../sdk/src/protocol'
import type { HomeworkContext, Theme } from '../../../sdk/src/protocol'
import type { Answer } from './models'

interface BridgeCallbacks {
  content: () => Omit<HomeworkContext, 'theme'> | undefined
  answer: (questionId: string, value: Answer) => void
  status: (state: 'loading' | 'ready' | 'error') => void
  save: () => void
  submit: () => void
}

export function htmlResourceUrl(url?: string) {
  if (!url) return
  try {
    const candidate = new URL(url)
    if (!['https:', 'http:'].includes(candidate.protocol) || candidate.username || candidate.password) return
    if (candidate.hostname !== location.hostname) return candidate.href
  } catch { /* Invalid resources cannot be embedded. */ }
}

export function createHtmlBridge(callbacks: BridgeCallbacks) {
  let frame: HTMLIFrameElement | null = null
  let loaded = false
  let channelId: string | undefined
  let active: MessagePort | undefined
  let timer: number | undefined
  let epoch = 0
  let messages = 0
  let lastSave = 0
  let theme: Theme = { uiEngine: 'md3e', colorMode: 'light', accent: 'violet', animations: true, tokens: { primary: '', surface: '', onSurface: '' } }

  function send(type: string, payload: unknown) {
    if (channelId) {
      active?.postMessage({ type, protocolVersion, channelId, payload })
    }
  }

  function setTheme(value: Theme) {
    theme = value
    send('THEME_CHANGED', theme)
  }

  function waitForReady() {
    window.clearTimeout(timer)
    active?.close()
    active = undefined
    channelId = undefined
    epoch = 0
    messages = 0
    lastSave = 0
    if (frame) {
      callbacks.status('loading')
      timer = window.setTimeout(() => {
        loaded = false
        channelId = undefined
        callbacks.status('error')
      }, 12_000)
    }
  }

  function load() {
    loaded = true
    waitForReady()
  }

  function attach(element: HTMLIFrameElement | null) {
    if (frame === element) return
    frame?.removeEventListener('load', load)
    frame = element
    loaded = false
    frame?.addEventListener('load', load)
    waitForReady()
  }

  function receive(event: MessageEvent) {
    if (!loaded || !frame?.contentWindow || event.source !== frame.contentWindow || event.origin !== 'null') return
    // A sandboxed document has an opaque origin. It must initiate the
    // transfer to the exact parent origin. Never send data to the WindowProxy.
    if (active || event.ports.length !== 1) return
    const data = messageHeader(event.data)
    if (data?.type !== 'READY' || Object.keys(data).length !== 2) return
    const port = event.ports[0]!
    const content = callbacks.content()
    if (!content) return port.close()
    active = port
    port.onmessage = message => {
      if (loaded && active === port) receiveOnPort(message)
    }
    channelId = crypto.randomUUID()
    clearTimeout(timer)
    send('INIT', { ...content, theme })
    callbacks.status('ready')
  }

  function receiveOnPort(event: MessageEvent) {
    const data = messageHeader(event.data)
    const content = callbacks.content()
    if (!data || !content) return
    const now = performance.now()
    if (now - epoch >= 1000) {
      epoch = now
      messages = 0
    }
    if (++messages > 72) return
    if (content.readOnly || !channelId || data.channelId !== channelId || Object.keys(data).some(key => !['type', 'protocolVersion', 'channelId', 'payload'].includes(key))) return
    switch (data.type) {
      case 'ANSWER_UPDATE': {
        if (!isRecord(data.payload) || Object.keys(data.payload).length !== 2 || typeof data.payload.questionId !== 'string' || data.payload.questionId.length > 128) return
        const question = content.questions.find(item => item.id === (data.payload as Record<string, unknown>).questionId)
        const value = data.payload.value
        if (question && content.lockedQuestionIds?.includes(question.id)) return send('ERROR', { status: 'QUESTION_LOCKED' })
        if (question && validAnswer(question, value) && bounded(value, maxAnswerBytes)
          && bounded({ ...content.answers, [question.id]: value }, maxAnswerBytes)) {
          callbacks.answer(question.id, value)
        } else send('ERROR', { status: 'INVALID_ANSWER' })
        break
      }
      case 'SAVE_DRAFT_REQUEST':
        if (data.payload === undefined && now - lastSave >= 1400) {
          lastSave = now
          callbacks.save()
        }
        break
      case 'SUBMIT_REQUEST':
        if (data.payload === undefined) callbacks.submit()
    }
  }
  window.addEventListener('message', receive)

  return { attach, send, setTheme }
}
