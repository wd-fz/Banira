// This document is served from the resource origin. It accepts a private channel
// from the embedding app, then starts the existing Python WASM worker.
window.addEventListener('message', event => {
  if (event.source !== window.parent || event.data?.type !== 'BANIRA_PYTHON_CONNECT' || !event.ports[0]) return
  const port = event.ports[0]
  const worker = new Worker(new URL('./python.worker.ts', import.meta.url), { type: 'module' })
  port.onmessage = message => worker.postMessage(message.data)
  worker.onmessage = message => port.postMessage(message.data)
  worker.onerror = () => port.postMessage({ type: 'failed', message: '运行环境无法启动。' })
  port.postMessage({ type: 'connected' })
}, { once: true })
