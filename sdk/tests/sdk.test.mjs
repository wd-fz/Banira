import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { createContext, runInContext } from 'node:vm'

const source = await readFile(new URL('../dist/banira.js', import.meta.url), 'utf8')
const origin = 'http://localhost:3000'
const channel = '00000000-0000-4000-8000-000000000001'

function mount() {
  const out = []
  const listeners = new Map()
  let active
  const parent = { postMessage(message, target, ports) {
    assert.equal(ports.length, 1)
    active = ports[0]
    out.push({ message, target })
  } }
  class MessageChannel {
    port1 = { closed: false, close() { this.closed = true }, postMessage: message => out.push({ message }) }
    port2 = this.port1
  }
  const window = {
    parent,
    setInterval() { return 1 },
    setTimeout() { return 2 },
    clearInterval() {},
    clearTimeout() {},
    addEventListener(name, listener) { listeners.set(name, listener) },
    removeEventListener(name) { listeners.delete(name) },
  }
  const context = createContext({ window, MessageChannel, URL, TextEncoder, structuredClone, __BANIRA_PARENT_ORIGIN__: origin })
  runInContext(source, context)
  function deliver(body, from = origin, sender = parent) {
    const data = runInContext('JSON.parse(' + JSON.stringify(JSON.stringify(body)) + ')', context)
    if (from === origin && sender === parent) active.onmessage?.({ data })
    else listeners.get('message')?.({ source: sender, origin: from, data })
  }
  return { out, deliver, listeners, active, sdk: window.HomeworkSDK }
}

test('SDK restores answers, validates updates, and binds notifications to its channel', async () => {
  const { out, deliver, sdk, listeners, active } = mount()
  assert.equal(out[0].target, origin)
  assert.equal(out[0].message.type, 'READY')
  const init = { type: 'INIT', protocolVersion: 1, channelId: channel, payload: {
    questions: [{ id: 'x', type: 'true_false', content: '虚构判断题', maxScoreUnits: 100 }],
    answers: { x: false }, deadlineAt: '2099-01-01T00:00:00Z', theme: { colorMode: 'light' },
  } }
  deliver(init, 'http://example.test')
  assert.equal(sdk.getAnswer('x'), undefined)
  deliver(init, origin, {})
  assert.equal(sdk.getAnswer('x'), undefined)
  deliver(init)
  assert.equal((await sdk.ready()).answers.x, false)
  assert.equal(sdk.getAnswer('x'), false)
  assert.throws(() => sdk.setAnswer('x', 0), { name: 'TypeError' })
  assert.throws(() => sdk.setAnswer('invalid', true), { name: 'TypeError' })
  sdk.setAnswer('x', true)
  sdk.saveDraft()
  sdk.submit()
  assert.equal(out.at(-3).message.payload.value, true)
  assert.equal(out.at(-2).message.type, 'SAVE_DRAFT_REQUEST')
  assert.equal(out.at(-1).message.type, 'SUBMIT_REQUEST')
  deliver({ type: 'DRAFT_STATUS', protocolVersion: 1, channelId: channel,
    payload: { status: 'saved', answers: { x: true }, lockedQuestionIds: ['x'] } })
  assert.throws(() => sdk.setAnswer('x', false), { name: 'TypeError' })
  assert.equal(sdk.getAnswer('x'), true)
  let updates = 0
  const remove = sdk.on('THEME_CHANGED', () => updates++)
  const theme = { type: 'THEME_CHANGED', protocolVersion: 1, channelId: channel, payload: { colorMode: 'dark' } }
  deliver({ ...theme, channelId: 'old-channel' })
  deliver(theme)
  remove()
  deliver(theme)
  assert.equal(updates, 1)
  listeners.get('pagehide')()
  assert.equal(listeners.has('message'), false)
  assert.equal(active.closed, true)
  assert.equal(out.filter(item => item.target).length, 1)
})
