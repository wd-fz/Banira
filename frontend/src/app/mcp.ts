import type { BaniraApi } from './api'

export interface Connection {
  id: string
  name: string
  tools: string[]
  scope: string
  fullAccess: boolean
  oauth: boolean
  expiresAt: string
  lastUsed: string | null
}

export interface McpStatus {
  url: string
  consent: { id: string; name: string; callback: string; scope: string } | null
  connections: Connection[]
  tools: { name: string; label: string; mode: 'read' | 'write' | 'confirm' }[]
  pending: { id: string; name: string; tool: string; targets: string[]; arguments: Record<string, unknown>; expiresAt: string }[]
  events: { at: string; action: string; client: string; tool: string | null }[]
}

interface Permissions { fullAccess: boolean; tools: string[]; password: string }
interface Receipt { message: string; result?: { base64?: string; mimeType?: string } }
const root = '/me/mcp'
const connection = (id: string) => root + '/connections/' + encodeURIComponent(id)

export function teacherMcp(api: BaniraApi) {
  return {
    status: (flow?: string) => api.get<McpStatus>(root + (flow ? '?flow=' + encodeURIComponent(flow) : '')),
    create: (body: Permissions & { name: string; days: number; flow?: string }) =>
      api.change<{ token: string } | { redirect: string }>(root, 'POST', body),
    decline: (flow: string) => api.change<{ redirect: string }>(root, 'POST', { flow, deny: true }),
    update: (id: string, body: Permissions) => api.change<Receipt>(connection(id), 'PUT', body),
    revoke: (id: string) => api.change<Receipt>(connection(id), 'DELETE'),
    decide: (id: string, approve: boolean, password?: string) =>
      api.change<Receipt>(root + '/pending/' + encodeURIComponent(id), 'POST', { approve, password }),
  }
}
