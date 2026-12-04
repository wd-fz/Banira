import { openDB, type DBSchema } from 'idb'
import { bounded, maxAnswerBytes } from '../../../sdk/src/protocol'
import type { Answers } from './models'

export interface SubmitSnapshot { requestId: string; baseRevision: number; answers: Answers }
export interface CachedDraft {
  answers: Answers
  revision: number
  expiresAt: number
  submission?: SubmitSnapshot
}

interface StoredDraft extends CachedDraft { owner: string; schema: 1 }
interface DraftDatabase extends DBSchema {
  drafts: { key: string; value: StoredDraft }
}
const prefix = 'banira.draft.'
const preference = 'banira.personal-drafts.'
const databaseName = 'banira-personal-drafts'
let connection: ReturnType<typeof openDB<DraftDatabase>> | undefined
let writes: Promise<unknown> = Promise.resolve()
const storage = () => connection ??= openDB<DraftDatabase>(databaseName, 1, {
  upgrade(db) { db.createObjectStore('drafts') },
})
function queue<T>(action: () => Promise<T>) {
  const next = writes.then(action)
  writes = next.catch(() => undefined)
  return next
}

function valid(entry: CachedDraft | null | undefined): entry is CachedDraft {
  return Boolean(entry && entry.expiresAt > Date.now() && Number.isSafeInteger(entry.revision)
    && bounded(entry.answers, maxAnswerBytes) && (!entry.submission
      || (typeof entry.submission.requestId === 'string' && Number.isSafeInteger(entry.submission.baseRevision)
        && bounded(entry.submission.answers, maxAnswerBytes))))
}

export function personalDrafts(user: string) {
  try { return localStorage.getItem(preference + user) === 'yes' }
  catch { return false }
}

export async function setPersonalDrafts(user: string, enabled: boolean) {
  if (enabled) {
    await storage()
    localStorage.setItem(preference + user, 'yes')
  } else {
    localStorage.removeItem(preference + user)
    await clearPersonalDrafts(user)
  }
}

export function clearPersonalDrafts(user?: string, assignment?: string, keepOtherUsers = false) {
  return queue(async () => {
    if (!connection && typeof indexedDB.databases === 'function'
      && !(await indexedDB.databases()).some(db => db.name === databaseName)) return
    const db = await storage()
    const tx = db.transaction('drafts', 'readwrite')
    for (let cursor = await tx.store.openCursor(); cursor; cursor = await cursor.continue()) {
      const value = cursor.value
      const matches = keepOtherUsers ? value.owner !== user : !user || value.owner === user
      if (!valid(value) || (matches && (!assignment || cursor.key.startsWith(user + '.' + assignment + '.')))) {
        await cursor.delete()
      }
    }
    await tx.done
  })
}

export function retainSessionDrafts(user?: string) {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (!key.startsWith(prefix)) continue
      const entry = JSON.parse(sessionStorage.getItem(key) ?? 'null') as CachedDraft | null
      if (!user || !key.startsWith(prefix + user + '.') || !valid(entry)) sessionStorage.removeItem(key)
    }
  } catch { /* Browser storage is optional. */ }
}

export function sessionDraftKey(owner: string, assignment: string) { return prefix + owner + '.' + assignment }

export function draftPersistence(owner: string, assignment: string, version: string, allowPersonal: boolean) {
  const sessionKey = sessionDraftKey(owner, assignment)
  const idbKey = owner + '.' + assignment + '.' + version
  return {
    async load() {
      let current: CachedDraft | undefined
      try {
        const entry = JSON.parse(sessionStorage.getItem(sessionKey) ?? 'null') as CachedDraft | null
        if (valid(entry)) current = entry
        else sessionStorage.removeItem(sessionKey)
      } catch { /* Cache is optional. */ }
      if (!allowPersonal || !personalDrafts(owner)) return { entry: current, failure: false }
      try {
        const personal = await queue(async () => (await storage()).get('drafts', idbKey))
        if (personal?.owner === owner && personal.schema === 1 && valid(personal)
          && (!current || current.expiresAt < personal.expiresAt)) current = personal
        return { entry: current, failure: false }
      } catch { return { entry: current, failure: true } }
    },
    async save(entry?: CachedDraft) {
      let failure = false
      try {
        if (entry) sessionStorage.setItem(sessionKey, JSON.stringify(entry))
        else sessionStorage.removeItem(sessionKey)
      } catch { failure = true }
      if (!allowPersonal || !personalDrafts(owner)) return !failure
      try {
        await queue(async () => {
          const db = await storage()
          // Opt-out may have happened while this write was waiting.
          if (entry && personalDrafts(owner)) await db.put('drafts', { ...entry, owner, schema: 1 }, idbKey)
          else await db.delete('drafts', idbKey)
        })
        return true
      } catch { return false }
    },
  }
}
