import type { Answer, AnswerReview, ListPage, Question } from './models'

export type ReviewState = 'NEW' | 'SAVED' | 'REVIEWED' | 'MASTERED'
export interface ReviewItem extends AnswerReview {
  id: string
  assignmentId: string
  assignmentTitle: string
  submittedAt: string
  scoreUnits: number
  state: ReviewState
  knowledge: string[]
  reviewCount: number
  due?: boolean
}
export interface Recommendation { topic: string; sampleSize: number; missed: number }
export interface ReviewPage { aiEnabled?: boolean; canEnableAI?: boolean; items: ListPage<ReviewItem>; recommendations: Recommendation[] }
export interface PracticeSet { id: string; title: string; questionCount: number; createdAt: string; questions: Question[] }
export interface PracticeResult {
  aiEnabled?: boolean
  id: string; setId: string; title: string; state: 'GRADED' | 'PENDING_JUDGE' | 'PENDING_REVIEW'
  scoreUnits: number | null; maxScoreUnits: number; submittedAt: string
  answers?: (AnswerReview & { solution?: Answer })[]
}
