import { deadlineTime } from '../app/format'
// Analytics rows for the Pages demo. The demo student's own submissions are real (whatever
// was answered in this session); classmates get repeatable made-up results, so the
// dashboard has a class's worth of data to show.
import { assignmentDetail, dashboard, percent, studentDetail } from '../app/analytics'
import { questions as demoQuestions, sampleExplanations, sampleGrades } from './fixtures'
import type { AnalyticsFacts, DiscussionQuestion, Scope } from '../app/analytics'
import type { Analytics, Grade, Question, Student } from '../app/models'

export interface DemoWork {
  id: string
  title: string
  publishedAt: string
  deadlineAt: string | null
  stoppedAt?: string
  withdrawnAt?: string
  recipients: Record<string, Student[]>
  review?: Grade
}

/** Extra classmates who only appear in analytics, so averages and comparisons have something to work with. */
const cohort: Record<string, string[]> = {
  'class-1': ['赵一鸣', '钱语桐', '孙嘉禾', '李沐阳', '周雨萱', '吴子墨', '郑可欣', '王浩然', '冯思远', '陈若溪', '褚明轩', '卫书瑶'],
  'class-2': ['蒋天佑', '沈清欢', '韩知远', '杨诗涵', '朱亦辰', '秦安然', '尤嘉树', '许芷若', '何景行', '吕晴川', '施博文', '张语默', '孔令仪'],
}

function random(seed: string) {
  let hash = 2166136261
  for (const char of seed) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619)
  return () => {
    hash = Math.imul(hash ^ (hash >>> 15), 2246822507)
    hash = Math.imul(hash ^ (hash >>> 13), 3266489909)
    hash ^= hash >>> 16
    return (hash >>> 0) / 4294967296
  }
}

/** How hard each knowledge point is for this made-up cohort (0 = easy). */
const difficulty: Record<string, number> = { 输入输出: .02, 内置函数: .1, 数据类型: .16, 字符串: .22, 循环: .3, 条件分支: .14, 比较运算: .2 }

export function demoFacts(options: {
  classes: { id: string; name: string }[]
  rosters: Record<string, Student[]>
  work: DemoWork[]
  questions: Question[]
  knowledge: Record<string, string[]>
  studentId: string
}): AnalyticsFacts {
  const { classes, rosters, work, questions, knowledge, studentId } = options
  const students: AnalyticsFacts['students'] = []
  const studentIndex = new Map<string, number>()
  const addStudent = (id: string, name: string) => {
    if (!studentIndex.has(id)) {
      studentIndex.set(id, students.length)
      students.push({ id, name, username: id, active: true })
    }
    return studentIndex.get(id)!
  }
  const members: AnalyticsFacts['members'] = []
  classes.forEach((group, classIndex) => {
    for (const student of rosters[group.id] ?? []) members.push([classIndex, addStudent(student.id, student.displayName)])
    ;(cohort[group.id] ?? []).forEach((name, index) => members.push([classIndex, addStudent(`${group.id}-peer-${index + 1}`, name)]))
  })

  const ordered = work.filter(item => !item.withdrawnAt).sort((a, b) => a.publishedAt.localeCompare(b.publishedAt))
  const now = Date.now()
  const recipients: AnalyticsFacts['recipients'] = []
  const submissions: AnalyticsFacts['submissions'] = []
  const answers: AnalyticsFacts['answers'] = []
  const assignments = ordered.map((item, assignment) => {
    const closed = deadlineTime(item.deadlineAt) <= now
    const handed = new Set<number>()
    for (const [classId, list] of Object.entries(item.recipients)) {
      const classIndex = classes.findIndex(group => group.id === classId)
      if (classIndex < 0) continue
      const peers = (cohort[classId] ?? []).map((_, index) => `${classId}-peer-${index + 1}`)
      for (const id of [...list.map(student => student.id), ...peers]) {
        const student = studentIndex.get(id)
        if (student === undefined || handed.has(student)) continue
        handed.add(student)
        recipients.push([assignment, student, classIndex])
        if (id === studentId) {
          const review = item.review
          if (!review) continue
          const row = submissions.push([assignment, student, review.submittedAt, review.score.totalScoreUnits == null ? 'PENDING_REVIEW' : 'GRADED', review.score.totalScoreUnits]) - 1
          review.answers.forEach((entry, question) => answers.push([row, question, entry.scoreUnits ?? null]))
          continue
        }
        const roll = random(`${id}:${item.id}`)
        const person = random(id)
        const ability = .55 + person() * .42
        const diligence = .72 + person() * .28
        if (roll() > (closed ? diligence : diligence * .55)) continue
        const pending = !closed && roll() < .25
        let total = 0
        const scored = questions.map((question, index) => {
          const points = knowledge[question.id] ?? []
          const hardness = points.reduce((sum, name) => sum + (difficulty[name] ?? .15), 0) / Math.max(1, points.length)
          const chance = Math.min(.98, Math.max(.05, ability - hardness + assignment * .025 + (roll() - .5) * .25))
          const max = question.maxScoreUnits
          const units = pending && (question.type === 'short_answer' || question.type === 'essay') ? null
            : question.type === 'single_choice' || question.type === 'multiple_choice' || question.type === 'true_false'
              ? (roll() < chance ? max : 0)
              : Math.round(Math.min(1, Math.max(0, chance + (roll() - .5) * .3)) * max / 500) * 500
          total += units ?? 0
          return [index, units] as const
        })
        const unfinished = scored.some(([, units]) => units === null)
        const submittedAt = new Date(Math.min(now, deadlineTime(item.deadlineAt)) - roll() * 3 * 86_400_000).toISOString()
        const row = submissions.push([assignment, student, submittedAt, unfinished ? 'PENDING_REVIEW' : 'GRADED', unfinished ? null : total]) - 1
        for (const [index, units] of scored) answers.push([row, index, units])
      }
    }
    return { id: item.id, title: item.title, publishedAt: item.publishedAt, deadlineAt: item.deadlineAt, stoppedAt: item.stoppedAt, questions: questions.map((_, index) => index) }
  })

  return {
    generatedAt: new Date().toISOString(),
    classes: classes.map(group => ({ id: group.id, name: group.name, archived: false })),
    students,
    questions: questions.map(question => ({
      key: question.id, type: question.type, maxUnits: question.maxScoreUnits, knowledge: knowledge[question.id] ?? [],
      content: question.content.length > 120 ? `${question.content.slice(0, 120)}…` : question.content,
    })),
    assignments, recipients, members, submissions, answers,
  }
}

/** What the lite interface reads: an overview, or one assignment's or student's figures. */
export function liteAnalytics(facts: AnalyticsFacts, query: { assignment?: string; student?: string; class?: string; from?: string; to?: string }) {
  const board = dashboard(facts, { classId: query.class || undefined, from: query.from || undefined, to: query.to || undefined })
  const result: Pick<Analytics, 'overview' | 'metrics' | 'chart' | 'breakdown'> = { metrics: [] }
  if (!query.assignment && !query.student) {
    result.overview = {
      classes: board.classes.map(group => {
        const members = board.students.filter(student => board.prepared.studentClasses.get(student.index)?.has(facts.classes.findIndex(item => item.id === group.id)))
        return {
          id: group.id, name: group.name, average: group.averageRate,
          students: members.map(student => ({ id: student.id, name: student.name, assigned: student.assigned, submitted: student.submitted, pending: student.pending, average: student.averageRate })),
        }
      }),
      assignments: board.assignments.map(item => ({
        id: item.id, title: item.title, deadlineAt: item.deadlineAt, audience: item.expected, submitted: item.submitted, pending: item.pending, average: item.averageRate,
      })),
    }
    return result
  }
  if (query.assignment) {
    const detail = assignmentDetail(board, query.assignment)
    if (!detail) return result
    result.metrics = [
      { label: '提交率', value: percent(detail.stat.submissionRate), description: `${detail.stat.submitted} / ${detail.stat.expected} 人` },
      { label: '平均得分率', value: percent(detail.stat.averageRate), description: `已完成批改 ${detail.stat.graded} 份` },
      { label: '待批改', value: String(detail.stat.pending), description: '当前筛选中的答卷' },
    ]
    result.chart = { title: '逐题得分率', unit: '%', points: detail.questions.map(item => ({ label: `第 ${item.number} 题`, value: item.rate })) }
    return result
  }
  const detail = studentDetail(board, query.student!)
  if (!detail) return result
  result.metrics = [
    { label: '已提交作业', value: `${detail.stat.submitted} / ${detail.stat.assigned}` },
    { label: '平均得分率', value: percent(detail.stat.averageRate) },
  ]
  result.chart = { title: '历次成绩（百分制）', unit: '%', points: detail.timeline.map(item => ({ label: item.title, value: item.rate })) }
  return result
}


/** Project the same fictional classmates used in the demonstration charts. */
export function demoDiscussion(facts: AnalyticsFacts, task: DemoWork, scope: Scope) {
  const board = dashboard(facts, scope)
  const stat = board.assignments.find(item => item.id === task.id)
  if (!stat) return { questions: [] }
  const questions = board.questions.filter(row => row.assignment === stat.index).map((row): DiscussionQuestion => {
    const item = demoQuestions[row.question]!
    const grading = sampleGrades[item.id] as { answer?: unknown; answers?: string[] }
    const options = 'options' in item ? item.options : item.type === 'true_false'
      ? [{ id: true, text: '正确' }, { id: false, text: '错误' }] : []
    const correct = (id: string | boolean) => Boolean(grading.answer === id || grading.answers?.includes(String(id)))
    const choices = options.map(option => ({
      text: option.text, format: item.contentFormat ?? 'plain', count: 0, correct: correct(option.id),
    }))
    const alternatives = choices.filter(choice => !choice.correct)
    let full = 0
    for (const record of board.prepared.answers) {
      if (record.question !== row.question || record.submission.assignment !== stat.index) continue
      const passed = record.units === item.maxScoreUnits
      if (passed) full++
      const own = facts.students[record.submission.student]?.id === task.review?.studentId
        ? task.review?.answers[row.question]?.answer : undefined
      if (own !== undefined) {
        const picked = Array.isArray(own) ? own : [own]
        options.forEach((option, i) => { if (picked.some(value => value === option.id)) choices[i]!.count++ })
      } else if (passed) choices.forEach(choice => { if (choice.correct) choice.count++ })
      else if (alternatives.length) alternatives[record.submission.index % alternatives.length]!.count++
    }
    return {
      number: row.number, type: item.type, content: item.content, contentFormat: item.contentFormat ?? 'plain',
      code: 'code' in item ? item.code : null, explanation: sampleExplanations[item.id] ?? null, explanationFormat: 'plain',
      submitted: stat.submitted, graded: row.answers, rate: row.rate, empty: 0, choices,
      blanks: item.type === 'fill_blank' ? item.blanks.map((blank, i) => ({
        label: blank.label || `第 ${i + 1} 空`, wrong: [], empty: 0, other: i ? 0 : row.answers - full,
      })) : [],
      verdicts: item.type === 'programming' ? [{ category: 'AC', count: full }, { category: 'WA', count: row.answers - full }] : [],
    }
  })
  return { questions }
}
