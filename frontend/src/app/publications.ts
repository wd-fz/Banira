import type { ListPage, Option, PublicationRules } from './models'
import type { FieldIssue } from './controller'

export interface ScheduleInput extends PublicationRules {
  title: string
  versionId: string
  classIds: string[]
  releaseAt: string
  deadlineAt: string
}

export interface Plan extends Omit<ScheduleInput, 'deadlineAt'> {
  deadlineAt: string | null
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

export type ImportKind = 'students' | 'school-students' | 'homework' | 'question-bank'
export interface SpreadsheetPreview {
  id: string
  kind: ImportKind
  validCount: number
  errorCount: number
  issues: FieldIssue[]
  expiresAt: string
  school?: {
    state: 'PREVIEW' | 'RUNNING' | 'COMPLETED' | 'FAILED'
    processed: number
    classCount: number
    newClassCount: number
    error: string | null
  }
}
export type ExportKind = 'class' | 'grades' | 'knowledge' | 'analytics' | 'bank'
export interface SpreadsheetExportInput {
  requestId: string
  kind: ExportKind
  classId?: string
  assignmentId?: string
  fromDate?: string
  toDate?: string
  details: boolean
  q?: string
  status?: string
  chapter?: string
  questionType?: string
  knowledge?: string
  difficulty?: number
}
export interface SpreadsheetExport {
  id: string
  kind: ExportKind
  state: 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED'
  errorCode: string | null
  createdAt: string
  expiresAt: string
}
export interface ExportsPage {
  items: ListPage<SpreadsheetExport>
  classes: Option[]
  assignments: Option[]
}

export function classSelection(classes: Option[], selected: string[]) {
  const ids = new Set(selected)
  const names = classes.filter(item => ids.has(item.id)).map(item => item.text)
  const count = names.length
  const all = count > 0 && count === classes.length
  return {
    names, count, all, partial: count > 0 && !all,
    has: (id: string) => ids.has(id),
    toggleAll: () => all ? [] : classes.map(item => item.id),
  }
}
