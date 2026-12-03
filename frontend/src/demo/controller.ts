import { computed, reactive, ref } from 'vue'
import type { RouteLocationNormalizedLoaded, Router } from 'vue-router'
import type { Pages, Resource, UiController } from '../app/controller'
import { formatScore, hasAnswer } from '../app/format'
import type {
  Answers, Assignment, AssignmentStatus, DraftState, Grade, HomeworkVersion, ListPage,
  ClassSummary, Metric, Publication, Role, Student, StudentResult, TemplateSummary, Viewer,
} from '../app/models'
import { buildReview, classInfo as sampleClasses, exampleAnswers, personas, questions, rosters as sampleRosters, sampleDescription, sampleExplanations, sampleGrades, sampleTitle, score, studentId, studentView } from './fixtures'

interface DemoAssignment {
  id: string
  title: string
  classIds: string[]
  classLabel: string
  recipients: Record<string, Student[]>
  publishedAt: string
  deadlineAt: string
  answers: Answers
  draft: DraftState
  review?: Grade
}

interface DemoState {
  users: Record<Role, Viewer>
  role: Role
  classInfo: ClassSummary[]
  rosters: Record<string, Student[]>
  work: DemoAssignment[]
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

function sampleAssignment(id: string, title: string, deadline: number, completed?: boolean): DemoAssignment {
  return {
    id, title, classIds: ['class-1'], classLabel: sampleClasses[0]!.name, recipients: { 'class-1': sampleRosters['class-1']! },
    publishedAt: day(-9), deadlineAt: day(deadline), answers: {},
    draft: { status: 'idle' },
    review: completed === undefined ? undefined : buildReview(id, title, exampleAnswers, day(-3), completed),
  }
}

function audience(groups: Record<string, Student[]>) {
  return [...new Map(Object.values(groups).flat().map(student => [student.id, student])).values()]
}

function assignmentStatus(item: DemoAssignment): AssignmentStatus {
  if (item.review) return item.review.score.totalScoreUnits === null ? 'PENDING_REVIEW' : 'GRADED'
  if (Date.parse(item.deadlineAt) <= Date.now()) return 'EXPIRED'
  return Object.keys(item.answers).length ? 'IN_PROGRESS' : 'NOT_STARTED'
}

function assignment(item: DemoAssignment): Assignment {
  return {
    id: item.id, title: item.title, description: sampleDescription, renderer: 'native',
    classLabel: item.classLabel, deadlineAt: item.deadlineAt, status: assignmentStatus(item),
    questionCount: questions.length, answeredCount: questions.filter(question => hasAnswer(question, item.answers[question.id])).length,
  }
}

function publication(item: DemoAssignment): Publication {
  return {
    id: item.id, title: item.title, classLabel: item.classLabel, publishedAt: item.publishedAt, deadlineAt: item.deadlineAt,
    audienceCount: audience(item.recipients).length, submittedCount: item.review ? 1 : 0,
    reviewCount: assignmentStatus(item) === 'PENDING_REVIEW' ? 1 : 0,
  }
}

function query(route: RouteLocationNormalizedLoaded, name: string) {
  const value = route.query[name]
  return typeof value === 'string' ? value : ''
}

export function createDemoController(router: Router) {
  const previous = takeDemoState()
  const users = reactive(previous?.users ?? { student: { ...personas.student }, teacher: { ...personas.teacher } })
  const role = ref<Role>(previous?.role ?? 'student')
  const viewer = ref(users[role.value])
  const classInfo = reactive(previous?.classInfo ?? structuredClone(sampleClasses))
  const rosters = reactive(previous?.rosters ?? structuredClone(sampleRosters))
  const classOptions = computed(() => classInfo.map(item => ({ id: item.id, text: item.name })))
  const work = reactive(previous?.work ?? [
    sampleAssignment('python-basics', sampleTitle, 4),
    sampleAssignment('python-practice', 'Python 巩固练习', 7),
    sampleAssignment('weekly-review', '程序设计 · 第一周复习', -1, false),
    sampleAssignment('algorithm-review', '算法表达 · 阶段测验', -5, true),
    sampleAssignment('previous-practice', '程序设计 · 课后练习', -8),
  ])
  const version: HomeworkVersion = {
    id: 'python-v1', version: 1, title: sampleTitle, createdAt: day(-14),
    renderer: 'native', questions, grading: sampleGrades, explanations: sampleExplanations,
  }
  const template: TemplateSummary = { id: 'python', title: sampleTitle, renderer: 'native', versionCount: 1, updatedAt: version.createdAt }
  const versions = [{ id: version.id, text: `${sampleTitle} · 版本 1` }]
  const visibleWork = (item: DemoAssignment) => audience(item.recipients).some(student => student.id === studentId)
  const byId = (id: unknown) => work.find(item => item.id === id)
  const visibleById = (id: unknown) => work.find(item => item.id === id && visibleWork(item))
  const reviewById = (id: unknown) => work.find(item => item.review?.id === id)
  const assignmentOptions = () => work.map(item => ({ id: item.id, text: item.title }))
  const studentOption = () => ({ id: studentId, text: users.student.displayName })

  router.beforeEach(to => {
    if (to.name === 'login' || to.name === 'change-password') return { name: home.student, replace: true }
  })
  router.afterEach((to, _from, failure) => {
    if (failure || !to.meta.role) return
    role.value = to.meta.role
    viewer.value = users[role.value]
  })

  function history() {
    const submitted = work.flatMap(item => item.review && visibleWork(item) ? [{
      id: item.id, title: item.title, classLabel: item.classLabel, submittedAt: item.review.submittedAt,
      status: item.review.score.totalScoreUnits === null ? 'PENDING_REVIEW' as const : 'GRADED' as const,
      ...item.review.score,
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
    'student-assignments': route => {
      const items = work.filter(visibleWork).map(assignment)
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
      }) : missing
    },
    'student-grades': () => ready({ ...list(history()), metrics: metrics() }),
    'student-result': route => {
      const item = visibleById(route.params.id)
      return item?.review ? ready<StudentResult>({
        assignment: assignment(item), submittedAt: item.review.submittedAt, ...item.review.score, answers: item.review.answers.map(entry => studentView(entry, Date.parse(item.deadlineAt) <= Date.now())),
      }) : missing
    },
    'teacher-home': () => ready({
      counts: {
        classes: classInfo.length, students: audience(rosters).length, publications: work.length,
        review: work.filter(item => assignmentStatus(item) === 'PENDING_REVIEW').length,
      },
      recent: work.slice(0, 4).map(publication),
    }),
    'teacher-classes': () => ready(list([...classInfo])),
    'teacher-class': route => {
      const group = classInfo.find(item => item.id === route.params.id)
      return group ? ready({ classInfo: group, students: list([...(rosters[group.id] ?? [])]) }) : missing
    },
    'teacher-templates': () => ready({ templates: list([template]), sources: [] }),
    'teacher-template': route => route.params.id === template.id ? ready({ template, versions: [version], sources: [] }) : missing,
    'teacher-publish': () => ready({ assignments: list(work.map(publication)), versions, classes: classOptions.value }),
    'teacher-publication': route => {
      const item = byId(route.params.id)
      return item ? ready(publication(item)) : missing
    },
    'teacher-submissions': route => {
      const assignmentId = query(route, 'assignment')
      const filter = query(route, 'status')
      const rows = work.filter(item => !assignmentId || item.id === assignmentId).flatMap(item =>
        audience(item.recipients).map(student => {
          const demoStudent = student.id === studentId
          const review = demoStudent ? item.review : undefined
          return {
            id: review?.id ?? null, studentName: demoStudent ? users.student.displayName : student.displayName,
            assignmentTitle: item.title,
            status: demoStudent ? assignmentStatus(item) : Date.parse(item.deadlineAt) <= Date.now() ? 'EXPIRED' as const : 'NOT_STARTED' as const,
            submittedAt: review?.submittedAt ?? null, totalScoreUnits: review?.score.totalScoreUnits ?? null,
            maxScoreUnits: questions.reduce((sum, question) => sum + question.maxScoreUnits, 0),
          }
        }),
      ).filter(row => !filter || row.status === filter)
      return ready({ assignments: assignmentOptions(), rows: list(rows) })
    },
    'teacher-grade': route => {
      const review = reviewById(route.params.id)?.review
      return review ? ready({ ...review, studentName: users.student.displayName }) : missing
    },
    'teacher-analytics': route => {
      const data: Pages['teacher-analytics'] = {
        assignments: assignmentOptions(), classes: classOptions.value, students: [studentOption()], metrics: [],
      }
      if (!query(route, 'assignment') && !query(route, 'student')) {
        // Only the demo student hands work in: everyone else shows what an empty record looks like.
        const percent = (item: DemoAssignment) => {
          const result = item.review?.score
          return result?.totalScoreUnits == null || !result.maxScoreUnits ? null : Math.round(result.totalScoreUnits * 1000 / result.maxScoreUnits) / 10
        }
        const mean = (values: (number | null)[]) => {
          const scored = values.filter((value): value is number => value !== null)
          return scored.length ? Math.round(scored.reduce((sum, value) => sum + value, 0) / scored.length * 10) / 10 : null
        }
        const students = classInfo.map(group => ({
          id: group.id, name: group.name,
          students: (rosters[group.id] ?? []).map(member => {
            const given = work.filter(item => Object.values(item.recipients).some(list => list.some(entry => entry.id === member.id)))
            const handed = member.id === studentId ? given.filter(item => item.review) : []
            return {
              id: member.id, name: member.displayName, assigned: given.length, submitted: handed.length,
              pending: handed.filter(item => assignmentStatus(item) === 'PENDING_REVIEW').length, average: mean(handed.map(percent)),
            }
          }),
        }))
        data.overview = {
          classes: students.map(group => ({ ...group, average: mean(group.students.map(student => student.average)) })),
          assignments: work.map(item => ({
            id: item.id, title: item.title, deadlineAt: item.deadlineAt,
            audience: audience(item.recipients).length, submitted: item.review ? 1 : 0,
            pending: assignmentStatus(item) === 'PENDING_REVIEW' ? 1 : 0, average: percent(item),
          })),
        }
        return ready(data)
      }
      const target = byId(query(route, 'assignment'))
      const group = query(route, 'class')
      const from = query(route, 'from')
      const to = query(route, 'to')
      function inRange(date: string) {
        const dateInSchool = new Date(Date.parse(date) + 8 * 3_600_000).toISOString().slice(0, 10)
        return (!from || dateInSchool >= from) && (!to || dateInSchool <= to)
      }
      if (target && (!group || target.classIds.includes(group))) {
        const summary = publication(target)
        const review = target.review && (!group || group === 'class-1') && inRange(target.review.submittedAt) ? target.review : undefined
        const count = group ? (target.recipients[group]?.length ?? 0) : summary.audienceCount
        data.metrics = [
          { label: '提交人数', value: `${review ? 1 : 0} / ${count}` },
          { label: '待批改', value: review?.score.totalScoreUnits === null ? '1' : '0' },
          { label: '平均总分', value: formatScore(review?.score.totalScoreUnits) },
        ]
        if (review) {
          data.chart = {
            title: '逐题得分率', unit: '%',
            points: review.answers.map((item, index) => ({
              label: `第 ${index + 1} 题`, value: item.scoreUnits == null ? null : Math.round(item.scoreUnits / item.question.maxScoreUnits * 100),
            })),
          }
        }
      } else if (query(route, 'student') === studentId && (!group || group === 'class-1')) {
        const items = history().filter(item => inRange(item.submittedAt))
        data.metrics = [
          { label: '已提交作业', value: String(items.length) },
          { label: '已批改作业', value: String(items.filter(item => item.totalScoreUnits !== null).length) },
        ]
        data.chart = {
          title: '样例作业成绩', unit: '分',
          points: items.map(item => ({ label: item.title, value: item.totalScoreUnits === null ? null : item.totalScoreUnits / 100 })),
        }
      }
      return ready(data)
    },
  }

  const controller: UiController = {
    viewer,
    pages,
    transferDemo() {
      try {
        sessionStorage.setItem(transferKey, JSON.stringify({ users, role: role.value, classInfo, rosters, work } satisfies DemoState))
      } catch { /* The browser may disallow session storage. */ }
    },
    setAnswer(id, questionId, answer) {
      const item = visibleById(id)
      if (!item || !unfinished(assignmentStatus(item)) || !questions.some(question => question.id === questionId)) return
      item.answers[questionId] = answer
      item.draft = { status: 'dirty' }
    },
    async execute(action) {
      switch (action.type) {
        case 'logout':
        case 'page:reload':
          return { ok: true }
        case 'profile:appearance':
          users[role.value].appearance = { ...action.appearance }
          return { ok: true, message: '已保存当前演示的外观。' }
        case 'draft:save':
        case 'submit': {
          const item = visibleById(action.assignmentId)
          if (!item || !unfinished(assignmentStatus(item))) return { ok: false, message: '这份作业已经结束。' }
          if (action.type === 'draft:save') {
            item.draft = { status: 'saved', savedAt: day(0) }
            return { ok: true, message: '草稿已保存在本次演示。' }
          }
          item.review = buildReview(item.id, item.title, item.answers, day(0))
          return { ok: true }
        }
        case 'class:create': {
          const id = crypto.randomUUID()
          classInfo.push({ id, name: action.name, grade: action.grade, memberCount: 0 })
          rosters[id] = []
          return { ok: true, message: '班级已创建。' }
        }
        case 'student:create':
        case 'student:remove': {
          const group = classInfo.find(item => item.id === action.classId)
          const members = rosters[action.classId]
          if (!group || !members) return { ok: false, message: '班级不存在。' }
          if (action.type === 'student:create') {
            if (audience(rosters).some(item => item.username === action.username)) return { ok: false, message: '账号已存在。' }
            members.push({ id: crypto.randomUUID(), username: action.username, displayName: action.displayName, active: true, managed: true })
          } else {
            const index = members.findIndex(item => item.id === action.studentId)
            if (index >= 0) members.splice(index, 1)
          }
          group.memberCount = members.length
          return { ok: true }
        }
        case 'publish:preview':
        case 'publish:confirm': {
          const recipients = Object.fromEntries(action.classIds.map(id => [id, [...(rosters[id] ?? [])]]))
          const count = audience(recipients).length
          const deadline = schoolTime(action.deadlineLocal)
          if (action.versionId !== version.id || !count || !(deadline > Date.now())) {
            return { ok: false, message: '请选择样例作业、班级和未来的截止时间。' }
          }
          if (action.type === 'publish:preview') return { ok: true, audienceCount: count }
          if (count !== action.expectedAudienceCount) return { ok: false, message: '请重新确认发布人数。' }
          work.unshift({
            id: crypto.randomUUID(), title: `${sampleTitle} · 新发布`, classIds: [...action.classIds], recipients,
            classLabel: classOptions.value.filter(item => action.classIds.includes(item.id)).map(item => item.text).join(' · '),
            publishedAt: day(0), deadlineAt: new Date(deadline).toISOString(), answers: {}, draft: { status: 'idle' },
          })
          return { ok: true, message: '已发布演示作业。' }
        }
        case 'publish:deadline': {
          const item = byId(action.assignmentId)
          const deadline = schoolTime(action.deadlineLocal)
          if (!item || !(deadline > Date.parse(item.deadlineAt))) return { ok: false, message: '请选择更晚的截止时间。' }
          item.deadlineAt = new Date(deadline).toISOString()
          return { ok: true, message: '已更新演示作业的截止时间。' }
        }
        case 'grade:save': {
          const item = reviewById(action.submissionId)
          if (!item?.review || item.review.revision !== action.revision) return { ok: false, message: '请先重新打开此答卷。' }
          const answers = item.review.answers.map(answer => {
            const grade = action.grades.find(entry => entry.questionId === answer.question.id)
            return answer.editable && grade ? { ...answer, scoreUnits: grade.scoreUnits, feedback: grade.feedback } : answer
          })
          item.review = { ...item.review, answers, score: score(answers), revision: item.review.revision + 1 }
          return { ok: true, message: '评分已保存。' }
        }
        default:
          return { ok: false, message: '前端演示使用内置作业与名单。请使用发布、作答或批改体验。' }
      }
    },
  }

  return { controller, role, choose: (nextRole: Role) => router.push({ name: home[nextRole] }) }
}
