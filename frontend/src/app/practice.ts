import type { Answer, AnswerReview, ListPage, Question } from './models'

export type ReviewState = 'NEW' | 'SAVED' | 'REVIEWED' | 'MASTERED'
export interface ReviewItem extends AnswerReview {
  id: string
  assignmentId: string
  assignmentTitle: string
  scoreUnits: number
  state: ReviewState
  knowledge: string[]
  reviewCount: number
}
export interface Recommendation { topic: string; sampleSize: number; missed: number }
export interface ReviewPage { items: ListPage<ReviewItem>; recommendations: Recommendation[] }
export interface PracticeSet { id: string; title: string; questionCount: number; createdAt: string; questions: Question[] }
export interface PracticeResult {
  id: string; setId: string; title: string; state: 'GRADED' | 'PENDING_JUDGE' | 'PENDING_REVIEW'
  scoreUnits: number | null; maxScoreUnits: number; submittedAt: string
  answers?: (AnswerReview & { solution?: Answer })[]
}
