import { reactive } from 'vue'

export type PythonEngine = 'micropython' | 'pyodide'
export interface RunResult {
  status: 'ok' | 'error' | 'timeout' | 'unavailable'
  stdout: string
  stderr: string
  engine: PythonEngine
  ms?: number
}

export const engineNames: Record<PythonEngine, string> = { micropython: 'MicroPython', pyodide: '完整 Python（Pyodide）' }

const key = 'banira.python-engine'
function stored(): PythonEngine {
  try { return localStorage.getItem(key) === 'pyodide' ? 'pyodide' : 'micropython' } catch { return 'micropython' }
}

/**
 * Students' programs run in the browser, in a worker. MicroPython is small and
 * starts at once, so it is the default; full CPython (Pyodide) is much larger
 * and is fetched only when chosen in settings or picked for a program
 * MicroPython can't run. Neither is loaded before a program needs it, except
 * MicroPython, which an attempt with programs preloads once the page is idle.
 */
export const python = reactive({
  preferred: stored(),
  loading: null as PythonEngine | null,
  loaded: [] as PythonEngine[],
})

export function setPreferredEngine(engine: PythonEngine) {
  python.preferred = engine
  try { localStorage.setItem(key, engine) } catch { /* Kept for this visit. */ }
}

type Reply =
  | { id: number; type: 'ready' }
  | { id: number; type: 'done'; status: 'ok' | 'error'; stdout: string; stderr: string; ms: number }
  | { id: number; type: 'failed'; message: string }

let worker: Worker | null = null
let sequence = 0
const waiting = new Map<number, (reply: Reply) => void>()

function connect() {
  if (worker) return worker
  worker = new Worker(new URL('./python.worker.ts', import.meta.url), { type: 'module' })
  worker.onmessage = (event: MessageEvent<Reply>) => waiting.get(event.data.id)?.(event.data)
  return worker
}

function restart() {
  worker?.terminate()
  worker = null
  python.loaded = []
  for (const resolve of waiting.values()) resolve({ id: -1, type: 'failed', message: '运行已中止。' })
  waiting.clear()
}

function send(engine: PythonEngine, message: object, onReady?: () => void) {
  const id = ++sequence
  if (!python.loaded.includes(engine)) python.loading = engine
  return new Promise<Reply>(resolve => {
    waiting.set(id, reply => {
      if (reply.type === 'ready') {
        if (!python.loaded.includes(engine)) python.loaded = [...python.loaded, engine]
        if (python.loading === engine) python.loading = null
        onReady?.()
        if ('preload' in message) { waiting.delete(id); resolve(reply) }
        return
      }
      waiting.delete(id)
      if (python.loading === engine) python.loading = null
      resolve(reply)
    })
    connect().postMessage({ id, engine, ...message })
  })
}

/** Fetches and starts a runtime ahead of the first run, without blocking anything. */
export function preloadPython(engine: PythonEngine = python.preferred) {
  if (python.loaded.includes(engine) || python.loading === engine) return
  void send(engine, { preload: true })
}

/** Runs a program with the given stdin; it is stopped after `seconds` of running (loading excluded). */
export async function runPython(code: string, stdin: string, engine: PythonEngine = python.preferred, seconds = 5): Promise<RunResult> {
  let timer = 0
  let timedOut = false
  const reply = await send(engine, { code, stdin }, () => {
    timer = window.setTimeout(() => { timedOut = true; restart() }, seconds * 1000)
  })
  window.clearTimeout(timer)
  if (timedOut) return { status: 'timeout', stdout: '', stderr: `程序运行超过 ${seconds} 秒，已停止。检查是否有死循环，或输入是否足够。`, engine }
  if (reply.type === 'failed') return { status: 'unavailable', stdout: '', stderr: reply.message, engine }
  if (reply.type !== 'done') return { status: 'unavailable', stdout: '', stderr: '', engine }
  return { status: reply.status, stdout: reply.stdout, stderr: reply.stderr, engine, ms: reply.ms }
}

/** Whether an error looks like something MicroPython lacks, which full Python would run. */
export function needsFullPython(result: RunResult) {
  return result.engine === 'micropython' && result.status === 'error'
    && /ImportError|no module named|NotImplementedError|not implemented|unsupported|can't import/i.test(result.stderr)
}
