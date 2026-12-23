import type { Blank, ContentFormat, Option, ProgramTest, Sample } from './models'

export type AuthorQuestionType = 'single_choice' | 'multiple_choice' | 'true_false' | 'fill_blank' | 'programming' | 'programming_full'

export interface BlankRule {
  accepted: string[]
  scoreUnits: number
  trim?: boolean
  caseSensitive?: boolean
  ignoreSpaces?: boolean
}

export interface AuthorQuestion {
  id: string
  type: AuthorQuestionType
  content: string
  contentFormat?: ContentFormat
  maxScoreUnits: number
  options?: Option[]
  blanks?: Blank[]
  code?: string
  language?: 'python'
  starterCode?: string
  samples?: Sample[]
  ignoreInputPrompts?: boolean
  explanation?: string
  explanationFormat?: ContentFormat
  knowledgePoints?: string[]
  grading: {
    retryHint?: string
    answer?: string | boolean
    answers?: string[]
    mode?: 'exact'
    blanks?: Record<string, BlankRule>
    tests?: ProgramTest[]
    fullCreditOnPass?: boolean
    referenceCode?: string
    releaseReference?: boolean
  }
}

export interface HomeworkDocument {
  schemaVersion: 2
  renderer: 'native'
  title: string
  description?: string
  descriptionFormat?: ContentFormat
  questions: AuthorQuestion[]
}

export interface TeacherDraftSummary {
  id: string
  title: string
  revision: number
  updatedAt: string
  templateId: string | null
  baseVersionId: string | null
  versionId: string | null
}

export interface TeacherDraft extends TeacherDraftSummary {
  document: HomeworkDocument
  knowledgeSuggestions?: string[]
}

export interface BankRevision {
  revisionId: string
  revision: number
  question: AuthorQuestion
  chapter: string
  difficulty: number
  createdAt: string
}

export interface BankQuestion extends BankRevision {
  id: string
  archivedAt: string | null
}

export interface AssemblyGroup {
  kind: AuthorQuestionType | null
  knowledge: string[]
  match: 'any' | 'all'
  minDifficulty: number
  maxDifficulty: number
  count: number
  scoreUnits: number | null
  locked: string[]
}

export interface AssemblyInput {
  title: string
  seed: string | null
  groups: AssemblyGroup[]
}

export interface AssemblyPreview {
  seed: string
  algorithmVersion: number
  groups: BankRevision[][]
}

export const textFormats: Option[] = [
  { id: 'plain', text: '纯文本' },
  { id: 'markdown', text: 'Markdown / LaTeX' },
]

export const authorQuestionTypes: AuthorQuestionType[] = [
  'single_choice', 'multiple_choice', 'true_false', 'fill_blank', 'programming', 'programming_full',
]

export function newQuestion(type: AuthorQuestionType, id = crypto.randomUUID().replaceAll('-', '')): AuthorQuestion {
  const question: AuthorQuestion = { id, type, content: '', maxScoreUnits: 100, grading: {} }
  if (type === 'single_choice' || type === 'multiple_choice') {
    question.options = [{ id: 'a', text: '' }, { id: 'b', text: '' }]
    question.grading = type === 'single_choice' ? { answer: 'a' } : { answers: ['a'], mode: 'exact' }
  }
  if (type === 'true_false') question.grading = { answer: true }
  if (type === 'fill_blank' || type === 'programming') {
    question.blanks = [{ id: 'part1', label: '' }]
    question.grading.blanks = { part1: { accepted: [''], scoreUnits: 100 } }
    if (type === 'programming') question.code = 'print({{part1}})'
  }
  if (type === 'programming_full') {
    question.language = 'python'
    question.starterCode = ''
    question.grading.tests = [{ input: '', output: '', scoreUnits: 100 }]
  }
  return question
}
