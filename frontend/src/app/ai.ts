import type { AuthorQuestionType, HomeworkDocument } from './homeworkEditor'
import type { ListPage } from './models'

export type LearningContext = 'study' | 'review' | 'practice'
export type LearningMode = 'hint' | 'explain' | 'code' | 'variation' | 'guided'
export const guideSteps = {
  read: { label: '1 · 读懂题意', prompt: '题目希望你输入什么、输出什么？用自己的话举一个小例子。' },
  plan: { label: '2 · 拆解思路', prompt: '准备把问题拆成几步？写下你的想法和卡住的地方。' },
  trace: { label: '3 · 跟踪变量', prompt: '贴出一小段代码，写出一个输入、预期结果和实际现象。' },
  test: { label: '4 · 验证边界', prompt: '写出你想测试的特殊输入和预期结果，检查是否有遗漏。' },
}
export type GuideStep = keyof typeof guideSteps
export interface ConversationInput { context: LearningContext; contextId?: string }
export const attachmentLabels = { question: '题干', answer: '我的作答', explanation: '已公开的解析' } as const
export type LearningAttachment = keyof typeof attachmentLabels
export interface LearningInput {
  mode: LearningMode
  step?: GuideStep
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
  step: GuideStep | null
  reply: { text: string; unverifiedExample: boolean } | null
}
export interface ConversationList { enabled: boolean; allowed: boolean; items: ListPage<Conversation> }
export interface ConversationDetail extends Conversation { enabled: boolean; preview: LearningPreview | null; messages: ListPage<LearningMessage> }

export const aiStates = {
  PENDING: '处理中', SUCCEEDED: '已完成', FAILED: '请求失败', CANCELLED: '已取消', ACCEPTED: '已存为草稿',
} as const
export const learningContexts = { study: '独立学习', review: '错题讲解', practice: '专项练习' } as const
export const learningModes = { hint: '下一步提示', explain: '概念讲解', code: '代码错误分析', guided: '分步编程辅导', variation: '再练一道' } as const

export type ReportKind = 'analytics' | 'comments'
export interface ReportScope {
  classId?: string
  assignmentId?: string
  fromDate?: string
  toDate?: string
  submissionIds?: string[]
}
export interface ReportPlan { kind: ReportKind; scope: ReportScope }
interface Skill { skill: string; answers: number; percent: number }
export interface ReportPreview {
  content: { expected: number; submitted: number; graded: number; averagePercent: number; skills: Skill[] }
    | { papers: { index: number; percent: number; skills: Skill[] }[] }
  labels: Record<string, string>
  revision: string
}
export interface CommentEntry { submissionId: string; comment: string }
export interface TeacherReport extends AiRequest {
  kind: ReportKind
  count: number
  text?: string
  scope?: ReportScope
  scopeLabel?: string
  comments?: { submissionId: string; name: string; username: string; title: string; previous: string; suggestion: string }[]
}
export interface ReportList { enabled: boolean; items: ListPage<TeacherReport> }
