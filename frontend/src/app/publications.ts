import type { ListPage, Option } from './models'
import type { FieldIssue } from './controller'

export interface ScheduleInput {
  title: string
  versionId: string
  classIds: string[]
  releaseAt: string
  deadlineAt: string
}

export interface Plan extends ScheduleInput {
  id: string
  state: 'SCHEDULED' | 'PUBLISHED' | 'CANCELLED' | 'FAILED'
  revision: number
  assignmentId: string | null
  publishedAt: string | null
  errorCode: string | null
}

export interface SchedulePage {
  plans: ListPage<Plan>
  classes: Option[]
  versions: Option[]
}

export interface SupplementReceipt {
  id: string
  addedCount: number
  previousCount: number
  createdAt: string
}

export interface SupplementPage {
  available: boolean
  students: ListPage<{ id: string; displayName: string; username: string }>
  history: SupplementReceipt[]
}

export type ImportKind = 'students' | 'homework' | 'question-bank'
export interface SpreadsheetPreview {
  id: string
  kind: ImportKind
  validCount: number
  errorCount: number
  issues: FieldIssue[]
  expiresAt: string
}
