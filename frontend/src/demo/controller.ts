import { computed, reactive, ref } from 'vue'
import type { RouteLocationNormalizedLoaded, Router } from 'vue-router'
import type { UpdateRequest } from '../app/admin'
import type { Pages, Resource, UiController } from '../app/controller'
import { deadlineTime, formatScore, hasAnswer } from '../app/format'
import type { AuthorQuestion, BankQuestion, BankRevision, HomeworkDocument, TeacherDraft } from '../app/homeworkEditor'
import type {
  Answers, Assignment, AssignmentStatus, DraftState, Grade, HomeworkVersion, ListPage,
  ClassSummary, Metric, Publication, PublicationRules, SchoolRole, Student, StudentResult, TemplateSummary, Viewer,
} from '../app/models'
import type { Plan, SupplementReceipt } from '../app/publications'
import type { PracticeResult, PracticeSet, Recommendation, ReviewItem, ReviewState } from '../app/practice'
import { demoDiscussion, demoFacts, demoWarnings, liteAnalytics } from './analytics'
import { demoLive } from './live'
import { buildReview, classInfo as sampleClasses, type DemoChecks, exampleAnswers, exampleChecks, runDemoTests, personas, questions, rosters as sampleRosters, sampleDescription, sampleExplanations, sampleGrades, sampleKnowledge, sampleTitle, score, studentId, studentView } from './fixtures'

interface DemoAssignment extends Partial<PublicationRules> {
  stoppedAt?: string
  withdrawnAt?: string
  hideUnstarted?: boolean
  first?: Record<string, { units: number; answer: Answers[string] }>
  id: string
  title: string
  classIds: string[]
  classLabel: string
  recipients: Record<string, Student[]>
  publishedAt: string
  deadlineAt: string | null
  answers: Answers
  draft: DraftState
  confirmed?: string[]
  checks?: DemoChecks
  review?: Grade
  supplements?: SupplementReceipt[]
}

interface DemoState {
  users: Record<SchoolRole, Viewer>
  role: SchoolRole
  classInfo: ClassSummary[]
  rosters: Record<string, Student[]>
  work: DemoAssignment[]
  trash?: DemoAssignment[]
  authorDrafts?: TeacherDraft[]
  questionBank?: BankQuestion[]
  plans?: Plan[]
  practiceSets?: PracticeSet[]
  practiceResults?: PracticeResult[]
  reviewStates?: Record<string, ReviewState>
  quizzes?: ReturnType<typeof demoLive>['quizzes']
}

const transferKey = 'banira.demo.interface-transfer'

function takeDemoState(): DemoState | undefined {
  try {
    const state = sessionStorage.getItem(transferKey)
    sessionStorage.removeItem(transferKey)
    return state ? JSON.parse(state) as DemoState : undefined
  } catch { /* The normal demo starts from its sample records. */ }
}

const home = { student: 'student-assignments', teacher: 'teacher-home' }
const ready = <T>(data: T): Resource<T> => ({ status: 'ready', data })
const missing = { status: 'error', message: '这份演示记录不存在。' } as const
const list = <T>(items: T[]): ListPage<T> => ({ items, page: 1, pageSize: Math.max(1, items.length), total: items.length })
const day = (offset: number) => new Date(Date.now() + offset * 86_400_000).toISOString()
const unfinished = (status: AssignmentStatus) => status === 'NOT_STARTED' || status === 'IN_PROGRESS'
const schoolTime = (local: string) => Date.parse(`${local}+08:00`)

function sampleAssignment(id: string, title: string, deadline: number, completed?: boolean, both = false): DemoAssignment {
  const classes = both ? sampleClasses : sampleClasses.slice(0, 1)
  return {
    id, title, classIds: classes.map(item => item.id), classLabel: classes.map(item => item.name).join(' · '),
    recipients: Object.fromEntries(classes.map(item => [item.id, sampleRosters[item.id]!])),
    publishedAt: day(Math.min(-1, deadline - 7)), deadlineAt: day(deadline), answers: {},
    draft: { status: 'idle' },
    review: completed === undefined ? undefined : buildReview(id, title, exampleAnswers, day(-3), exampleChecks, completed),
  }
}

function audience(groups: Record<string, Student[]>) {
  return [...new Map(Object.values(groups).flat().map(student => [student.id, student])).values()]
}

function delayed(item: DemoAssignment) {
  return item.solutionPolicy === 'deadline' && deadlineTime(item.deadlineAt) > Date.now()
}

function studentEntry(item: DemoAssignment, entry: Grade['answers'][number], submitted: boolean) {
  if (delayed(item) || (!submitted && item.solutionPolicy === 'submission')) {
    return { question: entry.question, answer: entry.answer, withheld: true }
  }
  return { ...studentView(entry, true), firstScoreUnits: item.first?.[entry.question.id]?.units }
}

function assignmentStatus(item: DemoAssignment): AssignmentStatus {
  if (item.review) return item.review.score.totalScoreUnits === null ? 'PENDING_REVIEW' : 'GRADED'
  if (item.stoppedAt || item.withdrawnAt || deadlineTime(item.deadlineAt) <= Date.now()) return 'EXPIRED'
  return Object.keys(item.answers).length ? 'IN_PROGRESS' : 'NOT_STARTED'
}

function publication(item: DemoAssignment): Publication {
  return {
    id: item.id, title: item.title, classLabel: item.classLabel, publishedAt: item.publishedAt, deadlineAt: item.deadlineAt,
    solutionPolicy: item.solutionPolicy ?? 'question', allowRetry: Boolean(item.allowRetry),
    stoppedAt: item.stoppedAt ?? null, withdrawnAt: item.withdrawnAt ?? null, hideUnstarted: Boolean(item.hideUnstarted),
    canWithdraw: !item.withdrawnAt && !item.stoppedAt && !item.review && !Object.keys(item.answers).length,
    audienceCount: audience(item.recipients).length, submittedCount: item.review ? 1 : 0,
    reviewCount: assignmentStatus(item) === 'PENDING_REVIEW' ? 1 : 0,
  }
}

function query(route: RouteLocationNormalizedLoaded, name: string) {
  const value = route.query[name]
  return typeof value === 'string' ? value : ''
}

export function createDemoController(router: Router, evaluatePrograms = runDemoTests) {
  const previous = takeDemoState()
  const users = reactive(previous?.users ?? { student: { ...personas.student }, teacher: { ...personas.teacher } })
  const role = ref<SchoolRole>(previous?.role ?? 'student')
  const viewer = ref(users[role.value])
  const administrator: Viewer = { id: 'demo-admin', role: 'admin', displayName: '演示管理员', username: 'demo-admin' }
  const classInfo = reactive(previous?.classInfo ?? structuredClone(sampleClasses))
  const rosters = reactive(previous?.rosters ?? structuredClone(sampleRosters))
  const activeClasses = computed(() => classInfo.filter(item => !item.archivedAt && !item.deletedAt))
  const classOptions = computed(() => activeClasses.value.map(item => ({ id: item.id, text: item.name })))
  const activeRoster = (ids: string[]) => Object.fromEntries(activeClasses.value
    .filter(group => ids.includes(group.id)).map(group => [group.id, (rosters[group.id] ?? []).filter(student => student.active)]))
  const live = demoLive(() => classOptions.value, previous?.quizzes)
  const trash = reactive<DemoAssignment[]>(previous?.trash ?? [])
  const work = reactive(previous?.work ?? [
    sampleAssignment('python-basics', sampleTitle, 4),
    sampleAssignment('python-practice', 'Python 巩固练习', 7),
    sampleAssignment('weekly-review', '程序设计 · 第一周复习', -1, false, true),
    sampleAssignment('algorithm-review', '算法表达 · 阶段测验', -5, true, true),
    sampleAssignment('previous-practice', '程序设计 · 课后练习', -8, undefined, true),
  ])
  const knowledge = reactive(structuredClone(sampleKnowledge))
  const authorDrafts = reactive<TeacherDraft[]>(previous?.authorDrafts ?? [])
  const questionBank = reactive<BankQuestion[]>(previous?.questionBank ?? [])
  const plans = reactive<Plan[]>(previous?.plans ?? [])
  const practiceSets = reactive<PracticeSet[]>(previous?.practiceSets ?? [])
  const practiceResults = reactive<PracticeResult[]>(previous?.practiceResults ?? [])
  const reviewStates = reactive<Record<string, ReviewState>>(previous?.reviewStates ?? {})
  const priorRevisions = reactive<Record<string, BankRevision[]>>({})
  function addDraft(document?: HomeworkDocument, baseVersionId: string | null = null) {
    const draft: TeacherDraft = {
      id: crypto.randomUUID(), revision: 0, updatedAt: day(0), templateId: null, baseVersionId, versionId: null,
      title: document?.title ?? '',
      document: document ? JSON.parse(JSON.stringify(document)) : { schemaVersion: 2, renderer: 'native', title: '', questions: [] },
    }
    authorDrafts.unshift(draft)
    return draft
  }
  const version = reactive<HomeworkVersion>({
    id: 'python-v1', version: 1, title: sampleTitle, createdAt: day(-21),
    renderer: 'native', questions, grading: sampleGrades, explanations: sampleExplanations, knowledge,
  })
  function sampleQuestion(questionId: string) {
    const question = questions.find(item => item.id === questionId && item.type !== 'short_answer' && item.type !== 'essay')
    return question && {
      ...question, explanation: sampleExplanations[question.id], grading: sampleGrades[question.id] ?? {},
      knowledgePoints: knowledge[question.id],
    } as AuthorQuestion
  }
  function addBankItem(question: AuthorQuestion, difficulty: number, chapter: string) {
    const item = {
      id: crypto.randomUUID(), revisionId: crypto.randomUUID(), revision: 1, createdAt: day(0),
      question: JSON.parse(JSON.stringify(question)) as AuthorQuestion, difficulty, chapter, archivedAt: null,
    }
    questionBank.unshift(item)
    return item
  }
  const suggestions = () => {
    const counts = new Map<string, number>()
    for (const list of Object.values(knowledge)) for (const name of list) counts.set(name, (counts.get(name) ?? 0) + 1)
    return [...counts].sort((a, b) => b[1] - a[1]).map(([name]) => name)
  }
  const template: TemplateSummary = { id: 'python', title: sampleTitle, renderer: 'native', versionCount: 1, updatedAt: version.createdAt }
  const versions = [{ id: version.id, text: `${sampleTitle} · 版本 1` }]
  function studentClass(item: DemoAssignment) {
    return classInfo.filter(group => item.recipients[group.id]?.some(student => student.id === studentId))
      .map(group => group.name).join(' · ')
  }
  function assignment(item: DemoAssignment): Assignment {
    return {
      id: item.id, title: item.title, description: sampleDescription, renderer: 'native',
      solutionPolicy: item.solutionPolicy, allowRetry: item.allowRetry, stoppedAt: item.stoppedAt,
      classLabel: studentClass(item), publishedAt: item.publishedAt, deadlineAt: item.deadlineAt, status: assignmentStatus(item),
      questionCount: questions.length, answeredCount: questions.filter(question => hasAnswer(question, item.answers[question.id])).length,
    }
  }
  const visibleWork = (item: DemoAssignment) => !item.withdrawnAt
    && (!item.hideUnstarted || Boolean(item.review) || Object.keys(item.answers).length > 0)
    && audience(item.recipients).some(student => student.id === studentId)
  const byId = (id: unknown) => work.find(item => item.id === id)
  const availableStudents = (item: DemoAssignment) => {
    const used = new Set(audience(item.recipients).map(student => student.id))
    return audience(activeRoster(item.classIds))
      .filter(student => student.active && !used.has(student.id))
  }
  const visibleById = (id: unknown) => work.find(item => item.id === id && visibleWork(item))
  // Count each publicly graded answer instance, including full marks and mastered mistakes.
  const gradedItems = (): ReviewItem[] => work.flatMap(item => {
    if (!item.review || !visibleWork(item) || delayed(item)) return []
    const submittedAt = item.review.submittedAt
    return item.review.answers.filter(entry => entry.scoreUnits != null)
      .map(entry => {
        const id = item.id + ':' + entry.question.id
        return { ...studentView(entry, true), id, assignmentId: item.id, assignmentTitle: item.title, submittedAt,
          scoreUnits: entry.scoreUnits ?? 0, state: reviewStates[id] ?? 'NEW', reviewCount: 0,
          knowledge: knowledge[entry.question.id] ?? [] }
      })
  })
  const reviewItems = (graded = gradedItems()) => graded.filter(item => item.scoreUnits < item.question.maxScoreUnits)
  function recommendations(graded: ReviewItem[]): Recommendation[] {
    const topics = new Map<string, Recommendation>()
    for (const item of graded) {
      if (item.question.type === 'short_answer' || item.question.type === 'essay') continue
      const unresolved = item.scoreUnits < item.question.maxScoreUnits && item.state !== 'MASTERED'
      for (const topic of new Set(item.knowledge)) {
        const entry = topics.get(topic) ?? { topic, sampleSize: 0, missed: 0 }
        entry.sampleSize += 1
        entry.missed += Number(unresolved)
        topics.set(topic, entry)
      }
    }
    return [...topics.values()].filter(entry => entry.missed > 0)
      .sort((a, b) => b.missed / (b.sampleSize + 2) - a.missed / (a.sampleSize + 2)
        || b.missed - a.missed || b.sampleSize - a.sampleSize || a.topic.localeCompare(b.topic)).slice(0, 20)
  }
  const reviewById = (id: unknown) => work.find(item => item.review?.id === id)
  const assignmentOptions = () => work.map(item => ({ id: item.id, text: item.title }))

  router.beforeEach(to => {
    if (to.name === 'login' || to.name === 'change-password') return { name: home.student, replace: true }
    if (to.name === 'admin-home' && to.query.tab !== 'updates') return { name: 'admin-home', query: { tab: 'updates' }, replace: true }
  })
  router.afterEach((to, _from, failure) => {
    if (failure) return
    if (to.meta.role === 'admin') {
      viewer.value = { ...administrator, appearance: users[role.value].appearance }
    } else if (to.meta.role) {
      role.value = to.meta.role
      viewer.value = users[role.value]
    }
  })

  function history() {
    const submitted = work.flatMap(item => item.review && visibleWork(item) ? [{
      id: item.id, title: item.title, classLabel: studentClass(item), submittedAt: item.review.submittedAt,
      status: item.review.score.totalScoreUnits === null ? 'PENDING_REVIEW' as const : 'GRADED' as const,
      ...item.review.score, ...(delayed(item) ? { scoresWithheld: true, totalScoreUnits: null, objectiveScoreUnits: null } : {}),
    }] : [])
    submitted.sort((left, right) => right.submittedAt.localeCompare(left.submittedAt))
    return submitted
  }

  function metrics(): Metric[] {
    const completed = history()
    const graded = completed.filter(item => item.totalScoreUnits !== null)
    return [
      { label: '已提交作业', value: String(completed.length) },
      { label: '已批改作业', value: String(graded.length) },
    ]
  }

  const pages: NonNullable<UiController['pages']> = {
    'admin-home': () => {
      const archived: UpdateRequest = { requestId: 'd'.repeat(32), revision: 5, state: 'SUCCEEDED', phase: 'SUCCEEDED',
        targetVersion: 'v0.3.0', notBefore: day(-10), expiresAt: day(-9), updatedAt: day(-10), errorCode: null }
      return ready({ tab: 'updates', data: {
        status: { schemaVersion: 1, currentVersion: 'v0.3.0', currentDigest: 'sha256:' + '4'.repeat(64),
          schemaRevision: 'fe51b93d2c40', mode: 'image', schoolTimeZone: 'Asia/Shanghai', agent: 'online',
          agentLastSeenAt: day(0), candidate: { version: 'v0.3.1', digest: 'sha256:' + '5'.repeat(64),
            schemaRevision: 'fe51b93d2c40', notes: '演示发行说明。更清楚地显示计划维护和最近一次验证。' },
          checkedAt: day(0), checkErrorCode: null, phase: 'SUCCEEDED', backupAt: day(-10), canRequest: false, activeRequest: null },
        history: list([archived]),
      } })
    },
    'student-live': () => ready(live.list(false)),
    'student-learn': () => ready({ enabled: false, allowed: false, items: list([]) }),
    'student-learn-session': () => ({ status: 'error', message: '前端演示未启用 AI 学习助手。' }),
    'teacher-ai': () => ready({ enabled: false, items: list([]) }),
    'teacher-ai-generation': () => ({ status: 'error', message: '前端演示未启用 AI 出题服务。' }),
    'teacher-exports': () => ready({ items: list([]), classes: [], assignments: [] }),
    'teacher-live': () => ready(live.list(true)),
    'student-live-room': route => {
      const state = live.room(route.params.id, false)
      return state ? ready(state) : missing
    },
    'teacher-live-room': route => {
      const state = live.room(route.params.id, true)
      return state ? ready(state) : missing
    },
    'teacher-live-projection': route => {
      const state = live.room(route.params.id, true, true)
      return state ? ready(state) : missing
    },
    'student-review': route => {
      const graded = gradedItems()
      const items = reviewItems(graded).sort((a, b) => b.submittedAt.localeCompare(a.submittedAt))
      return ready({
        items: list(items.filter(item => (!query(route, 'knowledge') || item.knowledge.includes(query(route, 'knowledge')))
          && (!query(route, 'kind') || item.question.type === query(route, 'kind'))
          && (!query(route, 'status') || item.state === query(route, 'status')))),
        recommendations: recommendations(graded),
      })
    },
    'student-practice': route => {
      const item = practiceSets.find(item => item.id === route.params.id)
      return item ? ready(item) : missing
    },
    'student-practice-history': () => ready(list(practiceResults)),
    'student-practice-result': route => {
      const item = practiceResults.find(item => item.id === route.params.id)
      return item ? ready(item) : missing
    },
    'student-assignments': route => {
      const rank = { IN_PROGRESS: 0, NOT_STARTED: 1, PENDING_JUDGE: 2, PENDING_REVIEW: 2, GRADED: 3, EXPIRED: 4 }
      const items = work.filter(visibleWork).map(assignment).sort((a, b) =>
        rank[a.status] - rank[b.status]
        || (unfinished(a.status) ? deadlineTime(a.deadlineAt) - deadlineTime(b.deadlineAt) : 0)
        || Date.parse(b.publishedAt) - Date.parse(a.publishedAt))
      const status = query(route, 'status')
      const term = query(route, 'q').trim().toLowerCase()
      const todo = items.filter(item => unfinished(item.status))
      return ready({
        assignments: list(items.filter(item => item.title.toLowerCase().includes(term)
          && (!status || (status === 'todo' ? unfinished(item.status) : item.status === status)))),
        counts: {
          todo: todo.length,
          pending: items.filter(item => item.status === 'PENDING_REVIEW').length,
          graded: items.filter(item => item.status === 'GRADED').length,
        },
        nextAssignment: todo[0],
      })
    },
    'student-attempt': route => {
      const item = visibleById(route.params.id)
      return item ? ready({
        assignment: assignment(item), questions, answers: item.answers,
        editable: unfinished(assignmentStatus(item)), draft: item.draft,
        confirmed: item.confirmed?.length ? buildReview(item.id, item.title, item.answers, day(0), item.checks).answers
          .filter(entry => item.confirmed!.includes(entry.question.id)).map(entry => studentEntry(item, entry, false)) : [],
        retries: Object.keys(item.first ?? {}).filter(id => !item.confirmed?.includes(id))
          .map(questionId => ({ questionId, pending: false, unavailable: false })),
      }) : missing
    },
    'student-grades': () => ready({ ...list(history()), metrics: metrics() }),
    'student-result': route => {
      const item = visibleById(route.params.id)
      return item?.review ? ready<StudentResult>({
        assignment: assignment(item), submittedAt: item.review.submittedAt, ...item.review.score,
        ...(delayed(item) ? { scoresWithheld: true, totalScoreUnits: null, objectiveScoreUnits: null } : {}),
        answers: item.review.answers.map(entry => studentEntry(item, entry, true)),
      }) : missing
    },
    'teacher-home': () => ready({
      counts: {
        classes: activeClasses.value.length, students: audience(activeRoster(Object.keys(rosters))).length, publications: work.length,
        review: work.filter(item => assignmentStatus(item) === 'PENDING_REVIEW').length,
      },
      recent: work.slice(0, 4).map(publication),
    }),
    'teacher-classes': route => ready(list(classInfo.filter(group => !!group.deletedAt === (query(route, 'deleted') === '1')))),
    'teacher-class': route => {
      const group = classInfo.find(item => item.id === route.params.id && !item.deletedAt)
      if (!group) return missing
      const term = query(route, 'q').trim().toLowerCase()
      return ready({
        classInfo: group,
        students: list((rosters[group.id] ?? []).filter(student =>
          [student.displayName, student.username].some(text => text.toLowerCase().includes(term)))),
        transferTargets: group.archivedAt ? [] : classOptions.value.filter(item => item.id !== group.id),
      })
    },
    'teacher-templates': () => ready({ templates: list([template]), sources: [] }),
    'teacher-template': route => route.params.id === template.id ? ready({ template, versions: [version], sources: [] }) : missing,
    'teacher-drafts': () => ready(list(authorDrafts)),
    'teacher-editor': route => {
      const draft = authorDrafts.find(item => item.id === route.params.id)
      return draft ? ready(draft) : missing
    },
    'teacher-bank': route => ready(list(questionBank.filter(item => {
      const status = query(route, 'status')
      return (status === 'all' || Boolean(item.archivedAt) === (status === 'archived'))
        && (!query(route, 'kind') || item.question.type === query(route, 'kind'))
        && (!query(route, 'difficulty') || item.difficulty === Number(query(route, 'difficulty')))
        && (!query(route, 'knowledge') || item.question.knowledgePoints?.includes(query(route, 'knowledge')))
        && item.chapter.includes(query(route, 'chapter')) && item.question.content.includes(query(route, 'q'))
    }))),
    'teacher-bank-item': route => {
      const item = questionBank.find(item => item.id === route.params.id)
      return item ? ready({ item, revisions: list([item, ...(priorRevisions[item.id] ?? [])]) }) : missing
    },
    'teacher-publish': route => ready({
      assignments: list((query(route, 'deleted') === '1' ? trash : work).map(publication)),
      versions, classes: classOptions.value, knowledgeSuggestions: suggestions(),
      versionQuestions: { [version.id]: questions.map(question => ({ id: question.id, type: question.type, content: question.content, knowledge: [...(knowledge[question.id] ?? [])] })) },
    }),
    'teacher-publication': route => {
      const item = byId(route.params.id)
      return item ? ready(publication(item)) : missing
    },
    'teacher-schedule': () => ready({ plans: list(plans.filter(plan => !plan.assignmentId || byId(plan.assignmentId))), classes: classOptions.value, versions }),
    'teacher-supplement': route => {
      const item = byId(route.params.id)
      return item ? ready({
        available: deadlineTime(item.deadlineAt) > Date.now(), students: list(availableStudents(item)),
        history: item.supplements ?? [],
      }) : missing
    },
    'teacher-submissions': route => {
      const assignmentId = query(route, 'assignment')
      const filter = query(route, 'status')
      const group = query(route, 'class')
      const term = query(route, 'q').trim().toLowerCase()
      const rows = work.filter(item => !assignmentId || item.id === assignmentId).flatMap(item =>
        (group ? item.recipients[group] ?? [] : audience(item.recipients)).map(student => {
          const demoStudent = student.id === studentId
          const review = demoStudent ? item.review : undefined
          return {
            confirmedCount: review ? questions.length : demoStudent ? item.confirmed?.length ?? 0 : 0, questionCount: questions.length,
            id: review?.id ?? null, studentName: demoStudent ? users.student.displayName : student.displayName,
            assignmentTitle: item.title, assignmentId: item.id, username: student.username, studentId: student.id,
            classLabel: classInfo.filter(c => item.recipients[c.id]?.some(s => s.id === student.id))
              .map(c => c.name).join(' · '),
            status: demoStudent ? assignmentStatus(item) : deadlineTime(item.deadlineAt) <= Date.now() ? 'EXPIRED' as const : 'NOT_STARTED' as const,
            submittedAt: review?.submittedAt ?? null, totalScoreUnits: review?.score.totalScoreUnits ?? null,
            maxScoreUnits: questions.reduce((sum, question) => sum + question.maxScoreUnits, 0),
          }
        }),
      ).filter(row => (!filter || row.status === filter)
        && [row.username, row.studentName].some(value => value.toLowerCase().includes(term)))
      return ready({ assignments: assignmentOptions(), classes: classOptions.value, rows: list(rows) })
    },
    'teacher-grade': route => {
      const work = reviewById(route.params.id)
      return work?.review ? ready({ ...work.review, studentName: users.student.displayName, classLabel: studentClass(work) }) : missing
    },
    'teacher-discussion': route => {
      const task = byId(route.params.id)
      if (!task) return missing
      const facts = demoFacts({ classes: classInfo, rosters, work, questions, knowledge, studentId })
      return ready(demoDiscussion(facts, task, {
        classId: query(route, 'class'), from: query(route, 'from'), to: query(route, 'to'),
      }))
    },
    'teacher-warnings': route => {
      const facts = demoFacts({ classes: classInfo, rosters, work, questions, knowledge, studentId })
      return ready(demoWarnings(facts, classInfo, {
        classId: query(route, 'class'), kind: query(route, 'kind'), from: query(route, 'from'), to: query(route, 'to'),
      }))
    },
    'teacher-analytics': route => {
      const facts = demoFacts({ classes: classInfo, rosters, work, questions, knowledge, studentId })
      const lite = liteAnalytics(facts, {
        assignment: query(route, 'mode') === 'student' ? '' : query(route, 'assignment'), student: query(route, 'mode') === 'student' ? query(route, 'student') : '',
        class: query(route, 'class'), from: query(route, 'from'), to: query(route, 'to'),
      })
      // The full interface computes everything from facts; the lite one reads the overview and figures.
      const students = facts.students.map(item => ({ id: item.id, text: item.id === studentId ? users.student.displayName : item.name }))
      return ready({ assignments: assignmentOptions(), classes: classOptions.value, students, ...lite, facts })
    },
  }

  const controller: UiController = {
    viewer,
    pages,
    demo: true,
    transferDemo() {
      try {
        sessionStorage.setItem(transferKey, JSON.stringify({ users, role: role.value, classInfo, rosters, work, trash, authorDrafts, questionBank, plans,
          practiceSets, practiceResults, reviewStates, quizzes: live.quizzes } satisfies DemoState))
      } catch { /* The browser may disallow session storage. */ }
    },
    setAnswer(id, questionId, answer) {
      const item = visibleById(id)
      if (!item || !unfinished(assignmentStatus(item)) || item.confirmed?.includes(questionId) || !questions.some(question => question.id === questionId)) return
      item.answers[questionId] = answer
      item.draft = { status: 'dirty' }
    },
    async execute(action) {
      switch (action.type) {
        case 'page:refresh': return { ok: true }
        case 'live:questions': case 'live:create':
        case 'live:control': case 'live:join': case 'live:answer': case 'live:report':
          return live.execute(action)
        case 'logout':
        case 'page:reload':
          return { ok: true }
        case 'profile:appearance':
          users[role.value].appearance = { ...action.appearance }
          if (viewer.value.role === 'admin') viewer.value = { ...administrator, appearance: users[role.value].appearance }
          return { ok: true, message: '已保存当前演示的外观。' }
        case 'review:mark':
          reviewStates[action.id] = action.state
          return { ok: true, message: '已更新演示状态。' }
        case 'practice:create': {
          const reviews = reviewItems()
          const mastered = new Set(reviews.filter(item => item.state === 'MASTERED').map(item => item.question.id))
          const recent = new Set(practiceSets[0]?.questions.map(item => item.id))
          const chosen = action.reviewId ? reviews.filter(item => item.id === action.reviewId).map(item => item.question)
            : questions.filter(item => !action.topic || knowledge[item.id]?.includes(action.topic))
              .map(item => ({ item, rank: Number(mastered.has(item.id)) * 2 + Number(recent.has(item.id)) + Math.random() }))
              .sort((a, b) => a.rank - b.rank).slice(0, action.count ?? 5).map(entry => entry.item)
          if (!chosen.length) return { ok: false, message: '没有符合条件的演示题目。' }
          const practiceSet = { id: crypto.randomUUID(), title: action.topic ? action.topic + ' · 演示练习' : '演示错题练习',
            createdAt: day(0), questionCount: chosen.length, questions: chosen }
          practiceSets.unshift(practiceSet)
          return { ok: true, practiceSet }
        }
        case 'practice:submit': {
          const item = practiceSets.find(item => item.id === action.id)
          if (!item) return { ok: false, message: '找不到演示练习。' }
          const prior = practiceResults.find(result => result.id === action.requestId)
          if (prior) return { ok: true, practiceResult: prior }
          const checks = await evaluatePrograms(action.answers, item.questions.map(question => question.id))
          if (!checks) return { ok: false, message: 'Python 运行环境加载失败，请稍后重试。' }
          const graded = buildReview(item.id, item.title, action.answers, day(0), checks).answers
            .filter(answer => item.questions.some(question => question.id === answer.question.id))
          const totals = score(graded)
          const practiceResult: PracticeResult = {
            id: action.requestId, setId: item.id, title: item.title, state: totals.totalScoreUnits == null ? 'PENDING_REVIEW' : 'GRADED',
            scoreUnits: totals.totalScoreUnits, maxScoreUnits: totals.maxScoreUnits, submittedAt: day(0),
            answers: graded.map(answer => studentView(answer, true)),
          }
          practiceResults.unshift(practiceResult)
          return { ok: true, practiceResult }
        }
        case 'editor:create':
          return { ok: true, draft: addDraft(action.document) }
        case 'editor:copy':
          if (action.versionId !== version.id) return { ok: false, message: '找不到这个作业版本。' }
          return { ok: true, draft: addDraft({
            schemaVersion: 2, renderer: 'native', title: version.title, description: sampleDescription,
            questions: questions.map(question => sampleQuestion(question.id)).filter(item => item !== undefined),
          }, version.id) }
        case 'editor:save':
        case 'editor:archive': {
          const index = authorDrafts.findIndex(item => item.id === action.id)
          const draft = authorDrafts[index]
          if (!draft) return { ok: false, message: '找不到这个草稿。' }
          if (draft.revision !== action.baseRevision) return { ok: false, code: 'DRAFT_CONFLICT', message: '草稿已有更新。', currentDraft: draft }
          if (action.type === 'editor:archive') {
            authorDrafts.splice(index, 1)
            return { ok: true, message: '演示草稿已归档。' }
          }
          const saved = { ...draft, title: action.document.title, revision: draft.revision + 1, updatedAt: day(0),
            document: JSON.parse(JSON.stringify(action.document)) }
          authorDrafts[index] = saved
          return { ok: true, draft: saved, message: '草稿已保存在本次演示。' }
        }
        case 'editor:validate':
          return action.document.title.trim() && action.document.questions.length
            && action.document.questions.every(question => question.content.trim() && question.maxScoreUnits > 0)
            ? { ok: true, message: '演示检查通过。正式版还会验证完整判分规则。' }
            : { ok: false, message: '请填写作业标题、题干和大于零的分值。' }
        case 'bank:create':
          if (!action.question.content.trim()) return { ok: false, message: '请填写题干。' }
          return { ok: true, bankItem: addBankItem(action.question, action.difficulty, action.chapter), message: '题目已收录到演示题库。' }
        case 'bank:import-version':
          if (action.versionId !== version.id) return { ok: false, message: '找不到演示版本。' }
          for (const id of action.questionIds) {
            const question = sampleQuestion(id)
            if (question) addBankItem(question, 3, '')
          }
          return { ok: true, message: '题目已收录到演示题库。' }
        case 'bank:add-to-draft': {
          const draft = authorDrafts.find(item => item.id === action.draftId)
          const question = questionBank.find(item => item.revisionId === action.revisionId && !item.archivedAt)
          if (!draft || !question || draft.revision !== action.baseRevision) return { ok: false, message: '请重新打开草稿。' }
          draft.document.questions.push({ ...JSON.parse(JSON.stringify(question.question)), id: crypto.randomUUID() })
          draft.revision += 1
          return { ok: true, draft }
        }
        case 'bank:revise':
        case 'bank:archive': {
          const item = questionBank.find(item => item.id === action.id)
          if (!item || item.archivedAt) return { ok: false, message: '该题目已归档。' }
          if (action.type === 'bank:archive') {
            item.archivedAt = day(0)
            return { ok: true, message: '题目已归档。' }
          }
          if (action.revision !== item.revision) return { ok: false, message: '请重新打开题目。' }
          priorRevisions[item.id] = [{ ...item }, ...(priorRevisions[item.id] ?? [])]
          Object.assign(item, { revision: item.revision + 1, revisionId: crypto.randomUUID(), createdAt: day(0),
            question: JSON.parse(JSON.stringify(action.question)), difficulty: action.difficulty, chapter: action.chapter })
          return { ok: true, message: '演示题目已保存。' }
        }
        case 'draft:save':
        case 'submit': {
          const item = visibleById(action.assignmentId)
          if (!item || !unfinished(assignmentStatus(item))) return { ok: false, message: '这份作业已经结束。' }
          if (action.type === 'draft:save') {
            item.draft = { status: 'saved', savedAt: day(0) }
            return { ok: true, message: '草稿已保存在本次演示。' }
          }
          const q = questions.find(question => question.id === action.questionId)
          if (action.questionId && (!q || item.confirmed?.includes(q.id) || !hasAnswer(q, item.answers[q.id]))) {
            return { ok: false, message: '请先完成尚未提交的题目。' }
          }
          const ids = q ? [q.id] : questions.map(question => question.id).filter(id => !item.confirmed?.includes(id))
          const submitted = JSON.parse(JSON.stringify(item.answers)) as Answers
          const checks = await evaluatePrograms(submitted, ids)
          if (ids.some(id => JSON.stringify(submitted[id]) !== JSON.stringify(item.answers[id]))) {
            return { ok: false, message: '判分期间答案已修改，请重新提交。' }
          }
          if (!checks) return { ok: false, message: 'Python 运行环境加载失败，请稍后重试。' }
          item.checks = { ...item.checks, ...checks }
          if (q) {
            if (item.allowRetry && !item.first?.[q.id]) {
              const points = buildReview(item.id, item.title, item.answers, day(0), item.checks).answers.find(entry => entry.question.id === q.id)?.scoreUnits
              if (points != null && points < q.maxScoreUnits) {
                item.first = { ...item.first, [q.id]: { units: points, answer: JSON.parse(JSON.stringify(item.answers[q.id])) } }
                item.draft = { status: 'saved', savedAt: day(0) }
                return { ok: true, partial: true }
              }
            }
            item.confirmed = [...(item.confirmed ?? []), q.id]
            item.draft = { status: 'saved', savedAt: day(0) }
            if (item.confirmed.length < questions.length) return { ok: true, partial: true }
          }
          item.review = buildReview(item.id, item.title, item.answers, day(0), item.checks)
          for (const entry of item.review.answers) entry.firstScoreUnits = item.first?.[entry.question.id]?.units
          return { ok: true }
        }
        case 'class:edit':
        case 'class:delete':
        case 'class:recover': {
          const group = classInfo.find(item => item.id === action.classId)
          if (!group || !!group.deletedAt !== (action.type === 'class:recover')) return { ok: false, message: '班级不存在。' }
          if (action.type === 'class:edit') {
            group.name = action.name
            group.grade = action.grade
            return { ok: true, message: '班级资料已保存。' }
          }
          if (action.type === 'class:delete') {
            if (plans.some(item => item.state === 'SCHEDULED' && item.classIds.includes(group.id))) {
              return { ok: false, message: '请先修改或取消涉及该班的定时发布计划。' }
            }
            if (live.quizzes.some(quiz => ['LOBBY', 'ACTIVE'].includes(quiz.state) && quiz.input.classIds.includes(group.id))) {
              return { ok: false, message: '请先结束或取消该班的课堂测验。' }
            }
          }
          group.deletedAt = action.type === 'class:delete' ? day(0) : null
          return { ok: true, message: group.deletedAt ? '班级已删除，可在已删除班级中恢复。' : '班级和原有名单已恢复。' }
        }
        case 'class:archive':
        case 'class:restore': {
          const group = classInfo.find(item => item.id === action.classId)
          if (!group) return { ok: false, message: '班级不存在。' }
          group.archivedAt = action.type === 'class:archive' ? day(0) : null
          return { ok: true, message: group.archivedAt ? '班级已归档。' : '班级已取消归档。' }
        }
        case 'student:reactivate':
        case 'student:deactivate': {
          const targets = Object.values(rosters).flat().filter(s => s.id === action.studentId && s.managed)
          if (!targets.length) return { ok: false, message: '找不到学生。' }
          for (const student of targets) {
            student.active = action.type === 'student:reactivate'
            student.canReactivate = !student.active
          }
          return { ok: true, message: action.type === 'student:reactivate' ? '学生账号已重新启用。' : '学生账号已停用。' }
        }
        case 'class:create': {
          const id = crypto.randomUUID()
          classInfo.push({ id, name: action.name, grade: action.grade, memberCount: 0 })
          rosters[id] = []
          return { ok: true, message: '班级已创建。' }
        }
        case 'student:transfer': {
          const source = activeClasses.value.find(group => group.id === action.classId)
          const destination = activeClasses.value.find(group => group.id === action.targetClassId)
          if (!source || !destination || source.id === destination.id) return { ok: false, message: '请选择其他使用中的班级。' }
          const pupils = rosters[source.id] ?? []
          const current = rosters[destination.id] ?? []
          const move = pupils.filter(student => action.studentIds.includes(student.id))
          if (!move.length || move.length !== action.studentIds.length) return { ok: false, message: '请刷新后重新选择学生。' }
          rosters[source.id] = pupils.filter(student => !action.studentIds.includes(student.id))
          rosters[destination.id] = audience({ current, move })
          source.memberCount = rosters[source.id]!.length
          destination.memberCount = rosters[destination.id]!.length
          return { ok: true, message: `已将 ${move.length} 名学生调至${destination.name}。` }
        }
        case 'student:create':
        case 'student:remove': {
          const group = classInfo.find(item => item.id === action.classId)
          const members = rosters[action.classId]
          if (!group || !members) return { ok: false, message: '班级不存在。' }
          if (action.type === 'student:create') {
            if (audience(rosters).some(item => item.username === action.username)) return { ok: false, message: '账号已存在。' }
            members.push({ id: crypto.randomUUID(), username: action.username, displayName: action.displayName, active: true, managed: true, canReactivate: false })
          } else {
            const index = members.findIndex(item => item.id === action.studentId)
            if (index >= 0) members.splice(index, 1)
          }
          group.memberCount = members.length
          return { ok: true }
        }
        case 'publish:preview':
        case 'publish:confirm': {
          const recipients = activeRoster(action.classIds)
          const count = audience(recipients).length
          const deadline = action.deadlineLocal ? schoolTime(action.deadlineLocal) : Infinity
          if (action.versionId !== version.id || !count || !(deadline > Date.now())) {
            return { ok: false, message: '请选择样例作业、班级和未来的截止时间。' }
          }
          if (action.solutionPolicy === 'deadline' && deadline === Infinity) return { ok: false, message: '必须填写截止时间。' }
          if (action.type === 'publish:preview') return { ok: true, publicationPreview: {
            title: action.title || sampleTitle, versionTitle: sampleTitle, versionNumber: 1,
            classNames: classOptions.value.filter(group => action.classIds.includes(group.id)).map(group => group.text),
            solutionPolicy: action.solutionPolicy, allowRetry: action.allowRetry, audienceCount: count,
            deadlineAt: deadline === Infinity ? null : new Date(deadline).toISOString(),
            questionCount: questions.length, maxScoreUnits: questions.reduce((sum, q) => sum + q.maxScoreUnits, 0),
          } }
          if (count !== action.expectedAudienceCount) return { ok: false, message: '请重新确认发布人数。' }
          work.unshift({
            id: crypto.randomUUID(), title: action.title || sampleTitle, solutionPolicy: action.solutionPolicy, allowRetry: action.allowRetry,
            classIds: [...action.classIds], recipients,
            classLabel: classOptions.value.filter(item => action.classIds.includes(item.id)).map(item => item.text).join(' · '),
            publishedAt: day(0), deadlineAt: deadline === Infinity ? null : new Date(deadline).toISOString(), answers: {}, draft: { status: 'idle' },
          })
          return { ok: true, message: '已发布演示作业。' }
        }
        case 'publish:delete':
        case 'publish:restore': {
          const deleting = action.type === 'publish:delete'
          const from = deleting ? work : trash
          const to = deleting ? trash : work
          const index = from.findIndex(item => item.id === action.assignmentId)
          if (index < 0) return { ok: false, message: '当前作业不可操作。' }
          to.unshift(...from.splice(index, 1))
          return { ok: true, message: deleting ? '作业已移到回收站。' : '作业已恢复。' }
        }
        case 'publish:stop':
        case 'publish:withdraw':
        case 'publish:rename': {
          const item = byId(action.assignmentId)
          if (!item || item.withdrawnAt) return { ok: false, message: '当前作业不可操作。' }
          if (action.type === 'publish:rename') item.title = action.title
          else if (action.type === 'publish:withdraw') {
            if (!publication(item).canWithdraw) return { ok: false, message: '作业已有学生作答。' }
            item.withdrawnAt = day(0)
          } else {
            item.hideUnstarted = action.hideUnstarted
            item.stoppedAt = day(0)
            if (!item.review && (item.confirmed?.length || item.first)) {
              const submitted = Object.fromEntries(Object.entries(item.first ?? {}).map(([id, value]) => [id, value.answer]))
              for (const id of item.confirmed ?? []) submitted[id] = item.answers[id]!
              item.review = buildReview(item.id, item.title, submitted, day(0), item.checks)
            }
          }
          return { ok: true, message: '演示作业已更新。' }
        }
        case 'publish:deadline': {
          const item = byId(action.assignmentId)
          const deadline = action.deadlineLocal ? schoolTime(action.deadlineLocal) : Infinity
          if (item?.solutionPolicy === 'deadline' && (deadline === Infinity || !delayed(item))) return { ok: false, message: '不能取消或重新开放截止后公布答案的作业。' }
          if (!item || !(deadline > Date.now()) || (item.deadlineAt && deadline < deadlineTime(item.deadlineAt))) return { ok: false, message: '请选择更晚的截止时间。' }
          item.deadlineAt = deadline === Infinity ? null : new Date(deadline).toISOString()
          return { ok: true, message: '已更新演示作业的截止时间。' }
        }
        case 'schedule:create':
        case 'schedule:edit':
        case 'schedule:retry': {
          const input = action.input
          const release = schoolTime(input.releaseAt)
          const deadline = input.deadlineAt ? schoolTime(input.deadlineAt) : Infinity
          if (!(release > Date.now() && deadline > release) || input.versionId !== version.id || !input.classIds.length) {
            return { ok: false, message: '请检查作业版本、班级与时间。' }
          }
          const changed = action.type === 'schedule:create' ? undefined : plans.find(item => item.id === action.id && item.revision === action.revision)
          if (action.type !== 'schedule:create' && !changed) return { ok: false, message: '发布计划已变化。' }
          const record: Plan = {
            ...input, title: input.title || sampleTitle, id: changed?.id ?? crypto.randomUUID(),
            releaseAt: new Date(release).toISOString(), deadlineAt: deadline === Infinity ? null : new Date(deadline).toISOString(),
            revision: changed ? changed.revision + 1 : 0, state: 'SCHEDULED', assignmentId: null, errorCode: null, publishedAt: null,
          }
          if (changed) Object.assign(changed, record)
          else plans.unshift(record)
          return { ok: true, message: '已保存演示计划。' }
        }
        case 'schedule:cancel':
        case 'schedule:publish': {
          const record = plans.find(item => item.id === action.id && item.revision === action.revision && item.state === 'SCHEDULED')
          if (!record) return { ok: false, message: '发布计划已变化。' }
          record.revision += 1
          if (action.type === 'schedule:cancel') {
            record.state = 'CANCELLED'
            return { ok: true, message: '已取消计划。' }
          }
          const recipients = activeRoster(record.classIds)
          if (!audience(recipients).length || deadlineTime(record.deadlineAt) <= Date.now()) {
            record.state = 'FAILED'
            record.errorCode = 'NO_RECIPIENTS'
            return { ok: true, message: '演示计划未能发布。' }
          }
          record.assignmentId = crypto.randomUUID()
          record.publishedAt = day(0)
          record.state = 'PUBLISHED'
          work.unshift({
            solutionPolicy: record.solutionPolicy, allowRetry: record.allowRetry,
            id: record.assignmentId, title: record.title, classIds: record.classIds, recipients,
            classLabel: classOptions.value.filter(item => record.classIds.includes(item.id)).map(item => item.text).join(' · '),
            publishedAt: record.publishedAt, deadlineAt: record.deadlineAt, answers: {}, draft: { status: 'idle' },
          })
          return { ok: true, message: '已发布演示作业。' }
        }
        case 'supplement:preview':
        case 'supplement:confirm': {
          const item = byId(action.id)
          if (!item || deadlineTime(item.deadlineAt) <= Date.now()) return { ok: false, message: '作业已关闭。' }
          const added = availableStudents(item).filter(student => action.studentIds.includes(student.id))
          if (action.type === 'supplement:preview') return { ok: true, addedCount: added.length }
          if (item.supplements?.some(entry => entry.id === action.requestId)) return { ok: true, addedCount: 0 }
          const previousCount = audience(item.recipients).length
          for (const id of item.classIds) {
            const newMembers = added.filter(student => rosters[id]?.some(member => member.id === student.id))
            item.recipients[id] = [...(item.recipients[id] ?? []), ...newMembers]
          }
          item.supplements ??= []
          item.supplements.unshift({ id: action.requestId, createdAt: day(0), addedCount: added.length, previousCount })
          return { ok: true, addedCount: added.length }
        }
        case 'knowledge:save': {
          if (action.versionId !== version.id) return { ok: false, message: '找不到这个作业版本。' }
          for (const [key, names] of Object.entries(action.questions)) if (key in knowledge) knowledge[key] = [...names]
          return { ok: true, message: '知识点已保存。' }
        }
        case 'grade:save': {
          const item = reviewById(action.submissionId)
          if (!item?.review || item.review.revision !== action.revision) return { ok: false, message: '请先重新打开此答卷。' }
          const answers = item.review.answers.map(answer => {
            const grade = action.grades.find(entry => entry.questionId === answer.question.id)
            if (!answer.editable || !grade || (answer.scoreUnits === grade.scoreUnits && (answer.feedback ?? '') === grade.feedback)) return answer
            return { ...answer, scoreUnits: grade.scoreUnits, feedback: grade.feedback, manuallyGraded: true }
          })
          item.review = { ...item.review, answers, score: score(answers), revision: item.review.revision + 1 }
          return { ok: true, message: '评分已保存。' }
        }
        default:
          return { ok: false, message: '前端演示使用内置作业与名单。请使用发布、作答或批改体验。' }
      }
    },
  }

  return { controller, role, choose: (nextRole: SchoolRole) => router.push({ name: home[nextRole] }) }
}
