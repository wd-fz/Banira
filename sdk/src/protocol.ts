export const protocolVersion = 1
export const maxAnswerChars = 20_000
export const maxQuestions = 200
export const maxAnswerBytes = 2 * 1024 * 1024

export type AnswerValue = string | string[] | boolean | Record<string, string> | null
export type AnswerMap = Record<string, AnswerValue>

export interface PublicQuestion {
  id: string
  /** `short_answer` and `essay` appear only in versions imported before they were removed. */
  type: 'single_choice' | 'multiple_choice' | 'true_false' | 'fill_blank' | 'programming' | 'short_answer' | 'essay'
  content: string
  maxScoreUnits: number
  options?: { id: string; text: string }[]
  blanks?: { id: string; label?: string }[]
  /** Programming: the program to complete, with each blank written as {{blank id}}. */
  code?: string
  samples?: { input: string; output: string }[]
}

export type UiEngine = 'md3e' | 'miuix' | 'konsta' | 'html'

export interface Theme {
  uiEngine: UiEngine
  colorMode: 'light' | 'dark'
  accent: string
  animations: boolean
  tokens: { primary: string; surface: string; onSurface: string }
}

export interface HomeworkContext {
  questions: PublicQuestion[]
  answers: AnswerMap
  deadlineAt: string
  lockedQuestionIds?: string[]
  readOnly?: boolean
  theme: Theme
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && Object.getPrototypeOf(value) === Object.prototype
}

export function validAnswer(question: PublicQuestion, value: unknown): value is AnswerValue {
  if (value === null) return true
  switch (question.type) {
    case 'single_choice':
      return typeof value === 'string' && question.options?.some(option => option.id === value) === true
    case 'multiple_choice':
      return Array.isArray(value) && value.length <= (question.options?.length ?? 0)
        && value.every(id => typeof id === 'string' && question.options?.some(option => option.id === id))
        && new Set(value).size === value.length
    case 'true_false':
      return typeof value === 'boolean'
    case 'fill_blank':
    case 'programming':
      return isRecord(value) && Object.keys(value).length <= (question.blanks?.length ?? 0)
        && Object.entries(value).every(([id, text]) => typeof text === 'string' && text.length <= maxAnswerChars
          && question.blanks?.some(blank => blank.id === id))
    case 'short_answer':
    case 'essay':
      return typeof value === 'string' && value.length <= maxAnswerChars
  }
}

export function bounded(value: unknown, limit: number) {
  try { return new TextEncoder().encode(JSON.stringify(value)).byteLength <= limit } catch { return false }
}

export function messageHeader(value: unknown) {
  if (!isRecord(value) || value.protocolVersion !== protocolVersion || typeof value.type !== 'string') return
  return value
}
