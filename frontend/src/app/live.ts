import type { Answer, ListPage, Option, Question } from './models'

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
  round: {
    id: string
    number: number
    state: 'OPEN' | 'CLOSED' | 'REVEALED'
    question: Question
    closesAt: string
    responseCount: number
    distribution?: { id: string; label: string; count: number }[] | null
    receipt?: LiveReceipt
    scoreUnits?: number
    solution?: Answer
  } | null
  results?: { number: number; question: Question; answer: Answer; scoreUnits: number; solution: Answer }[]
}

export const quizStateName = { LOBBY: '待开始', ACTIVE: '进行中', ENDED: '已结束', CANCELLED: '已取消' } as const
