// The resource server supplies the same exact origins as frame-ancestors.
const parents = import.meta.env.MODE === 'pages' ? [location.origin]
  : document.querySelector<HTMLMetaElement>('meta[name="banira-parents"]')?.content.split(' ') ?? []

function connect(event: MessageEvent) {
  if (window.parent === window || event.source !== window.parent || !parents.includes(event.origin)
    || event.data?.type !== 'BANIRA_PYTHON_CONNECT' || !event.ports[0]) return
  window.removeEventListener('message', connect)
  const port = event.ports[0]
  const worker = new Worker(new URL('./python.worker.ts', import.meta.url), { type: 'module' })
  let started = false
  function stop() {
    worker.terminate()
    port.close()
  }
  window.addEventListener('pagehide', stop, { once: true })
  port.onmessage = ({ data }) => {
    if (data?.type === 'stop') return stop()
    if (started || data?.id !== 1 || !['micropython', 'pyodide'].includes(data.engine)) return
    started = true
    worker.postMessage(data)
  }
  worker.onmessage = message => port.postMessage(message.data)
  worker.onerror = () => port.postMessage({ type: 'failed', message: '运行环境无法启动。' })
  port.postMessage({ type: 'connected' })
}
window.addEventListener('message', connect)
