import { openDB, type DBSchema } from 'idb'
import { bounded, maxAnswerBytes } from '../../../sdk/src/protocol'
import type { Answers } from './models'

export interface SubmitSnapshot { questionId?: string; requestId: string; baseRevision: number; answers: Answers }
export interface CachedDraft {
  answers: Answers
  revision: number
  expiresAt: number
  editedAt?: number
  writeId?: string
  writeOrder?: { writer: string; sequence: number }
  submission?: SubmitSnapshot
}

export interface CachedCopy {
  key: string
  entry: CachedDraft
}

interface StoredDraft extends CachedDraft { owner: string; schema: 1 }
interface DraftDatabase extends DBSchema {
  drafts: { key: string; value: StoredDraft }
}
const prefix = 'banira.draft.'
const preference = 'banira.personal-drafts.'
const databaseName = 'banira-personal-drafts'
const ttl = 8 * 60 * 60 * 1000
const newId = () => crypto.getRandomValues(new Uint32Array(4)).join('-')
const writer = newId()
let sequence = 0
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
        && (entry.submission.questionId === undefined || typeof entry.submission.questionId === 'string')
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
      if (!user || !key.startsWith(prefix + user + '.')) {
        sessionStorage.removeItem(key)
        continue
      }
      try {
        if (!valid(JSON.parse(sessionStorage.getItem(key) ?? 'null'))) sessionStorage.removeItem(key)
      } catch { sessionStorage.removeItem(key) }
    }
  } catch { /* Browser storage is optional. */ }
}

export function sessionDraftKey(owner: string, assignment: string) { return prefix + owner + '.' + assignment }

export function editedTime(entry: CachedDraft) {
  return entry.editedAt != null && Number.isSafeInteger(entry.editedAt) ? entry.editedAt : entry.expiresAt - ttl
}

export function draftPersistence(owner: string, assignment: string, version: string, allowPersonal: boolean) {
  const sessionKey = sessionDraftKey(owner, assignment)
  const idbKey = owner + '.' + assignment + '.' + version
  // A newly opened document writes its own slot, even if the browser cloned sessionStorage.
  const ownKey = idbKey + '.' + writer
  return {
    async load() {
      const copies: CachedCopy[] = []
      const superseded: CachedCopy[] = []
      try {
        const entry = JSON.parse(sessionStorage.getItem(sessionKey) ?? 'null') as CachedDraft | null
        if (valid(entry)) copies.push({ key: sessionKey, entry })
        else sessionStorage.removeItem(sessionKey)
      } catch { /* Cache is optional. */ }
      if (!allowPersonal || !personalDrafts(owner)) return { copies, superseded, failure: false }
      try {
        const session = copies[0]?.entry.writeOrder
        await writes
        const range = IDBKeyRange.bound(idbKey, idbKey + '.\uffff')
        const tx = (await storage()).transaction('drafts')
        for (let cursor = await tx.store.openCursor(range); cursor; cursor = await cursor.continue()) {
          if (cursor.value.owner === owner && cursor.value.schema === 1 && valid(cursor.value)) {
            const copy = { key: cursor.key, entry: cursor.value }
            const device = copy.entry.writeOrder
            // Reload can interrupt a pending IndexedDB write after sessionStorage
            // has advanced. Compare only ordered writes by the very same document.
            // A cloned tab may still have an older session than the live writer.
            if (session && device && session.writer === device.writer && cursor.key === idbKey + '.' + session.writer
              && Number.isSafeInteger(session.sequence) && Number.isSafeInteger(device.sequence)
              && session.sequence > device.sequence) {
              superseded.push(copy)
            } else copies.push(copy)
          }
        }
        return { copies, superseded, failure: false }
      } catch { return { copies, superseded, failure: true } }
    },
    async save(draft?: Omit<CachedDraft, 'expiresAt' | 'writeId' | 'writeOrder'>, replaced: CachedCopy[] = []) {
      const entry = draft && {
        ...draft, expiresAt: Date.now() + ttl, writeId: newId(), writeOrder: { writer, sequence: ++sequence },
      }
      let failure = false
      try {
        if (entry) sessionStorage.setItem(sessionKey, JSON.stringify(entry))
        else sessionStorage.removeItem(sessionKey)
      } catch { failure = true }
      if (!allowPersonal || !personalDrafts(owner)) return !failure
      try {
        await queue(async () => {
          const tx = (await storage()).transaction('drafts', 'readwrite')
          for (const previous of replaced) {
            if (previous.key === sessionKey || previous.key === ownKey) continue
            const current = await tx.store.get(previous.key)
            // A live tab may have edited its copy after this page displayed it.
            if (current && (current.writeId ? current.writeId === previous.entry.writeId
              : JSON.stringify(current) === JSON.stringify(previous.entry))) await tx.store.delete(previous.key)
          }
          if (entry && personalDrafts(owner)) await tx.store.put({ ...entry, owner, schema: 1 }, ownKey)
          else await tx.store.delete(ownKey)
          await tx.done
        })
        return true
      } catch { return false }
    },
  }
}
