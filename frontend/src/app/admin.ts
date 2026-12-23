import type { ListPage, Role } from './models'

export type AdminTab = 'overview' | 'users' | 'settings' | 'jobs' | 'audit' | 'backups' | 'updates'
export const adminTabs: AdminTab[] = ['overview', 'users', 'settings', 'jobs', 'audit', 'backups', 'updates']
export interface Authorization { password: string; reason: string }
export type AccountOperation = 'deactivate' | 'reactivate' | 'revoke-sessions' | 'reset-password'
export interface AdminAccount { id: string; username: string; displayName: string; role: Role; active: boolean; mustChangePassword: boolean }
export interface AdminSettings { revision: number; schoolName: string; personalDrafts: boolean; classroomLimit: number; aiEnabled: boolean }
export interface AdminJob {
  id: string; kind: string; state: string; attempts: number; maxAttempts: number; availableAt: string; updatedAt: string; errorCode: string | null
  cleanupAfter?: string | null; sha256?: string | null
}
export interface AuditEntry { id: string; actorId: string | null; action: string; targetType: string; targetId: string; createdAt: string; detail?: { reason?: string; fields?: string[] } }
export interface AdminOverview {
  database: string; migration: string; users: Partial<Record<Role, number>>; classCount: number
  jobs: Record<string, number>; sandboxInstalled: boolean; freeBytes: number
  releaseVersion: string | null; serverNow: string; workerLastSeen: string | null; workerOnline: boolean; lastBackupAt: string | null
  ai: { configured: boolean; enabled: boolean; learningEnabled: boolean; monthRequests: number; monthLimit: number }
}
export interface UpdateRequest {
  requestId: string; revision: number; state: string; phase: string | null; targetVersion: string | null
  notBefore: string | null; expiresAt: string | null; updatedAt: string | null; errorCode: string | null
}
export interface UpdateStatus {
  schemaVersion: number; currentVersion: string | null; currentDigest: string | null; mode: string; schoolTimeZone: string
  components?: { cli: string; agent: string; compatible: boolean; sampledAt: string } | null
  schemaRevision: string | null; agent: 'disabled' | 'offline' | 'online'; agentLastSeenAt: string | null
  candidate: { version: string; digest: string | null; schemaRevision: string; notes: string } | null
  checkedAt: string | null; checkErrorCode: string | null; phase: string; backupAt: string | null; canRequest: boolean
  activeRequest: UpdateRequest | null
}
export interface UpdatePage { status: UpdateStatus; history: ListPage<UpdateRequest> }
export interface UpdateInput extends Authorization {
  requestId: string; targetVersion: string; expectedCurrentVersion: string; expectedCurrentDigest: string | null
  maintenanceLocal: string; maintenanceMinutes: number
}
export type AdminPage =
  | { tab: 'overview'; data: AdminOverview }
  | { tab: 'users'; data: ListPage<AdminAccount> }
  | { tab: 'settings'; data: AdminSettings }
  | { tab: 'jobs' | 'backups'; data: ListPage<AdminJob> }
  | { tab: 'audit'; data: ListPage<AuditEntry> }
  | { tab: 'updates'; data: UpdatePage }
