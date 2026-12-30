import type { UiEngine } from '../../../sdk/src/protocol'
import type { AnalyticsFacts } from './analytics'

export type { UiEngine }
export type SchoolRole = 'student' | 'teacher'
export type Role = SchoolRole | 'admin'
export const roleHome = { student: 'student-assignments', teacher: 'teacher-home', admin: 'admin-home' } as const
export const roleLabel = { student: '学生', teacher: '教师', admin: '管理员' } as const
export type Renderer = 'native' | 'html'
export type SubmissionStatus = 'PENDING_JUDGE' | 'PENDING_REVIEW' | 'GRADED'
export type AssignmentStatus = 'NOT_STARTED' | 'IN_PROGRESS' | SubmissionStatus | 'EXPIRED'
export type ColorMode = 'system' | 'light' | 'dark'
export type Accent = 'violet' | 'teal' | 'blue' | `#${string}`
export type ColorStyle = 'tonalSpot' | 'neutral' | 'vibrant' | 'expressive' | 'rainbow' | 'fruitSalad' | 'monochrome' | 'fidelity' | 'content'
export type ContentFormat = 'plain' | 'markdown'

export interface Appearance {
  uiEngine: UiEngine
  colorMode: ColorMode
  accent: Accent
  colorStyle: ColorStyle
  colorSpec: '2021' | '2025'
  contrast: number
  pureBlack: boolean
  miuixMonet: boolean
  fontScale: number
  animations: boolean
}

export interface StudentSession {
  key: string
  remainingMs: number
}

export interface Viewer {
  studentSession?: StudentSession | null
  id: string
  role: Role
  displayName: string
  username: string
  avatarUrl?: string
  appearance?: Appearance
  mustChangePassword?: boolean
  schoolTimeZone?: string
  personalDraftsAllowed?: boolean
}

export interface ListPage<T> {
  items: T[]
  page: number
  pageSize: number
  total: number
}

export interface Option {
  id: string
  text: string
  textFormat?: ContentFormat
}

interface QuestionBase {
  id: string
  content: string
  contentFormat?: ContentFormat
  maxScoreUnits: number
}

export interface Blank { id: string; label?: string }
export interface Sample { input: string; output: string }

export type Question = QuestionBase & (
  | { type: 'single_choice' | 'multiple_choice'; options: Option[] }
  | { type: 'fill_blank'; blanks: Blank[] }
  /** A Python program to complete: each blank is written {{blank id}} in `code`. */
  | { type: 'programming'; code: string; blanks: Blank[]; samples?: Sample[]; ignoreInputPrompts?: boolean }
  | { type: 'programming_full'; language: 'python'; starterCode: string; samples?: Sample[]; ignoreInputPrompts?: boolean }
  /** short_answer and essay remain only in versions imported before they were removed. */
  | { type: 'true_false' | 'short_answer' | 'essay' }
)

export type Answer = string | string[] | boolean | Record<string, string> | null
export type Answers = Record<string, Answer>

export type SolutionPolicy = 'question' | 'submission' | 'deadline'
export interface PublicationRules {
  solutionPolicy: SolutionPolicy
  allowRetry: boolean
}

export interface Assignment extends Partial<PublicationRules> {
  stoppedAt?: string | null
  publishedAt: string
  id: string
  versionId?: string
  title: string
  description?: string
  descriptionFormat?: ContentFormat
  classLabel?: string
  renderer: Renderer
  status: AssignmentStatus
  deadlineAt: string | null
  questionCount: number
  answeredCount?: number
  maxScoreUnits?: number
}

export interface StudentAssignments {
  assignments: ListPage<Assignment>
  counts: { todo: number; pending: number; graded: number }
  nextAssignment?: Assignment
  dueReviewCount?: number
}

export interface HtmlResource {
  url?: string
  status: 'loading' | 'ready' | 'error' | 'unavailable'
  message?: string
}

export type DraftState =
  | { status: 'idle' | 'dirty' | 'saving' }
  | { status: 'saved'; savedAt?: string }
  | { status: 'error'; message: string }
  | { status: 'conflict'; message: string; remoteAnswers: Answers }
  | { status: 'local-conflict'; choices: { id: string; editedAt: number; answers: Answers; submitted: boolean }[] }

export interface Attempt {
  assignment: Assignment
  questions: Question[]
  answers: Answers
  editable: boolean
  draft: DraftState
  confirmed?: AnswerReview[]
  retries?: { questionId: string; pending: boolean; unavailable: boolean; hint?: string }[]
  submissionRetry?: boolean
  retryQuestion?: string
  html?: HtmlResource
}

export interface Score {
  objectiveScoreUnits: number | null
  scoresWithheld?: boolean
  objectiveMaxUnits: number
  totalScoreUnits: number | null
  maxScoreUnits: number
}

export type Verdict = 'AC' | 'WA' | 'CE' | 'RE' | 'TLE' | 'OLE' | 'SKIPPED'

export interface AnswerReview {
  withheld?: boolean
  firstScoreUnits?: number | null
  blankMatches?: Record<string, boolean>
  verdicts?: Verdict[]
  judgeOnHandIn?: boolean
  question: Question
  answer: Answer
  scoreUnits?: number | null
  feedback?: string
  /** Programming, after submission: how many of the hidden tests passed. */
  tests?: { passed: number; total: number }
  /** After submission: the standard answer, shaped like a student's answer. */
  solution?: Answer
  /** After submission: the teacher's explanation, if the homework has one. */
  explanation?: string
  explanationFormat?: ContentFormat
}

/** How a programming answer was scored, for the teacher. */
export interface ProgramCheck {
  autoScoreUnits?: number
  blanks?: Record<string, boolean>
  tests: { passed: boolean; status: 'ok' | 'error' | 'timeout' | 'output_limit' | 'skipped'; verdict?: Verdict; stdout?: string; stderr?: string; truncated?: boolean }[]
  unavailable?: boolean
  adoptedBlanks?: string[]
}
export interface ProgramTest { input: string; output: string; scoreUnits: number }

export interface StudentResult extends Score {
  teacherComment?: string
  assignment: Assignment
  submittedAt: string
  answers: AnswerReview[]
}

export interface HistoryRow extends Score {
  id: string
  title: string
  classLabel?: string
  submittedAt: string
  status: SubmissionStatus
}

export interface StudentHistory extends ListPage<HistoryRow> {
  metrics: Metric[]
}

export interface ClassSummary {
  id: string
  name: string
  grade?: string | null
  memberCount: number
  archivedAt?: string | null
  deletedAt?: string | null
}

export interface Student {
  id: string
  username: string
  displayName: string
  active: boolean
  managed: boolean
  canReactivate: boolean
}

export interface ClassDetail {
  classInfo: ClassSummary
  students: ListPage<Student>
  transferTargets: Option[]
}

export interface TemplateSummary {
  id: string
  title: string
  renderer: Renderer
  versionCount: number
  updatedAt: string
}

export interface HomeworkVersion {
  id: string
  version: number
  title: string
  description?: string
  descriptionFormat?: ContentFormat
  renderer: Renderer
  createdAt: string
  questions: Question[]
  grading?: Record<string, unknown>
  /** Teacher-only: each question's explanation, shown after the question is submitted. */
  explanations?: Record<string, string>
  explanationFormats?: Record<string, ContentFormat>
  /** Teacher-only: each question's knowledge points. */
  knowledge?: Record<string, string[] | null>
  html?: HtmlResource
}

export interface StorageSource {
  id: string
  name: string
}

export interface SourceFiles {
  sourceId: string
  path: string
  files: { id: string; name: string; directory: boolean }[]
  nextCursor?: string | null
}

export interface Templates {
  templates: ListPage<TemplateSummary>
  sources: StorageSource[]
  sourceFiles?: SourceFiles
}

export interface TemplateDetail {
  template: TemplateSummary
  versions: HomeworkVersion[]
  sources: StorageSource[]
  sourceFiles?: SourceFiles
}

export interface PublicationPreview extends PublicationRules {
  title: string
  versionTitle: string
  versionNumber: number
  classNames: string[]
  audienceCount: number
  questionCount: number
  maxScoreUnits: number
  deadlineAt: string | null
}

export interface Publication extends PublicationRules {
  canWithdraw: boolean
  stoppedAt: string | null
  withdrawnAt: string | null
  hideUnstarted: boolean
  id: string
  title: string
  publishedAt: string
  deadlineAt: string | null
  classLabel: string
  audienceCount: number
  submittedCount: number
  reviewCount: number
}

export interface VersionQuestion {
  id: string
  type: Question['type']
  content: string
  knowledge: string[]
}

export interface Publications {
  assignments: ListPage<Publication>
  versions: Option[]
  classes: Option[]
  /** Each version's questions, for tagging knowledge points before publishing. */
  versionQuestions?: Record<string, VersionQuestion[]>
  /** Knowledge points this teacher already uses, most frequent first. */
  knowledgeSuggestions?: string[]
}

export interface TeacherDashboard {
  counts: { classes: number; students: number; publications: number; review: number }
  recent: Publication[]
}

interface StudentIdentity {
  studentId: string
  username: string
  classLabel: string
}

export interface SubmissionRow extends StudentIdentity {
  assignmentId: string
  id: string | null
  assignmentTitle: string
  confirmedCount: number
  questionCount: number
  studentName: string
  status: AssignmentStatus
  submittedAt: string | null
  totalScoreUnits: number | null
  maxScoreUnits: number
}

export interface Submissions {
  classes: Option[]
  assignments: Option[]
  rows: ListPage<SubmissionRow>
}

export interface GradeReview extends Omit<AnswerReview, 'tests'> {
  editable: boolean
  manuallyGraded?: boolean
  accepted?: Record<string, string[]>
  detail?: ProgramCheck | null
  tests?: ProgramTest[]
}

export interface Grade extends StudentIdentity {
  teacherComment?: string
  draftVersionId: string | null
  previousId: string | null
  nextId: string | null
  id: string
  assignmentId: string
  assignmentTitle: string
  studentName: string
  submittedAt: string
  revision: number
  score: Score
  answers: GradeReview[]
}

export interface Metric {
  label: string
  value: string | null
  description?: string
}

export interface AnalyticsPoint {
  label: string
  value: number | null
}

export interface OverviewStudent {
  id: string
  name: string
  assigned: number
  submitted: number
  pending: number
  /** Mean percentage over graded submissions, or null before any are graded. */
  average: number | null
}

export interface AnalyticsOverview {
  classes: { id: string; name: string; average: number | null; students: OverviewStudent[] }[]
  assignments: { id: string; title: string; deadlineAt: string | null; audience: number; submitted: number; pending: number; average: number | null }[]
}

export interface Analytics {
  /** Only on the landing page: everything at a glance, nothing to choose first. */
  overview?: AnalyticsOverview
  assignments: Option[]
  classes: Option[]
  students: Option[]
  metrics: Metric[]
  breakdown?: Metric[]
  chart?: { title: string; unit: '%' | '分'; points: AnalyticsPoint[] }
  exportUrl?: string
  /** Grade CSV of one assignment, with `{id}` to fill in. */
  exportPath?: string
  /** Compact rows every dashboard view and the exported report are computed from (see app/analytics.ts). */
  facts?: AnalyticsFacts
}
