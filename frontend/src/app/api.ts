import type { FieldIssue } from './controller'

type Details = Record<string, unknown> & { issues?: FieldIssue[] }

export class ApiFailure extends Error {
  constructor(readonly status: number, readonly code: string, message: string, readonly details: Details = {}) {
    super(message)
  }
}

interface Transport {
  csrfPath?: string
  headers?: () => Record<string, string>
  reauthenticate?: () => Promise<boolean>
}

export function createApi(options: Transport = {}) {
  let token: Promise<string> | undefined
  let account: string | undefined

  async function send<T>(path: string, init: RequestInit = {}, csrf?: string, decode?: (response: Response) => Promise<T>): Promise<T> {
    const headers = new Headers(init.headers)
    for (const [name, value] of Object.entries(options.headers?.() ?? {})) headers.set(name, value)
    if (csrf) headers.set('X-CSRF-Token', csrf)
    if (typeof init.body === 'string') headers.set('Content-Type', 'application/json')
    const timer = new AbortController()
    const signal = init.signal
    const abort = () => timer.abort()
    signal?.addEventListener('abort', abort, { once: true })
    if (signal?.aborted) abort()
    const timeout = window.setTimeout(abort, path === '/admin/ai/test' ? 70_000 : 20_000)
    try {
      const response = await fetch(`/api/v1${path}`, {
        ...init, headers, signal: timer.signal, credentials: 'same-origin', cache: 'no-store',
      })
      if (response.ok && decode) return await decode(response)
      const body = await response.json().catch(() => undefined)
      if (!response.ok || body === undefined) {
        const error = body?.error
        throw new ApiFailure(response.status, error?.code ?? body?.errorCode ?? 'SERVICE_UNAVAILABLE',
          error?.message ?? '暂时无法连接作业服务，请重试。', error?.details)
      }
      return body as T
    } catch (error) {
      if (error instanceof ApiFailure) throw error
      throw new ApiFailure(0, 'NETWORK_ERROR', '网络连接中断或请求超时，请重试。')
    } finally {
      window.clearTimeout(timeout)
      signal?.removeEventListener('abort', abort)
    }
  }

  function csrf() {
    token ??= send<{ csrfToken: string }>(options.csrfPath ?? '/auth/csrf').then(result => result.csrfToken).catch(error => {
      token = undefined
      throw error
    })
    return token
  }

  async function change<T>(path: string, method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', data?: object | FormData,
    decode?: (response: Response) => Promise<T>, keepalive = false): Promise<T> {
    const request: RequestInit = {
      method,
      headers: account && path !== '/auth/login' ? { 'X-Banira-Account': account } : undefined,
      body: data instanceof FormData ? data : data ? JSON.stringify(data) : undefined,
    }
    // Browsers cap all outstanding keepalive requests at 64 KiB.
    if (keepalive && typeof request.body === 'string' && new Blob([request.body]).size < 60_000) request.keepalive = true
    const current = await csrf()
    try {
      return await send(path, request, current, decode)
    } catch (error) {
      if (error instanceof ApiFailure && error.code === 'OPS_REAUTH_REQUIRED' && options.reauthenticate && await options.reauthenticate()) {
        token = undefined
        return send(path, request, await csrf(), decode)
      }
      if (!(error instanceof ApiFailure) || error.code !== 'CSRF_FAILED') throw error
      if (token && await token === current) token = undefined
      return send(path, request, await csrf(), decode)
    }
  }

  return { get: send, change, resetToken: () => { token = undefined }, setAccount: (id?: string) => { account = id } }
}

export type BaniraApi = ReturnType<typeof createApi>
