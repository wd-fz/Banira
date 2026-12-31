import type { AnswerCell } from '../app/format'

export interface AnswerList {
  cells: AnswerCell[]
  current?: number
  disabled?: boolean
  label: string
}

interface PaperAction {
  label: string
  disabled: boolean
  loading?: boolean
}

/** Assignments and practice have different persistence, hand-in and navigation rules. */
export interface PaperNavigation {
  cells: AnswerCell[]
  current: number
  answered: number
  progressLabel: string
  navigable: boolean
  pending: boolean
  draft?: { label: string; saved: boolean; failed: boolean }
  save?: PaperAction
  submit?: PaperAction
}

export interface PaperEvents {
  select: [index: number]
  save: []
  submit: []
}
