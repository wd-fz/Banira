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
 * MicroPython, whose static resources can be prefetched on the isolated origin.
 */
export const python = reactive({
  preferred: stored(),
  loading: null as PythonEngine | null,
})

export function setPreferredEngine(engine: PythonEngine) {
  python.preferred = engine
  try { localStorage.setItem(key, engine) } catch { /* Kept for this visit. */ }
}

/** Whether an error looks like something MicroPython lacks, which full Python would run. */
export function needsFullPython(result: RunResult) {
  return result.engine === 'micropython' && result.status === 'error'
    && /ImportError|no module named|NotImplementedError|not implemented|unsupported|can't import/i.test(result.stderr)
}
