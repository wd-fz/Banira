declare module '@micropython/micropython-webassembly-pyscript/micropython.mjs' {
  interface MicroPython {
    registerJsModule(name: string, module: object): void
    runPython(code: string): unknown
    globals: { get(key: string): unknown; set(key: string, value: unknown): void }
  }
  export function loadMicroPython(options: {
    url?: string
    heapsize?: number
    pystack?: number
    linebuffer?: boolean
    stdout?: (bytes: Uint8Array) => void
    stderr?: (bytes: Uint8Array) => void
  }): Promise<MicroPython>
}
