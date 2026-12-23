/// <reference lib="webworker" />
// Runs a student's program off the main thread, so a loop that never ends
// can be stopped by terminating this worker without freezing the page.
// MicroPython (~0.5 MB) is the default; Pyodide (full CPython, ~13 MB) loads
// only when chosen. Each loads the first time it is asked for.
declare const __BANIRA_MICRO_WASM__: string

type Engine = 'micropython' | 'pyodide'
interface Request { id: number; engine: Engine; code: string; stdin: string; ignorePrompts: boolean }
interface Runner { run(code: string, stdin: string, ignorePrompts: boolean): Promise<void> }

const OUTPUT_LIMIT = 64 * 1024
const runners = new Map<Engine, Promise<Runner>>()
let sink = { out: (_: string) => {}, err: (_: string) => {} }
// Output arrives as bytes, possibly splitting a character: decode as a stream.
const decoders = { out: new TextDecoder(), err: new TextDecoder() }
const write = (name: 'out' | 'err') => (bytes: Uint8Array) => { sink[name](decoders[name].decode(bytes, { stream: true })) }

// The program runs as __main__ with its own globals, and input() reads the
// given stdin line by line, as it would from a terminal (EOFError at the end).
const HARNESS = `
def __banira_run(source, stdin, ignore_prompts):
    lines = stdin.split("\\n")
    if lines and lines[-1] == "":
        lines.pop()
    lines.reverse()
    def input(prompt=""):
        if prompt and not ignore_prompts:
            print(prompt, end="")
        if not lines:
            raise EOFError("EOF when reading a line")
        return lines.pop()
    exec(compile(source, "<程序>", "exec"), {"__name__": "__main__", "input": input})
`

async function micropython(): Promise<Runner> {
  const { loadMicroPython } = await import('@micropython/micropython-webassembly-pyscript/micropython.mjs')
  const mp = await loadMicroPython({
    url: new URL(import.meta.env.BASE_URL + __BANIRA_MICRO_WASM__, self.location.origin).href,
    heapsize: 32 * 1024 * 1024,
    linebuffer: false,
    stdout: write('out'),
    stderr: write('err'),
  })
  mp.registerJsModule('js', Object.create(null))
  mp.runPython(HARNESS)
  return {
    async run(code, stdin, ignorePrompts) {
      mp.globals.set('__banira_source', code)
      mp.globals.set('__banira_stdin', stdin)
      mp.globals.set('__banira_ignore_prompts', ignorePrompts)
      mp.runPython('__banira_run(__banira_source, __banira_stdin, __banira_ignore_prompts)')
    },
  }
}

async function pyodide(): Promise<Runner> {
  const { loadPyodide } = await import('pyodide')
  const py = await loadPyodide({
    indexURL: new URL(import.meta.env.BASE_URL + 'pyodide/v1/', self.location.origin).href,
    jsglobals: Object.create(null),
  })
  // Raw writes keep a last line printed without a newline.
  py.setStdout({ write: (bytes: Uint8Array) => { write('out')(bytes); return bytes.length } })
  py.setStderr({ write: (bytes: Uint8Array) => { write('err')(bytes); return bytes.length } })
  py.runPython(HARNESS)
  return {
    async run(code, stdin, ignorePrompts) {
      const run = py.globals.get('__banira_run')
      try { run(code, stdin, ignorePrompts) } finally { run.destroy() }
    },
  }
}

/** A traceback with only the student's own frames: the harness's are noise to them. */
function ownFrames(text: string) {
  const lines = text.split('\n')
  const kept: string[] = []
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]!
    if (/^\s*File "/.test(line) && !line.includes('"<程序>"')) {
      // Pyodide prints the source line (and a caret line) under each frame.
      while (i + 1 < lines.length && /^\s{4,}\S/.test(lines[i + 1]!) && !/^\s*File "/.test(lines[i + 1]!)) i++
      continue
    }
    kept.push(line)
  }
  return kept.join('\n')
}

function runner(engine: Engine) {
  let loading = runners.get(engine)
  if (!loading) {
    loading = engine === 'pyodide' ? pyodide() : micropython()
    runners.set(engine, loading)
    loading.catch(() => runners.delete(engine))
  }
  return loading
}

self.onmessage = async (event: MessageEvent<Request | { id: number; engine: Engine; preload: true }>) => {
  const message = event.data
  try {
    const engine = await runner(message.engine)
    self.postMessage({ id: message.id, type: 'ready' })
    if ('preload' in message) return
    let stdout = '', stderr = ''
    const add = (current: string, text: string) => current.length >= OUTPUT_LIMIT ? current : (current + text).slice(0, OUTPUT_LIMIT)
    sink = { out: text => { stdout = add(stdout, text) }, err: text => { stderr = add(stderr, text) } }
    const started = performance.now()
    let status: 'ok' | 'error' = 'ok'
    try {
      await engine.run(message.code, message.stdin, message.ignorePrompts === true)
    } catch (error) {
      status = 'error'
      // Both runtimes raise the Python traceback as the JS error's message.
      const text = error instanceof Error ? error.message : String(error)
      if (!stderr.includes(text.trim())) stderr = add(stderr, text)
    }
    self.postMessage({ id: message.id, type: 'done', status, stdout, stderr: ownFrames(stderr), ms: Math.round(performance.now() - started) })
  } catch (error) {
    self.postMessage({ id: message.id, type: 'failed', message: error instanceof Error ? error.message : String(error) })
  }
}
