import { deadlineTime } from '../app/format'
// Analytics rows for the Pages demo. The demo student's own submissions are real (whatever
// was answered in this session); classmates get repeatable made-up results, so the
// dashboard has a class's worth of data to show.
import { assignmentDetail, dashboard, displayRate, percent, prepare, studentDetail } from '../app/analytics'
import { questions as demoQuestions, sampleExplanations, sampleGrades } from './fixtures'
import type { AnalyticsFacts, DiscussionQuestion, Scope } from '../app/analytics'
import type { LearningWarnings, WarningStudent } from '../app/learningWarnings'
import type { Analytics, ClassSummary, Grade, Question, Student } from '../app/models'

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
  classes: ClassSummary[]
  rosters: Record<string, Student[]>
  work: DemoWork[]
  questions: Question[]
  knowledge: Record<string, string[]>
  studentId: string
}): AnalyticsFacts {
  const { classes, rosters, work, questions, knowledge, studentId } = options
  const students: AnalyticsFacts['students'] = []
  const studentIndex = new Map<string, number>()
  const addStudent = (id: string, name: string, username = id, active = true) => {
    if (!studentIndex.has(id)) {
      studentIndex.set(id, students.length)
      students.push({ id, name, username, active })
    }
    return studentIndex.get(id)!
  }
  const members: AnalyticsFacts['members'] = []
  classes.forEach((group, classIndex) => {
    const add = (index: number) => { if (!group.deletedAt) members.push([classIndex, index]) }
    for (const student of rosters[group.id] ?? []) add(addStudent(student.id, student.displayName, student.username, student.active))
    ;(cohort[group.id] ?? []).forEach((name, index) => add(addStudent(`${group.id}-peer-${index + 1}`, name)))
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
      for (const student of list) addStudent(student.id, student.displayName, student.username, student.active)
      const peers = (cohort[classId] ?? []).map((_, index) => `${classId}-peer-${index + 1}`)
      for (const id of [...list.map(student => student.id), ...peers]) {
        const student = studentIndex.get(id)
        if (student === undefined) continue
        recipients.push([assignment, student, classIndex])
        if (handed.has(student)) continue
        handed.add(student)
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
    classes: classes.map(group => ({
      id: group.id, name: group.deletedAt ? group.name + '（已删除）' : group.name,
      archived: !!group.archivedAt && !group.deletedAt, deleted: !!group.deletedAt,
    })),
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

/** Pages has no API. Derive the same grade comparisons from the session's actual roster and work. */
export function demoWarnings(facts: AnalyticsFacts, rooms: ClassSummary[], scope: Scope & { kind: string }): LearningWarnings {
  const data = prepare(facts, { from: scope.from, to: scope.to })
  const classes = rooms.filter(room => !room.deletedAt && !room.archivedAt)
    .map(room => ({ id: room.id, text: [room.grade, room.name].filter(Boolean).join(' · '), grade: room.grade || null }))
  const selected = classes.find(room => room.id === scope.classId)
  const grades = new Set((selected ? [selected] : classes).map(room => room.grade))
  const cohorts: LearningWarnings['cohorts'] = []
  const items: WarningStudent[] = []
  const counts = { total: 0, average: 0, completion: 0, both: 0 }
  const attempted = new Set(data.answers.filter(row => row.attempted).map(row => row.submission.index))
  for (const grade of grades) {
    if (!grade) continue
    const members = new Map<number, string[]>()
    for (const [group, person] of facts.members) {
      const room = rooms[group]!
      if (room.grade === grade && !room.archivedAt && !room.deletedAt && facts.students[person]!.active) {
        members.set(person, [...(members.get(person) ?? []), room.id])
      }
    }
    const pupils = [...members].flatMap(([index, classIds]) => {
      const { id, name, username } = facts.students[index]!
      const tasks = new Set(data.assignments.filter(task =>
        data.assignedClasses(task, index).some(group => rooms[group]!.grade === grade)))
      if (!tasks.size) return []
      const work = (data.byStudent.get(index) ?? []).filter(row => tasks.has(row.assignment))
      const scores = work.flatMap(row => row.rate != null && row.status === 'GRADED' && attempted.has(row.index) ? [row.rate] : [])
      const average = scores.length ? Number((scores.reduce((sum, n) => sum + n, 0) / scores.length).toFixed(10)) : null
      return [{ id, displayName: name, username, grade, classIds, assigned: tasks.size, submitted: work.length,
        graded: scores.length, average, completion: 100 * work.length / tasks.size }]
    })
    const ranking = (rates: number[], fraction: number) => {
      const values = rates.sort((a, b) => a - b)
      return (value: number | null) => {
        const rank = value == null ? null : values.indexOf(value) + 1
        const low = rank != null && value != null && value < 100 && values[0] !== values.at(-1) && rank <= Math.ceil(values.length / fraction)
        return { rank, low }
      }
    }
    const averages = pupils.flatMap(row => row.average ?? [])
    const averageRank = ranking(averages, 10)
    const completionRank = ranking(pupils.map(row => row.completion), 5)
    cohorts.push({ grade, students: members.size, averageCount: averages.length, completionCount: pupils.length })
    for (const row of pupils) {
      if (selected && !row.classIds.includes(selected.id)) continue
      const score = averageRank(row.average)
      const done = completionRank(row.completion)
      if (!score.low && !done.low) continue
      counts.total++
      if (score.low) counts.average++
      if (done.low) counts.completion++
      if (score.low && done.low) counts.both++
      if ((scope.kind === 'average' && !score.low) || (scope.kind === 'completion' && !done.low)
        || (scope.kind === 'both' && !(score.low && done.low))) continue
      items.push({ ...row, average: displayRate(row.average), completion: displayRate(row.completion)!,
        lowAverage: score.low, lowCompletion: done.low, averageRank: score.rank, completionRank: done.rank! })
    }
  }
  items.sort((a, b) => a.grade.localeCompare(b.grade) || Number(b.lowAverage && b.lowCompletion) - Number(a.lowAverage && a.lowCompletion)
    || a.completion - b.completion || (a.average ?? 101) - (b.average ?? 101) || a.username.localeCompare(b.username))
  return { classes, cohorts, counts, rows: { items, total: items.length, page: 1, pageSize: Math.max(1, items.length) } }
}
