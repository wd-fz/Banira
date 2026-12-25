import type { Answer, ContentFormat, ListPage, Option, Question } from './models'

export interface QuizSummary {
  id: string
  title: string
  state: 'LOBBY' | 'ACTIVE' | 'ENDED' | 'CANCELLED'
  revision: number
  createdAt: string
  startedAt: string | null
  endedAt: string | null
}

export interface QuizList {
  quizzes: ListPage<QuizSummary>
  classes?: Option[]
  versions?: Option[]
}

export type QuizAction = 'start' | 'close' | 'reveal' | 'next' | 'end' | 'cancel' | 'reveal-all'
  | 'project-answer' | 'project-explanation' | 'hide-answer'

export type ChoiceCount = { id: string; label: string; count: number }
export interface QuizReport {
  members: { id: string; username: string; displayName: string; joined: boolean }[]
  rounds: {
    number: number
    question: Question
    opened: boolean
    responseCount: number
    correctCount: number
    correctRate: number | null
    distribution: ChoiceCount[]
    missing: string[]
  }[]
}

interface Explanation { explanation?: string; explanationFormat?: ContentFormat }

export interface QuizInput {
  title: string
  classIds: string[]
  source: 'version' | 'bank'
  sourceId?: string
  questionIds: string[]
  durationSeconds: number
  allowChanges: boolean
}

export interface LiveReceipt {
  revision: number
  answer: Answer
  receivedAt: string
}

export interface LiveQuizState extends QuizSummary {
  serverNow: string
  joinedCount: number
  audienceCount: number
  roundCount: number
  unrevealedCount: number
  joined: boolean
  allowChanges: boolean
  round: Explanation & {
    id: string
    number: number
    state: 'OPEN' | 'CLOSED' | 'REVEALED'
    question: Question
    closesAt: string
    responseCount: number
    distribution?: ChoiceCount[] | null
    projectionMode?: 'hidden' | 'answer' | 'explanation'
    receipt?: LiveReceipt
    scoreUnits?: number
    solution?: Answer
  } | null
  results?: (Explanation & { number: number; question: Question; answer: Answer; scoreUnits: number; solution: Answer })[]
}

/** Seconds as a clock reads them: 0:24, 1:30. */
export const clockText = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`

export const quizStateName = { LOBBY: '待开始', ACTIVE: '进行中', ENDED: '已结束', CANCELLED: '已取消' } as const
