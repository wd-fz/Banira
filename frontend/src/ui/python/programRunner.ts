import { computed, onScopeDispose, ref } from 'vue'
import { python, type PythonEngine, type RunResult } from './index'

const inputLimit = 20_000
async function runnerUrl(signal: AbortSignal) {
  if (import.meta.env.MODE === 'pages') return new URL(import.meta.env.BASE_URL + 'python-runner.html', location.origin)
  const response = await fetch('/api/v1/python-runner', { cache: 'no-store', redirect: 'error', signal })
  if (!response.ok) throw new Error('Python 运行服务不可用。')
  const url = new URL((await response.json() as { url: string }).url)
  if (url.hostname === location.hostname || url.protocol !== location.protocol || url.pathname !== '/python-runner.html'
    || url.search || url.hash || url.username || url.password) throw new Error('Python 运行地址无效。')
  return url
}

export async function isolatedRun(engine: PythonEngine, signal: AbortSignal, program?: { code: string; stdin: string; ignorePrompts: boolean }): Promise<RunResult> {
  const failure: RunResult = { status: 'unavailable', stdout: '', stderr: '运行环境加载失败。', engine }
  try {
    // Chromium 109 on Windows 7 supports AbortController but not AbortSignal.any.
    const loading = new AbortController()
    const abort = () => loading.abort()
    if (signal.aborted) return failure
    signal.addEventListener('abort', abort, { once: true })
    const lookupTimeout = window.setTimeout(abort, 15_000)
    let url: URL
    try {
      url = await runnerUrl(loading.signal)
    } finally {
      clearTimeout(lookupTimeout)
      signal.removeEventListener('abort', abort)
    }
    if (signal.aborted) return failure
    return await new Promise<RunResult>(resolve => {
      const frame = document.createElement('iframe')
      frame.hidden = true
      frame.title = 'Python 运行环境'
      frame.sandbox.add('allow-scripts', 'allow-same-origin')
      frame.referrerPolicy = 'no-referrer'
      const channel = new MessageChannel()
      let phase: 'connecting' | 'loading' | 'running' | 'closed' = 'connecting'
      let timer = window.setTimeout(() => finish('unavailable', '运行环境加载失败。'), 30_000)
      function finish(status: RunResult['status'], stderr: string, stdout = '', ms?: number) {
        if (phase === 'closed') return
        phase = 'closed'
        clearTimeout(timer)
        channel.port1.postMessage({ type: 'stop' })
        frame.remove()
        channel.port1.close()
        signal.removeEventListener('abort', cancel)
        resolve({ status, stderr, stdout, engine, ms })
      }
      const cancel = () => finish('unavailable', '运行已停止。')
      signal.addEventListener('abort', cancel, { once: true })
      channel.port1.onmessage = ({ data }) => {
        if (data?.type === 'failed') return finish('unavailable', '运行环境无法启动。')
        if (phase === 'connecting' && data?.type === 'connected') {
          phase = 'loading'
          channel.port1.postMessage({ id: 1, engine, ...(program ?? { preload: true }) })
        } else if (phase === 'loading' && data?.type === 'ready' && data.id === 1) {
          if (!program) return finish('ok', '')
          phase = 'running'
          python.loading = null
          clearTimeout(timer)
          timer = window.setTimeout(() => finish('timeout', '程序超时，运行已停止。'), 5_000)
        } else if (phase === 'running' && data?.type === 'done' && data.id === 1) {
          finish(data.status === 'ok' ? 'ok' : 'error', String(data.stderr).slice(0, 65_536),
            String(data.stdout).slice(0, 65_536), typeof data.ms === 'number' ? data.ms : undefined)
        }
      }
      frame.addEventListener('load', () => frame.contentWindow?.postMessage(
        { type: 'BANIRA_PYTHON_CONNECT' }, url.origin, [channel.port2],
      ), { once: true })
      frame.src = url.href
      document.body.append(frame)
    })
  } catch {
    return failure
  }
}

let preloaded = false
export function preloadPython(engine: PythonEngine) {
  if (preloaded) return
  preloaded = true
  void isolatedRun(engine, new AbortController().signal)
}

export function useProgramRunner() {
  const active = ref(false)
  const result = ref<RunResult>()
  const engine = ref<PythonEngine>(python.preferred)
  let pending: AbortController | undefined

  function stop() { pending?.abort() }
  onScopeDispose(stop)

  async function run(code: string, stdin: string, ignorePrompts = false) {
    if (active.value) return
    if (code.length > inputLimit || stdin.length > inputLimit) {
      result.value = { status: 'error', stdout: '', stderr: '代码或输入超过长度限制。', engine: engine.value }
      return
    }
    const task = new AbortController()
    pending = task
    active.value = true
    python.loading = engine.value
    result.value = undefined
    try {
      result.value = await isolatedRun(engine.value, task.signal, { code, stdin, ignorePrompts })
    } finally {
      pending = undefined
      active.value = false
      python.loading = null
    }
  }
  return { running: computed(() => active.value), result, engine, run, stop }
}
