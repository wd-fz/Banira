import { inject } from 'vue'
import type { Theme } from '../../../sdk/src/protocol'
import type { InjectionKey, Ref } from 'vue'
import type { RouteLocationNormalized, RouteLocationNormalizedLoaded } from 'vue-router'
import type { LearningWarnings } from './learningWarnings'
import type { AIUpdate, ProfileInput, Usage } from './aiAdmin'
import type { CommentEntry, ReportKind, ReportList, ReportPlan, ReportPreview, TeacherReport } from './ai'
import type { AccountOperation, AdminPage, AdminSettings, Authorization, UpdateInput } from './admin'
import type {
  ConversationDetail, ConversationInput, ConversationList, Generation, GenerationInput, GenerationList, LearningInput,
} from './ai'
import type { ExportsPage, ImportKind, ScheduleInput, SchedulePage, SpreadsheetExportInput, SpreadsheetPreview, SupplementPage } from './publications'
import type { PracticeResult, PracticeSet, ReviewPage, ReviewState } from './practice'
import type { LiveQuizState, LiveReceipt, QuizAction, QuizInput, QuizList, QuizReport } from './live'
import type {
  AssemblyInput, AssemblyPreview, AuthorQuestion, BankQuestion, BankRevision, HomeworkDocument, TeacherDraft, TeacherDraftSummary,
} from './homeworkEditor'
import type {
  Analytics, Answer, Answers, Appearance, Attempt, ClassDetail, ClassSummary, Grade, StudentHistory,
  ListPage, Publication, PublicationPreview, PublicationRules, Publications, StudentAssignments, StudentResult, Submissions,
  TeacherDashboard, TemplateDetail, Templates, Viewer,
} from './models'

export interface Pages {
  'admin-home': AdminPage
  'student-assignments': StudentAssignments
  'student-attempt': Attempt
  'student-grades': StudentHistory
  'student-result': StudentResult
  'student-review': ReviewPage
  'student-practice': PracticeSet
  'student-practice-result': PracticeResult
  'student-practice-history': ListPage<PracticeResult>
  'student-live': QuizList
  'student-live-room': LiveQuizState
  'student-learn': ConversationList
  'student-learn-session': ConversationDetail
  'teacher-live': QuizList
  'teacher-live-room': LiveQuizState
  'teacher-live-projection': LiveQuizState
  'teacher-home': TeacherDashboard
  'teacher-classes': ListPage<ClassSummary>
  'teacher-class': ClassDetail
  'teacher-templates': Templates
  'teacher-template': TemplateDetail
  'teacher-drafts': ListPage<TeacherDraftSummary>
  'teacher-editor': TeacherDraft
  'teacher-ai': GenerationList
  'teacher-ai-generation': Generation
  'teacher-bank': ListPage<BankQuestion>
  'teacher-bank-item': { item: BankQuestion; revisions: ListPage<BankRevision> }
  'teacher-publish': Publications
  'teacher-publication': Publication
  'teacher-schedule': SchedulePage
  'teacher-supplement': SupplementPage
  'teacher-submissions': Submissions
  'teacher-grade': Grade
  'teacher-discussion': { questions: import('./analytics').DiscussionQuestion[] }
  'teacher-analytics': Analytics
  'teacher-warnings': LearningWarnings
  'teacher-exports': ExportsPage
}

export type Resource<T> =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; data: T }

export interface PublicationInput extends PublicationRules {
  title: string
  versionId: string
  classIds: string[]
  deadlineLocal: string
}

interface ClassInput {
  name: string
  grade: string
}

export type UiAction =
  | { type: 'login'; username: string; password: string }
  | { type: 'logout' }
  | { type: 'profile:save'; displayName: string }
  | { type: 'profile:avatar'; file: File }
  | { type: 'profile:password'; currentPassword: string; newPassword: string }
  | { type: 'profile:appearance'; appearance: Appearance }
  | { type: 'page:reload'; path: string }
  | { type: 'result:refresh'; path: string }
  | { type: 'draft:save'; assignmentId: string }
  | { type: 'html:reload'; assignmentId: string }
  | { type: 'submit'; assignmentId: string; questionId?: string }
  | { type: 'draft:resolve'; assignmentId: string; choice: 'local' | 'server' }
  | { type: 'draft:choose-cache'; assignmentId: string; id: string | null }
  | ({ type: 'class:create' } & ClassInput)
  | ({ type: 'class:edit'; classId: string } & ClassInput)
  | { type: 'class:archive' | 'class:restore' | 'class:delete' | 'class:recover'; classId: string }
  | { type: 'student:create'; classId: string; username: string; displayName: string }
  | { type: 'student:batch'; classId: string; file: File }
  | { type: 'student:transfer'; classId: string; targetClassId: string; studentIds: string[] }
  | { type: 'student:remove'; classId: string; studentId: string }
  | { type: 'student:reset-password' | 'student:deactivate' | 'student:reactivate'; studentId: string }
  | { type: 'template:import'; templateId?: string; file: File; questionsFile?: File }
  | { type: 'editor:create'; document?: HomeworkDocument }
  | { type: 'editor:import'; file: File }
  | { type: 'editor:copy'; versionId: string; adoptedFrom?: string }
  | { type: 'editor:save' | 'editor:validate'; id: string; baseRevision: number; document: HomeworkDocument }
  | { type: 'editor:commit'; id: string; baseRevision: number; requestId: string }
  | { type: 'editor:archive'; id: string; baseRevision: number }
  | { type: 'grade:rejudge'; submissionId: string }
  | { type: 'schedule:create'; input: ScheduleInput }
  | { type: 'schedule:edit' | 'schedule:retry'; input: ScheduleInput; id: string; revision: number }
  | { type: 'schedule:cancel' | 'schedule:publish'; id: string; revision: number }
  | { type: 'supplement:preview'; id: string; studentIds: string[] }
  | { type: 'supplement:confirm'; id: string; studentIds: string[]; requestId: string }
  | { type: 'excel:preview'; kind: ImportKind; classId?: string; file: File }
  | { type: 'excel:school-status'; id?: string }
  | { type: 'excel:commit'; id: string; validRowsOnly: boolean }
  | { type: 'excel:export'; input: SpreadsheetExportInput }
  | { type: 'excel:download'; id: string; password: string }
  | ({ type: 'admin:create'; username: string; displayName: string } & Authorization)
  | ({ type: 'admin:account'; id: string; operation: AccountOperation } & Authorization)
  | ({ type: 'admin:settings'; settings: AdminSettings } & Authorization)
  | ({ type: 'admin:ai-save'; input: AIUpdate } & Authorization)
  | ({ type: 'admin:ai-test'; profile: ProfileInput; revision: number } & Authorization)
  | { type: 'admin:ai-usage'; previous: boolean }
  | { type: 'ai:report-list'; kind: ReportKind; page: number }
  | { type: 'ai:report-preview'; input: ReportPlan }
  | { type: 'ai:report-start'; input: ReportPlan & { consent: boolean; previewRevision: string } }
  | { type: 'ai:report-get' | 'ai:report-cancel'; id: string }
  | { type: 'ai:report-publish'; id: string; comments: CommentEntry[] }
  | { type: 'grade:comment'; submissionId: string; revision: number; comment: string }
  | ({ type: 'admin:backup'; retryId?: string } & Authorization)
  | { type: 'admin:update-poll'; path: string }
  | { type: 'admin:update-check'; requestId: string }
  | { type: 'admin:update-request'; input: UpdateInput }
  | ({ type: 'admin:update-cancel'; id: string; expectedRevision: number } & Authorization)
  | { type: 'review:mark'; id: string; state: ReviewState }
  | { type: 'practice:create'; topic?: string; count?: 1 | 5 | 10 | 20; reviewId?: string }
  | { type: 'practice:submit'; id: string; requestId: string; answers: Answers }
  | { type: 'page:refresh'; path: string }
  | { type: 'live:questions'; version?: string; q?: string; page?: number }
  | { type: 'live:create'; input: QuizInput }
  | { type: 'live:control'; id: string; action: QuizAction; revision: number; durationSeconds?: number }
  | { type: 'live:join'; id: string }
  | { type: 'live:report'; id: string }
  | { type: 'live:answer'; id: string; roundId: string; requestId: string; baseRevision: number; answer: Answer }
  | { type: 'ai:generate'; input: GenerationInput }
  | { type: 'ai:cancel-generation'; id: string }
  | { type: 'ai:accept'; id: string; questionIds: string[] }
  | { type: 'ai:conversation'; input: ConversationInput }
  | { type: 'ai:ask'; id: string; input: LearningInput }
  | { type: 'ai:cancel-message'; id: string; messageId: string }
  | { type: 'ai:delete-conversation'; id: string }
  | { type: 'ai:learning-settings'; allowed: boolean }
  | { type: 'bank:create'; question: AuthorQuestion; difficulty: number; chapter: string }
  | { type: 'bank:revise'; id: string; revision: number; question: AuthorQuestion; difficulty: number; chapter: string }
  | { type: 'bank:archive'; id: string }
  | { type: 'bank:tag'; ids: string[]; knowledge: string[] }
  | { type: 'bank:import-version'; versionId: string; questionIds: string[] }
  | { type: 'bank:add-to-draft'; draftId: string; baseRevision: number; revisionId: string }
  | { type: 'assembly:preview' | 'assembly:create'; input: AssemblyInput }
  | { type: 'storage:browse'; sourceId: string; path: string; cursor?: string }
  | { type: 'storage:import'; sourceId: string; fileId: string; templateId?: string }
  | ({ type: 'publish:preview' } & PublicationInput)
  | ({ type: 'publish:confirm'; expectedAudienceCount: number } & PublicationInput)
  | { type: 'publish:delete' | 'publish:restore'; assignmentId: string }
  | { type: 'publish:withdraw'; assignmentId: string }
  | { type: 'publish:stop'; assignmentId: string; hideUnstarted: boolean }
  | { type: 'publish:rename'; assignmentId: string; title: string }
  | { type: 'publish:deadline'; assignmentId: string; deadlineLocal: string }
  | { type: 'knowledge:save'; versionId: string; questions: Record<string, string[]> }
  | { type: 'grade:save'; submissionId: string; revision: number; grades: {
    questionId: string
    scoreUnits: number | null
    feedback: string
  }[] }

export interface FieldIssue {
  path: string
  message: string
}

export interface TemporaryCredential {
  username: string
  temporaryPassword: string
}

export type Outcome =
  | { ok: true; partial?: boolean; message?: string; publicationPreview?: PublicationPreview; credentials?: TemporaryCredential[]; draft?: TeacherDraft;
      templateId?: string; versionId?: string; bankItem?: BankQuestion; assembly?: AssemblyPreview; addedCount?: number;
      spreadsheet?: SpreadsheetPreview; draftId?: string; practiceSet?: PracticeSet; practiceResult?: PracticeResult;
      quizReport?: QuizReport; quizId?: string; liveQuestions?: ListPage<{ id: string; text: string; kind: string }>; liveReceipt?: LiveReceipt;
      aiUsage?: Usage; reports?: ReportList; reportPreview?: ReportPreview; report?: TeacherReport;
      generationId?: string; conversationId?: string; workbook?: Blob }
  | { ok: false; message: string; code?: string; issues?: FieldIssue[]; currentDraft?: TeacherDraft }

export interface UiController {
  studentSession?: ReturnType<typeof import('./studentSession').createStudentSession>
  mcp?: ReturnType<typeof import('./mcp').teacherMcp>
  operations?: boolean
  download?: (path: string) => Promise<string | undefined>
  viewer: Readonly<Ref<Viewer | null>>
  demo?: boolean
  /** Read destination data without changing the displayed page until the router confirms it. */
  preparePage?: (to: RouteLocationNormalized, signal: AbortSignal) => Promise<void>
  pages?: { [K in keyof Pages]?: (route: RouteLocationNormalizedLoaded) => Resource<Pages[K]> }
  execute?: (action: UiAction) => Promise<Outcome>
  setAnswer?: (assignmentId: string, questionId: string, answer: Answer) => void
  setFrame?: (assignmentId: string, frame: HTMLIFrameElement | null) => void
  setTheme?: (theme: Theme) => void
  requestSubmit?: Readonly<Ref<string | null>>
  clearSubmitRequest?: () => void
  /** Carry the current in-memory demo into the other UI document. */
  transferDemo?: () => void
}

export const uiControllerKey: InjectionKey<UiController> = Symbol('Banira UI controller')

export function useUiController() {
  const controller = inject(uiControllerKey)
  if (!controller) throw new Error('BaniraUi requires a UI controller')
  return controller
}
