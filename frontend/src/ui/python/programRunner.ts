import { computed, onScopeDispose, ref } from 'vue'
import { python, type PythonEngine, type RunResult } from './index'

const inputLimit = 20_000
let serverUrl: Promise<string> | undefined
function runnerUrl() {
  if (import.meta.env.MODE === 'pages') return Promise.resolve(new URL(import.meta.env.BASE_URL + 'python-runner.html', location.origin).href)
  serverUrl ??= fetch('/api/v1/python-runner', { cache: 'no-store' })
    .then(async response => {
      if (!response.ok) throw new Error('Python 运行服务不可用。')
      return (await response.json() as { url: string }).url
    })
    .catch(error => { serverUrl = undefined; throw error })
  return serverUrl
}

export function useProgramRunner() {
  const active = ref(false)
  const result = ref<RunResult>()
  const engine = ref<PythonEngine>(python.preferred)
  let pending: AbortController | undefined

  function stop() { pending?.abort() }
  onScopeDispose(stop)

  async function run(code: string, stdin: string) {
    if (active.value) return
    if (code.length > inputLimit || stdin.length > inputLimit) {
      result.value = { status: 'error', stdout: '', stderr: '代码或输入超过长度限制。', engine: engine.value }
      return
    }
    const task = new AbortController()
    pending = task
    active.value = true
    result.value = undefined
    const selected = engine.value
    try {
      const url = new URL(await runnerUrl())
      if (task.signal.aborted) return
      result.value = await new Promise<RunResult>(resolve => {
        const frame = document.createElement('iframe')
        frame.hidden = true
        frame.title = 'Python 运行环境'
        frame.sandbox.add('allow-scripts', 'allow-same-origin')
        frame.referrerPolicy = 'no-referrer'
        const channel = new MessageChannel()
        let timer = window.setTimeout(() => finish('unavailable', '运行环境加载失败。'), 30_000)
        function finish(status: RunResult['status'], stderr: string, stdout = '', ms?: number) {
          clearTimeout(timer)
          frame.remove()
          channel.port1.close()
          task.signal.removeEventListener('abort', cancel)
          resolve({ status, stderr, stdout, engine: selected, ms })
        }
        const cancel = () => finish('unavailable', '运行已停止。')
        task.signal.addEventListener('abort', cancel, { once: true })
        channel.port1.onmessage = ({ data }) => {
          if (data?.type === 'connected') channel.port1.postMessage({ id: 1, code, stdin, engine: selected })
          else if (data?.type === 'ready') {
            clearTimeout(timer)
            timer = window.setTimeout(() => finish('timeout', '程序超时，运行已停止。'), 5_000)
          } else if (data?.type === 'done') {
            finish(data.status === 'ok' ? 'ok' : 'error', String(data.stderr).slice(0, 65_536), String(data.stdout).slice(0, 65_536), data.ms)
          } else if (data?.type === 'failed') finish('unavailable', '运行环境无法启动。')
        }
        frame.addEventListener('load', () => frame.contentWindow?.postMessage(
          { type: 'BANIRA_PYTHON_CONNECT' }, url.origin, [channel.port2],
        ), { once: true })
        frame.src = url.href
        document.body.append(frame)
      })
    } catch {
      result.value = { status: 'unavailable', stdout: '', stderr: '运行环境加载失败。', engine: selected }
    } finally {
      if (pending === task) {
        pending = undefined
        active.value = false
      }
    }
  }
  return { running: computed(() => active.value), result, engine, run, stop }
}
