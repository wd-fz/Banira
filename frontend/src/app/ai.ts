import type { AuthorQuestionType, HomeworkDocument } from './homeworkEditor'
import type { ListPage } from './models'

export type LearningContext = 'study' | 'review' | 'practice'
export type LearningMode = 'hint' | 'explain' | 'code' | 'variation'
export interface ConversationInput { context: LearningContext; contextId?: string }
export const attachmentLabels = { question: '题干', answer: '我的作答', explanation: '已公开的解析' } as const
export type LearningAttachment = keyof typeof attachmentLabels
export interface LearningInput {
  mode: LearningMode
  text: string
  consent: boolean
  useHistory: boolean
  include: LearningAttachment[]
  previewRevision: string
}
export interface LearningPreview {
  context: { topic?: string[]; questionType?: string }
  attachments: Partial<Record<LearningAttachment, string>>
  history: { question: string; reply: string }[]
  revision: string
}
export interface GenerationInput {
  topic: string
  scope: string
  language: 'zh-CN' | 'en'
  questionType: AuthorQuestionType
  count: number
  difficulty: number
  scoreUnits: number
  materialIds: string[]
  consent: boolean
}

interface AiRequest {
  id: string
  state: 'PENDING' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED' | 'ACCEPTED'
  createdAt: string
  expiresAt: string
  errorCode: string | null
}

export interface Generation extends AiRequest {
  topic: string
  draftId: string | null
  document?: HomeworkDocument | null
}
export interface GenerationList { enabled: boolean; items: ListPage<Generation> }
export interface Conversation {
  id: string
  context: LearningContext
  contextId: string | null
  createdAt: string
  expiresAt: string
}
export interface LearningMessage extends AiRequest {
  text: string | null
  mode: LearningMode | null
  reply: { text: string; unverifiedExample: boolean } | null
}
export interface ConversationList { enabled: boolean; allowed: boolean; items: ListPage<Conversation> }
export interface ConversationDetail extends Conversation { enabled: boolean; preview: LearningPreview | null; messages: ListPage<LearningMessage> }

export const aiStates = {
  PENDING: '处理中', SUCCEEDED: '已完成', FAILED: '请求失败', CANCELLED: '已取消', ACCEPTED: '已存为草稿',
} as const
export const learningContexts = { study: '独立学习', review: '错题讲解', practice: '专项练习' } as const
export const learningModes = { hint: '下一步提示', explain: '概念讲解', code: '代码错误分析', variation: '再练一道' } as const
