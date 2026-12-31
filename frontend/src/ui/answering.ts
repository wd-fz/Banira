import type { AnswerCell } from '../app/format'

// Use the active layout's clearance for its sticky controls, including
// larger text. Never scroll a short question that is already in view.
export function focusQuestion(target?: HTMLElement) {
  if (!target) return
  target.focus({ preventScroll: true })
  const title = target.getBoundingClientRect()
  const clearance = parseFloat(getComputedStyle(target).scrollMarginTop)
  const limit = window.innerHeight - 150
  // Include the question number, type and points whenever doing so still
  // leaves at least half the reading area for the prompt on short screens.
  const body = target.closest('.question-body')
  const anchor = body && title.top - body.getBoundingClientRect().top < (limit - clearance) / 2 ? body : target
  if (anchor.getBoundingClientRect().top < clearance || title.bottom > limit) anchor.scrollIntoView({ block: 'start' })
}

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
