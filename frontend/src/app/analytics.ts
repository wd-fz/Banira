import { deadlineTime } from './format'
// Learning analytics computed in the browser from the compact rows /teacher/analytics returns.
// Every view (overview, knowledge points, assignments, students) and the exported report
// come from these functions, so switching views or filters needs no round trip, and the
// Pages demo feeds them the same shape.
import { localDateTime, questionTypes } from './format'
import type { ContentFormat, Question, Verdict } from './models'

export interface DiscussionQuestion {
  number: number
  type: Question['type']
  content: string
  contentFormat: ContentFormat
  code: string | null
  explanation: string | null
  explanationFormat: ContentFormat
  submitted: number
  graded: number
  empty: number
  rate: number | null
  choices: { text: string; format: ContentFormat; count: number; correct: boolean }[]
  blanks: { label: string; wrong: { text: string; count: number }[]; empty: number; other: number }[]
  verdicts: { category: Verdict | 'NO_TESTS'; count: number }[]
}

export interface AnalyticsFacts {
  generatedAt: string
  classes: { id: string; name: string; archived: boolean; deleted?: boolean }[]
  students: { id: string; name: string; username: string; active: boolean }[]
  questions: { key: string; type: Question['type']; maxUnits: number; knowledge: string[]; content: string }[]
  assignments: { id: string; title: string; publishedAt: string; deadlineAt: string | null; stoppedAt?: string | null; questions: number[] }[]
  /** [assignment, student, class] */
  recipients: [number, number, number][]
  /** [class, student] */
  members: [number, number][]
  /** [assignment, student, submittedAt, status, totalUnits] */
  submissions: [number, number, string, string, number | null][]
  /** [submission, question, units] */
  answers: [number, number, number | null][]
  /** Indices of entirely blank answers. They cost points but aren't evidence of knowledge. */
  unanswered?: number[]
}

/** Which slice to analyse: one class (or all), and assignments published between two school dates. */
export interface Scope { classId?: string; from?: string; to?: string }

export const defaultRules = { samples: 3, lowRate: 60, decline: 10, openDays: 7 }
export type AttentionRules = typeof defaultRules
export type Level = 'none' | 'limited' | 'low' | 'mid' | 'good' | 'high'
/** The bands a score rate falls in, used for colours everywhere: below 60, 60–74, 75–84, 85 and above. */
export function level(rate: number | null | undefined): Level {
  if (rate == null) return 'none'
  return rate >= 85 ? 'high' : rate >= 75 ? 'good' : rate >= 60 ? 'mid' : 'low'
}
export const levelNames: Record<Level, string> = { none: '暂无数据', limited: '样本较少', low: '薄弱', mid: '待巩固', good: '良好', high: '优秀' }

export function evidenceLevel(rate: number | null, answers: number, minimum: number): Level {
  return rate != null && answers < minimum ? 'limited' : level(rate)
}

export const bands = [
  { label: '0–59', min: 0, max: 60 },
  { label: '60–69', min: 60, max: 70 },
  { label: '70–79', min: 70, max: 80 },
  { label: '80–89', min: 80, max: 90 },
  { label: '90–100', min: 90, max: Infinity },
] as const

export interface Tally { earned: number; possible: number; answers: number; full: number }
const tally = (): Tally => ({ earned: 0, possible: 0, answers: 0, full: 0 })
function add(into: Tally, units: number, max: number) {
  into.earned += units
  into.possible += max
  into.answers += 1
  if (units >= max) into.full += 1
}
// Keep the integer numerator scaled by 100 until division. Thresholds and
// bands use these unrounded rates, never display strings or a rounded mean.
const ratio = (part: number, whole: number) => whole > 0 ? part * 100 / whole : null
export function displayRate(value: number | null | undefined) {
  if (value == null) return null
  const scaled = Math.abs(value) * 10
  return Math.sign(value) * Math.round(scaled + Number.EPSILON * scaled) / 10
}
export const tallyRate = (value: Tally) => ratio(value.earned, value.possible)
export const fullRate = (value: Tally) => ratio(value.full, value.answers)
function mean(values: (number | null | undefined)[]) {
  const known = values.filter((value): value is number => value != null)
  // Compensate for repeated additions when a scope contains many submissions.
  let sum = 0
  let correction = 0
  for (const value of known) {
    const adjusted = value - correction
    const total = sum + adjusted
    correction = (total - sum) - adjusted
    sum = total
  }
  return known.length ? sum / known.length : null
}
function median(values: number[]) {
  if (!values.length) return null
  const sorted = [...values].sort((a, b) => a - b)
  const middle = sorted.length >> 1
  return sorted.length % 2 ? sorted[middle]! : (sorted[middle - 1]! + sorted[middle]!) / 2
}
function deviation(values: number[]) {
  if (values.length < 2) return null
  const average = values.reduce((sum, value) => sum + value, 0) / values.length
  return Math.sqrt(values.reduce((sum, value) => sum + (value - average) ** 2, 0) / values.length)
}
const schoolDate = (iso: string) => localDateTime(iso).slice(0, 10)

interface Submission { index: number; assignment: number; student: number; submittedAt: string; status: string; total: number | null; rate: number | null }

/** The rows inside a scope, indexed for the views below. */
export interface Prepared {
  facts: AnalyticsFacts
  scope: Scope
  rules: AttentionRules
  assignments: number[]
  students: number[]
  /** For each assignment in scope, the students it went to (within the class, when one is chosen). */
  audience: Map<number, Set<number>>
  /** Frozen class memberships for this assignment and recipient, after filtering. */
  assignedClasses: (assignment: number, student: number) => number[]
  /** The classes each student belongs to in scope (current membership, then the classes they were assigned through). */
  studentClasses: Map<number, Set<number>>
  submissions: Submission[]
  byAssignment: Map<number, Submission[]>
  byStudent: Map<number, Submission[]>
  /** Scored answers in scope: [submission, question, units]. */
  answers: { submission: Submission; question: number; units: number; attempted: boolean }[]
  maxUnits: (assignment: number) => number
}

export function prepare(facts: AnalyticsFacts, scope: Scope = {}, rules = defaultRules): Prepared {
  const classIndex = scope.classId ? facts.classes.findIndex(item => item.id === scope.classId) : -1
  const inDates = (iso: string) => {
    const day = schoolDate(iso)
    return (!scope.from || day >= scope.from) && (!scope.to || day <= scope.to)
  }
  const audience = new Map<number, Set<number>>()
  const frozen = new Map<string, Set<number>>()
  const assignedClasses = (assignment: number, student: number) =>
    [...(frozen.get(`${assignment}:${student}`) ?? [])]
  const studentClasses = new Map<number, Set<number>>()
  const classesOf = (student: number) => {
    let set = studentClasses.get(student)
    if (!set) studentClasses.set(student, set = new Set())
    return set
  }
  for (const [classId, student] of facts.members) {
    if (!scope.classId || classId === classIndex) classesOf(student).add(classId)
  }
  for (const [assignment, student, classId] of facts.recipients) {
    if (scope.classId && classId !== classIndex) continue
    if (!inDates(facts.assignments[assignment]!.publishedAt)) continue
    let set = audience.get(assignment)
    if (!set) audience.set(assignment, set = new Set())
    set.add(student)
    const key = `${assignment}:${student}`
    let groups = frozen.get(key)
    if (!groups) frozen.set(key, groups = new Set())
    groups.add(classId)
    classesOf(student).add(classId)
  }
  const assignments = [...audience.keys()].sort((a, b) =>
    facts.assignments[a]!.publishedAt.localeCompare(facts.assignments[b]!.publishedAt) || a - b)
  const maxima = facts.assignments.map(item => item.questions.reduce((sum, question) => sum + facts.questions[question]!.maxUnits, 0))
  const maxUnits = (assignment: number) => maxima[assignment] ?? 0
  const submissions: Submission[] = []
  const bySubmission = new Map<number, Submission>()
  facts.submissions.forEach(([assignment, student, submittedAt, status, total], index) => {
    if (!audience.get(assignment)?.has(student)) return
    const max = maxUnits(assignment)
    const row = { index, assignment, student, submittedAt, status, total, rate: total == null ? null : ratio(total, max) }
    submissions.push(row)
    bySubmission.set(index, row)
  })
  const group = (key: 'assignment' | 'student') => {
    const map = new Map<number, Submission[]>()
    for (const row of submissions) {
      const list = map.get(row[key])
      if (list) list.push(row)
      else map.set(row[key], [row])
    }
    return map
  }
  const answers: Prepared['answers'] = []
  const unanswered = new Set(facts.unanswered)
  facts.answers.forEach(([submission, question, units], index) => {
    const row = bySubmission.get(submission)
    if (row && units != null) answers.push({ submission: row, question, units, attempted: !unanswered.has(index) })
  })
  return {
    facts, scope, rules, assignments, audience, studentClasses, assignedClasses,
    students: [...studentClasses.keys()].sort((a, b) => facts.students[a]!.name.localeCompare(facts.students[b]!.name, 'zh-CN')),
    submissions, byAssignment: group('assignment'), byStudent: group('student'), answers, maxUnits,
  }
}

export interface QuestionStat {
  question: number
  assignment: number
  assignmentTitle: string
  publishedAt: string
  number: number
  type: Question['type']
  typeLabel: string
  knowledge: string[]
  content: string
  maxUnits: number
  answers: number
  rate: number | null
  fullRate: number | null
}

export interface KnowledgeStat {
  name: string
  questions: number
  assignments: number
  answers: number
  students: number
  rate: number | null
  fullRate: number | null
  level: Level
}

export interface StudentStat {
  id: string
  index: number
  name: string
  username: string
  classNames: string
  assigned: number
  submitted: number
  missing: number
  pending: number
  averageRate: number | null
  best: number | null
  worst: number | null
  overdueOpen: number
  priority: '优先跟进' | '建议关注' | '继续观察' | null
  comparisons: number
  /** Change in the gap to the frozen class average, in percentage points. */
  trend: number | null
  knowledge: Map<string, number | null>
  weakest: string[]
  evidence: Map<string, number>
  level: Level
  reasons: string[]
}

export interface AssignmentStat {
  id: string
  index: number
  title: string
  publishedAt: string
  deadlineAt: string | null
  date: string
  expected: number
  submitted: number
  graded: number
  pending: number
  submissionRate: number | null
  averageRate: number | null
  medianRate: number | null
  best: number | null
  worst: number | null
  passRate: number | null
  questions: number
}

export interface ClassStat {
  id: string
  name: string
  archived: boolean
  students: number
  expected: number
  submitted: number
  submissionRate: number | null
  averageRate: number | null
  passRate: number | null
  excellentRate: number | null
  knowledge: Map<string, number | null>
}

export interface Dashboard {
  prepared: Prepared
  averages: Map<number, number>
  kpis: {
    students: number
    assignments: number
    expected: number
    submitted: number
    submissionRate: number | null
    graded: number
    pending: number
    averageRate: number | null
    medianRate: number | null
    deviation: number | null
    passRate: number | null
    excellentRate: number | null
    knowledgePoints: number
    taggedQuestions: number
    untaggedQuestions: number
  }
  distribution: { label: string; count: number }[]
  assignments: AssignmentStat[]
  knowledge: KnowledgeStat[]
  types: { type: Question['type']; label: string; questions: number; answers: number; rate: number | null; fullRate: number | null }[]
  classes: ClassStat[]
  students: StudentStat[]
  questions: QuestionStat[]
  attention: StudentStat[]
}

function questionStats(prepared: Prepared, filter?: (stat: { question: number; assignment: number }) => boolean): QuestionStat[] {
  const { facts } = prepared
  const tallies = new Map<string, Tally>()
  for (const answer of prepared.answers) {
    const key = `${answer.submission.assignment}:${answer.question}`
    let value = tallies.get(key)
    if (!value) tallies.set(key, value = tally())
    add(value, answer.units, facts.questions[answer.question]!.maxUnits)
  }
  const result: QuestionStat[] = []
  for (const assignment of prepared.assignments) {
    const item = facts.assignments[assignment]!
    item.questions.forEach((question, position) => {
      if (filter && !filter({ question, assignment })) return
      const info = facts.questions[question]!
      const value = tallies.get(`${assignment}:${question}`) ?? tally()
      result.push({
        question, assignment, assignmentTitle: item.title, publishedAt: item.publishedAt, number: position + 1,
        type: info.type, typeLabel: questionTypes[info.type], knowledge: info.knowledge, content: info.content,
        maxUnits: info.maxUnits, answers: value.answers, rate: tallyRate(value), fullRate: fullRate(value),
      })
    })
  }
  return result
}

/** Tallies per knowledge point over scored answers, optionally narrowed (to a student, a class, an assignment). */
function knowledgeTallies(prepared: Prepared, keep?: (answer: Prepared['answers'][number]) => boolean) {
  const { facts } = prepared
  const result = new Map<string, Tally & { students: Set<number> }>()
  for (const answer of prepared.answers) {
    if (!answer.attempted || (keep && !keep(answer))) continue
    const info = facts.questions[answer.question]!
    for (const name of info.knowledge) {
      let value = result.get(name)
      if (!value) result.set(name, value = { ...tally(), students: new Set() })
      add(value, answer.units, info.maxUnits)
      value.students.add(answer.submission.student)
    }
  }
  return result
}

function assignmentStat(prepared: Prepared, assignment: number): AssignmentStat {
  const item = prepared.facts.assignments[assignment]!
  const rows = prepared.byAssignment.get(assignment) ?? []
  const rates = rows.map(row => row.rate).filter((rate): rate is number => rate != null)
  const expected = prepared.audience.get(assignment)?.size ?? 0
  return {
    id: item.id, index: assignment, title: item.title, publishedAt: item.publishedAt, deadlineAt: item.deadlineAt,
    date: schoolDate(item.publishedAt), expected, submitted: rows.length, graded: rates.length,
    pending: rows.filter(row => row.status === 'PENDING_REVIEW').length,
    submissionRate: ratio(rows.length, expected), averageRate: mean(rates), medianRate: median(rates),
    best: rates.length ? Math.max(...rates) : null, worst: rates.length ? Math.min(...rates) : null,
    passRate: ratio(rates.filter(rate => rate >= 60).length, rates.length), questions: item.questions.length,
  }
}

/** Compute each class baseline once. A student targeted through several
 * classes is compared with the union of their classmates, counting each once. */
function classAverages(prepared: Prepared) {
  const averages = new Map<number, number>()
  for (const [assignment, rows] of prepared.byAssignment) {
    const groups = new Map<number, Map<number, number>>()
    for (const row of rows) {
      if (row.rate == null) continue
      for (const id of prepared.assignedClasses(assignment, row.student)) {
        let scores = groups.get(id)
        if (!scores) groups.set(id, scores = new Map())
        scores.set(row.student, row.rate)
      }
    }
    const cohort = new Map<string, number | null>()
    for (const row of rows) {
      const ids = prepared.assignedClasses(assignment, row.student).sort((a, b) => a - b)
      const key = ids.join(',')
      if (!cohort.has(key)) {
        const scores = new Map(ids.flatMap(id => [...(groups.get(id) ?? [])]))
        cohort.set(key, scores.size >= 2 ? mean([...scores.values()]) : null)
      }
      const average = cohort.get(key)
      if (average != null) averages.set(row.index, average)
    }
  }
  return averages
}

function studentStat(prepared: Prepared, student: number, knowledgeByStudent: Map<number, Map<string, Tally>>,
  averages: Map<number, number>): StudentStat {
  const { facts, rules } = prepared
  const info = facts.students[student]!
  const rows = prepared.byStudent.get(student) ?? []
  const given = prepared.assignments.filter(assignment => prepared.audience.get(assignment)?.has(student))
  const submitted = new Set(rows.map(row => row.assignment))
  const outstanding = given.filter(index => !submitted.has(index)).map(index => facts.assignments[index]!)
  const now = Date.parse(facts.generatedAt)
  const missing = outstanding.filter(item => deadlineTime(item.deadlineAt) <= now).length
  const overdueOpen = outstanding.filter(item => !item.deadlineAt && !item.stoppedAt
    && now - Date.parse(item.publishedAt) >= rules.openDays * 86_400_000).length
  const ordered = rows.filter(row => row.rate != null)
    .sort((a, b) => facts.assignments[a.assignment]!.publishedAt.localeCompare(facts.assignments[b.assignment]!.publishedAt))
  const rates = ordered.map(row => row.rate!)
  const gaps = ordered.flatMap(row => averages.has(row.index) ? [row.rate! - averages.get(row.index)!] : [])
  const split = Math.floor(gaps.length / 2)
  const trend = split ? mean(gaps.slice(split))! - mean(gaps.slice(0, split))! : null
  const knowledge = new Map<string, number | null>()
  const evidence = new Map<string, number>()
  for (const [name, value] of knowledgeByStudent.get(student) ?? []) {
    knowledge.set(name, tallyRate(value))
    evidence.set(name, value.answers)
  }
  const weakest = [...knowledge].filter(([name, rate]) =>
    evidence.get(name)! >= rules.samples && rate != null && rate < rules.lowRate)
    .sort((a, b) => a[1]! - b[1]!).map(([name]) => name)
  const averageRate = mean(rates)
  const reasons: string[] = []
  const completion = `已交 ${rows.length} / ${given.length} 份`
  if (missing) reasons.push(`${missing} 份逾期未交（${completion}）`)
  if (overdueOpen) reasons.push(`${overdueOpen} 份无截止作业发布满 ${rules.openDays} 天仍未交（${completion}）`)
  if (rates.length >= 2 && averageRate != null && averageRate < rules.lowRate) {
    reasons.push(`${rates.length} 份已批改作业平均 ${percent(averageRate)}，低于 ${rules.lowRate}%`)
  }
  if (trend != null && trend <= -rules.decline) {
    reasons.push(`相对班均近期下降 ${displayRate(-trend)} 个百分点（前 ${split} 份与后 ${gaps.length - split} 份）`)
  }
  if (weakest.length) reasons.push('薄弱知识点 ' + weakest.slice(0, 3).map(name =>
    `${name}（${evidence.get(name)} 次作答，${percent(knowledge.get(name))}）`).join('、'))
  const behind = missing + overdueOpen
  const priority = !reasons.length ? null
    : behind >= 3 || reasons.length >= 3 ? '优先跟进'
    : behind >= 2 || reasons.length >= 2 || (averageRate ?? 100) < rules.lowRate - 15 ? '建议关注' : '继续观察'
  return {
    id: info.id, index: student, name: info.name, username: info.username,
    classNames: [...(prepared.studentClasses.get(student) ?? [])].map(index => facts.classes[index]!.name).join('、'),
    assigned: given.length, submitted: rows.length, missing, overdueOpen, priority, comparisons: gaps.length,
    pending: rows.filter(row => row.status === 'PENDING_REVIEW').length,
    averageRate, best: rates.length ? Math.max(...rates) : null, worst: rates.length ? Math.min(...rates) : null,
    trend: displayRate(trend), knowledge, weakest, evidence, level: evidenceLevel(averageRate, rates.length, 2), reasons,
  }
}

function perStudentKnowledge(prepared: Prepared) {
  const result = new Map<number, Map<string, Tally>>()
  for (const answer of prepared.answers) {
    const info = prepared.facts.questions[answer.question]!
    if (!answer.attempted || !info.knowledge.length) continue
    let map = result.get(answer.submission.student)
    if (!map) result.set(answer.submission.student, map = new Map())
    for (const name of info.knowledge) {
      let value = map.get(name)
      if (!value) map.set(name, value = tally())
      add(value, answer.units, info.maxUnits)
    }
  }
  return result
}

function knowledgeList(prepared: Prepared, tallies: ReturnType<typeof knowledgeTallies>, questions: QuestionStat[]): KnowledgeStat[] {
  const names = new Set<string>([...tallies.keys()])
  for (const question of questions) for (const name of question.knowledge) names.add(name)
  return [...names].map(name => {
    const value = tallies.get(name)
    const tagged = questions.filter(question => question.knowledge.includes(name))
    const rate = value ? tallyRate(value) : null
    return {
      name, questions: tagged.length, assignments: new Set(tagged.map(question => question.assignment)).size,
      answers: value?.answers ?? 0, students: value?.students.size ?? 0, rate, fullRate: value ? fullRate(value) : null,
      level: evidenceLevel(rate, value?.answers ?? 0, prepared.rules.samples),
    }
  }).sort((a, b) => (a.rate ?? Infinity) - (b.rate ?? Infinity) || a.name.localeCompare(b.name, 'zh-CN'))
}

const priorityOrder = { 优先跟进: 0, 建议关注: 1, 继续观察: 2 }

export function dashboard(facts: AnalyticsFacts, scope: Scope = {}, rules = defaultRules): Dashboard {
  const prepared = prepare(facts, scope, rules)
  const assignments = prepared.assignments.map(assignment => assignmentStat(prepared, assignment))
  const questions = questionStats(prepared)
  const knowledge = knowledgeList(prepared, knowledgeTallies(prepared), questions)
  const byStudentKnowledge = perStudentKnowledge(prepared)
  const averages = classAverages(prepared)
  const students = prepared.students.map(student => studentStat(prepared, student, byStudentKnowledge, averages))
  const rates = prepared.submissions.map(row => row.rate).filter((rate): rate is number => rate != null)
  const expected = assignments.reduce((sum, item) => sum + item.expected, 0)

  const typeTallies = new Map<Question['type'], Tally>()
  for (const answer of prepared.answers) {
    const info = facts.questions[answer.question]!
    let value = typeTallies.get(info.type)
    if (!value) typeTallies.set(info.type, value = tally())
    add(value, answer.units, info.maxUnits)
  }
  const types = [...new Set(questions.map(question => question.type))].map(type => {
    const value = typeTallies.get(type) ?? tally()
    return {
      type, label: questionTypes[type], questions: questions.filter(question => question.type === type).length,
      answers: value.answers, rate: tallyRate(value), fullRate: fullRate(value),
    }
  })

  const classes = facts.classes.map((item, index): ClassStat | null => {
    if (scope.classId && item.id !== scope.classId) return null
    const members = prepared.students.filter(student => prepared.studentClasses.get(student)?.has(index))
    if (!members.length && (item.archived || item.deleted)) return null
    const pairs = facts.recipients.filter(([assignment, , classId]) => classId === index && prepared.audience.has(assignment))
    const keys = new Set(pairs.map(([assignment, student]) => `${assignment}:${student}`))
    const handed = prepared.submissions.filter(row => keys.has(`${row.assignment}:${row.student}`))
    const scored = handed.map(row => row.rate).filter((rate): rate is number => rate != null)
    const inClass = new Set(members)
    const tallies = knowledgeTallies(prepared, answer => inClass.has(answer.submission.student)
      && keys.has(`${answer.submission.assignment}:${answer.submission.student}`))
    return {
      id: item.id, name: item.name, archived: item.archived, students: members.length, expected: keys.size, submitted: handed.length,
      submissionRate: ratio(handed.length, keys.size), averageRate: mean(scored),
      passRate: ratio(scored.filter(rate => rate >= 60).length, scored.length),
      excellentRate: ratio(scored.filter(rate => rate >= 85).length, scored.length),
      knowledge: new Map([...tallies].map(([name, value]) => [name, tallyRate(value)])),
    }
  }).filter((item): item is ClassStat => item !== null)

  const tagged = questions.filter(question => question.knowledge.length).length
  return {
    prepared, averages,
    kpis: {
      students: prepared.students.length, assignments: assignments.length, expected, submitted: prepared.submissions.length,
      submissionRate: ratio(prepared.submissions.length, expected), graded: rates.length,
      pending: prepared.submissions.filter(row => row.status === 'PENDING_REVIEW').length,
      averageRate: mean(rates), medianRate: median(rates), deviation: deviation(rates),
      passRate: ratio(rates.filter(rate => rate >= 60).length, rates.length),
      excellentRate: ratio(rates.filter(rate => rate >= 85).length, rates.length),
      knowledgePoints: knowledge.length, taggedQuestions: tagged, untaggedQuestions: questions.length - tagged,
    },
    distribution: bands.map(band => ({ label: band.label, count: rates.filter(rate => rate >= band.min && rate < band.max).length })),
    assignments, knowledge, types, classes, students,
    questions: [...questions].sort((a, b) => (a.rate ?? Infinity) - (b.rate ?? Infinity)),
    attention: students.filter(student => student.priority && facts.students[student.index]!.active)
      .sort((a, b) => priorityOrder[a.priority!] - priorityOrder[b.priority!]
        || (b.missing + b.overdueOpen) - (a.missing + a.overdueOpen) || b.reasons.length - a.reasons.length
        || (a.averageRate ?? 101) - (b.averageRate ?? 101)),
  }
}

export interface KnowledgeDetail {
  minimum: number
  stat: KnowledgeStat
  questions: QuestionStat[]
  byAssignment: { id: string; title: string; date: string; rate: number | null; answers: number }[]
  byClass: { id: string; name: string; rate: number | null; answers: number }[]
  students: { id: string; name: string; classNames: string; rate: number | null; answers: number; full: number }[]
  /** Points tagged on the same questions, with how many questions they share. */
  related: { name: string; shared: number; rate: number | null; answers: number }[]
}

export function knowledgeDetail(board: Dashboard, name: string): KnowledgeDetail | null {
  const stat = board.knowledge.find(item => item.name === name)
  if (!stat) return null
  const { prepared } = board
  const { facts } = prepared
  const tagged = (question: number) => facts.questions[question]!.knowledge.includes(name)
  const questions = questionStats(prepared, ({ question }) => tagged(question))
  const answers = prepared.answers.filter(answer => answer.attempted && tagged(answer.question))
  const group = <K>(key: (answer: Prepared['answers'][number]) => K[]) => {
    const map = new Map<K, Tally>()
    for (const answer of answers) {
      for (const item of key(answer)) {
        let value = map.get(item)
        if (!value) map.set(item, value = tally())
        add(value, answer.units, facts.questions[answer.question]!.maxUnits)
      }
    }
    return map
  }
  const assignmentTallies = group(answer => [answer.submission.assignment])
  const classTallies = group(({ submission }) => prepared.assignedClasses(submission.assignment, submission.student))
  const studentTallies = group(answer => [answer.submission.student])
  const related = new Map<string, number>()
  for (const question of questions) {
    for (const other of question.knowledge) if (other !== name) related.set(other, (related.get(other) ?? 0) + 1)
  }
  return {
    stat, questions, minimum: prepared.rules.samples,
    byAssignment: prepared.assignments.filter(assignment => facts.assignments[assignment]!.questions.some(tagged)).map(assignment => {
      const value = assignmentTallies.get(assignment) ?? tally()
      const item = facts.assignments[assignment]!
      return { id: item.id, title: item.title, date: schoolDate(item.publishedAt), rate: tallyRate(value), answers: value.answers }
    }),
    byClass: [...classTallies].map(([index, value]) => ({
      id: facts.classes[index]!.id, name: facts.classes[index]!.name, rate: tallyRate(value), answers: value.answers,
    })).sort((a, b) => a.name.localeCompare(b.name, 'zh-CN')),
    students: [...studentTallies].map(([index, value]) => ({
      id: facts.students[index]!.id, name: facts.students[index]!.name,
      classNames: [...(prepared.studentClasses.get(index) ?? [])].map(item => facts.classes[item]!.name).join('、'),
      rate: tallyRate(value), answers: value.answers, full: value.full,
    })).sort((a, b) => (a.rate ?? 101) - (b.rate ?? 101)),
    related: [...related].map(([other, shared]) => {
      const topic = board.knowledge.find(item => item.name === other)
      return { name: other, shared, rate: topic?.rate ?? null, answers: topic?.answers ?? 0 }
    })
      .sort((a, b) => b.shared - a.shared),
  }
}

export interface AssignmentDetail {
  stat: AssignmentStat
  distribution: { label: string; count: number }[]
  questions: QuestionStat[]
  knowledge: KnowledgeStat[]
  byClass: { id: string; name: string; expected: number; submitted: number; averageRate: number | null }[]
  students: { id: string; name: string; classNames: string; status: DetailStatus; rate: number | null; submittedAt: string | null }[]
}

type DetailStatus = 'GRADED' | 'PENDING_JUDGE' | 'PENDING_REVIEW' | 'MISSING' | 'OPEN'

function detailStatus(row: Submission | undefined, closed: boolean): DetailStatus {
  if (!row) return closed ? 'MISSING' : 'OPEN'
  return row.status === 'PENDING_JUDGE' || row.status === 'PENDING_REVIEW' ? row.status : 'GRADED'
}

export function assignmentDetail(board: Dashboard, id: string): AssignmentDetail | null {
  const stat = board.assignments.find(item => item.id === id)
  if (!stat) return null
  const { prepared } = board
  const { facts } = prepared
  const assignment = stat.index
  const rows = prepared.byAssignment.get(assignment) ?? []
  const rates = rows.map(row => row.rate).filter((rate): rate is number => rate != null)
  const questions = questionStats(prepared, item => item.assignment === assignment)
  const tallies = knowledgeTallies(prepared, answer => answer.submission.assignment === assignment)
  const audience = [...(prepared.audience.get(assignment) ?? [])]
  const closed = deadlineTime(stat.deadlineAt) <= Date.parse(facts.generatedAt)
  const byClass = new Map<number, { expected: number; submitted: number; rates: number[] }>()
  const submitted = new Map(rows.map(row => [row.student, row]))
  for (const student of audience) for (const classId of prepared.assignedClasses(assignment, student)) {
    let value = byClass.get(classId)
    if (!value) byClass.set(classId, value = { expected: 0, submitted: 0, rates: [] })
    value.expected += 1
    const row = submitted.get(student)
    if (row) {
      value.submitted += 1
      if (row.rate != null) value.rates.push(row.rate)
    }
  }
  return {
    stat,
    distribution: bands.map(band => ({ label: band.label, count: rates.filter(rate => rate >= band.min && rate < band.max).length })),
    questions,
    knowledge: knowledgeList(prepared, tallies, questions),
    byClass: [...byClass].map(([index, value]) => ({
      id: facts.classes[index]!.id, name: facts.classes[index]!.name, expected: value.expected, submitted: value.submitted, averageRate: mean(value.rates),
    })),
    students: audience.map(student => {
      const row = submitted.get(student)
      const info = facts.students[student]!
      const status = detailStatus(row, closed)
      return {
        id: info.id, name: info.name,
        classNames: prepared.assignedClasses(assignment, student).map(index => facts.classes[index]!.name).join('、'),
        status, rate: row?.rate ?? null, submittedAt: row?.submittedAt ?? null,
      }
    }).sort((a, b) => (b.rate ?? -1) - (a.rate ?? -1) || a.name.localeCompare(b.name, 'zh-CN')),
  }
}

export interface StudentDetail {
  minimum: number
  stat: StudentStat
  rank: number | null
  ranked: number
  timeline: { id: string; title: string; date: string; rate: number | null; classAverage: number | null; status: DetailStatus; submittedAt: string | null }[]
  knowledge: { name: string; rate: number | null; classRate: number | null; answers: number }[]
  questions: (QuestionStat & { own: number; ownRate: number })[]
}

export function studentDetail(board: Dashboard, id: string): StudentDetail | null {
  const stat = board.students.find(item => item.id === id)
  if (!stat) return null
  const { prepared } = board
  const { facts } = prepared
  const student = stat.index
  const rows = prepared.byStudent.get(student) ?? []
  const ranked = board.students.filter(item => item.averageRate != null).sort((a, b) => b.averageRate! - a.averageRate!)
  const position = ranked.findIndex(item => item.id === id)
  const own = knowledgeTallies(prepared, answer => answer.submission.student === student)
  const everyone = knowledgeTallies(prepared)
  const scored = new Map<string, Tally>()
  for (const answer of prepared.answers) {
    if (answer.submission.student !== student) continue
    const value = tally()
    add(value, answer.units, facts.questions[answer.question]!.maxUnits)
    scored.set(`${answer.submission.assignment}:${answer.question}`, value)
  }
  const closedFor = (assignment: number) => deadlineTime(facts.assignments[assignment]!.deadlineAt) <= Date.parse(facts.generatedAt)
  return {
    stat, minimum: prepared.rules.samples,
    rank: position >= 0 ? position + 1 : null,
    ranked: ranked.length,
    timeline: prepared.assignments.filter(assignment => prepared.audience.get(assignment)?.has(student)).map(assignment => {
      const item = facts.assignments[assignment]!
      const row = rows.find(entry => entry.assignment === assignment)
      return {
        id: item.id, title: item.title, date: schoolDate(item.publishedAt), rate: row?.rate ?? null,
        classAverage: row ? board.averages.get(row.index) ?? null : null,
        status: detailStatus(row, closedFor(assignment)),
        submittedAt: row?.submittedAt ?? null,
      }
    }),
    knowledge: [...own].map(([name, value]) => ({
      name, rate: tallyRate(value), classRate: everyone.get(name) ? tallyRate(everyone.get(name)!) : null, answers: value.answers,
    })).sort((a, b) => (a.rate ?? 101) - (b.rate ?? 101)),
    questions: questionStats(prepared, ({ question, assignment }) => scored.has(`${assignment}:${question}`)).map(item => {
      const value = scored.get(`${item.assignment}:${item.question}`)!
      return { ...item, own: value.earned, ownRate: tallyRate(value) ?? 0 }
    }).filter(item => item.ownRate < 100).sort((a, b) => a.ownRate - b.ownRate || (b.rate ?? 0) - (a.rate ?? 0)),
  }
}

export function percent(value: number | null | undefined) {
  return value == null ? '—' : `${displayRate(value)}%`
}

const signed = (value: number) => displayRate(value)!

/** A few sentences that say what the overview numbers mean, for the dashboard and the report. */
export function dashboardInsights(board: Dashboard): string[] {
  const { kpis } = board
  const lines: string[] = []
  if (!kpis.assignments) return ['这个范围内还没有作业。']
  lines.push(`共 ${kpis.assignments} 份作业、${kpis.students} 名学生，应交 ${kpis.expected} 份，已交 ${kpis.submitted} 份（提交率 ${percent(kpis.submissionRate)}）。`)
  if (kpis.averageRate != null) {
    lines.push(`已批改 ${kpis.graded} 份，平均得分率 ${percent(kpis.averageRate)}，中位数 ${percent(kpis.medianRate)}；及格率 ${percent(kpis.passRate)}，优秀率 ${percent(kpis.excellentRate)}。`)
  }
  const scored = board.assignments.filter(item => item.averageRate != null)
  if (scored.length >= 2) {
    const change = signed(scored.at(-1)!.averageRate! - scored[0]!.averageRate!)
    if (Math.abs(change) >= 5) lines.push(`平均得分率从「${scored[0]!.title}」的 ${percent(scored[0]!.averageRate)} ${change > 0 ? '上升' : '下降'}到「${scored.at(-1)!.title}」的 ${percent(scored.at(-1)!.averageRate)}。`)
  }
  const weak = board.knowledge.filter(item => item.level === 'low')
  const strong = board.knowledge.filter(item => item.level === 'high')
  if (weak.length) lines.push(`得分率低于 60% 的知识点有 ${weak.slice(0, 5).map(item => `${item.name}（${item.answers} 次作答，${percent(item.rate)}）`).join('、')}，建议优先讲评。`)
  if (strong.length) lines.push(`掌握较好的知识点：${strong.slice(-5).reverse().map(item => item.name).join('、')}。`)
  const classes = board.classes.filter(item => item.averageRate != null)
  if (classes.length >= 2) {
    const ordered = [...classes].sort((a, b) => a.averageRate! - b.averageRate!)
    lines.push(`班级间平均得分率相差 ${signed(ordered.at(-1)!.averageRate! - ordered[0]!.averageRate!)} 个百分点（${ordered.at(-1)!.name} 最高，${ordered[0]!.name} 最低）。`)
  }
  if (board.attention.length) lines.push(`${board.attention.length} 名学生需要关注，其中 ${board.attention.filter(item => item.missing).length} 人有逾期未交的作业。`)
  if (kpis.pending) lines.push(`还有 ${kpis.pending} 份作业待批改，批改后统计会更完整。`)
  if (kpis.knowledgePoints && kpis.untaggedQuestions) lines.push(`${kpis.untaggedQuestions} 道题未标注知识点，未计入知识点统计。`)
  return lines
}

export function knowledgeInsights(detail: KnowledgeDetail): string[] {
  const { stat } = detail
  const lines: string[] = []
  const label = (item: QuestionStat) => `${item.assignmentTitle} · 第${item.number}题`
  if (stat.level === 'limited') lines.push(`仅有 ${stat.answers} 次作答，样本较少，暂不判断掌握程度。`)
  else if (stat.rate != null) {
    const low = detail.students.filter(item => item.answers >= detail.minimum && item.rate != null && item.rate < 60).length
    lines.push(`整体得分率 ${percent(stat.rate)}，处于「${levelNames[stat.level]}」水平；至少作答 ${detail.minimum} 次的学生中有 ${low} 人低于 60%。`)
  }
  const scored = detail.questions.filter(item => item.rate != null).sort((a, b) => a.rate! - b.rate!)
  if (scored.length >= 2) {
    const spread = signed(scored.at(-1)!.rate! - scored[0]!.rate!)
    lines.push(spread >= 20
      ? `同一知识点的题目之间相差 ${spread} 个百分点：「${label(scored[0]!)}」(${percent(scored[0]!.rate)}) 明显难于「${label(scored.at(-1)!)}」(${percent(scored.at(-1)!.rate)})，建议对照两题找出学生卡住的环节。`
      : `各题得分率相差 ${spread} 个百分点，不同题目中的掌握情况较为一致。`)
  }
  const points = detail.byAssignment.filter(item => item.rate != null)
  if (points.length >= 2) {
    const change = signed(points.at(-1)!.rate! - points[0]!.rate!)
    lines.push(change >= 5 ? `从「${points[0]!.title}」到「${points.at(-1)!.title}」提升了 ${change} 个百分点。`
      : change <= -5 ? `从「${points[0]!.title}」到「${points.at(-1)!.title}」下降了 ${Math.abs(change)} 个百分点，需要回顾。` : '多次练习中得分率基本稳定。')
  }
  const rated = detail.byClass.filter(item => item.rate != null).sort((a, b) => a.rate! - b.rate!)
  if (rated.length >= 2) lines.push(`班级之间：${rated.at(-1)!.name} 最高（${percent(rated.at(-1)!.rate)}），${rated[0]!.name} 最低（${percent(rated[0]!.rate)}）。`)
  const weakRelated = detail.related.filter(item => item.answers >= detail.minimum && item.rate != null && item.rate < 60)
  if (stat.level === 'low' && weakRelated.length) lines.push(`常与它一起考查的「${weakRelated.map(item => item.name).join('、')}」同样薄弱，可以合并讲评。`)
  return lines
}

export function assignmentInsights(detail: AssignmentDetail): string[] {
  const { stat } = detail
  const lines = [`应交 ${stat.expected} 人，已交 ${stat.submitted} 人（${percent(stat.submissionRate)}），已批改 ${stat.graded} 份。`]
  if (stat.averageRate != null) lines.push(`平均得分率 ${percent(stat.averageRate)}，中位数 ${percent(stat.medianRate)}，最高 ${percent(stat.best)}、最低 ${percent(stat.worst)}，及格率 ${percent(stat.passRate)}。`)
  const scored = detail.questions.filter(item => item.rate != null).sort((a, b) => a.rate! - b.rate!)
  if (scored.length) lines.push(`最难的是第 ${scored[0]!.number} 题（${scored[0]!.typeLabel}，${percent(scored[0]!.rate)}）${scored.length > 1 ? `，最容易的是第 ${scored.at(-1)!.number} 题（${percent(scored.at(-1)!.rate)}）` : ''}。`)
  const weak = detail.knowledge.filter(item => item.level === 'low')
  if (weak.length) lines.push(`本次薄弱知识点有 ${weak.map(item => `${item.name}（${item.answers} 次作答，${percent(item.rate)}）`).join('、')}。`)
  const missing = detail.students.filter(item => item.status === 'MISSING').length
  if (missing) lines.push(`${missing} 人逾期未交。`)
  return lines
}

export function studentInsights(detail: StudentDetail): string[] {
  const { stat } = detail
  const lines = [`布置 ${stat.assigned} 份，提交 ${stat.submitted} 份${stat.missing ? `，${stat.missing} 份逾期未交` : ''}。`]
  if (stat.averageRate != null) lines.push(`平均得分率 ${percent(stat.averageRate)}${detail.rank ? `，在 ${detail.ranked} 名有成绩的学生中排第 ${detail.rank}` : ''}；最高 ${percent(stat.best)}，最低 ${percent(stat.worst)}。`)
  if (stat.overdueOpen) lines.push(`${stat.overdueOpen} 份无截止时间的作业长期未交。`)
  if (stat.trend != null && Math.abs(stat.trend) >= 5) lines.push(`按 ${stat.comparisons} 份可比较作业，相对班级平均的差距近期比早期${stat.trend > 0 ? '提升' : '下降'} ${Math.abs(stat.trend)} 个百分点。`)
  const behind = detail.knowledge.filter(item => item.answers >= detail.minimum && item.rate != null && item.classRate != null && item.rate - item.classRate <= -10)
  if (behind.length) lines.push(`明显低于整体的知识点：${behind.map(item => `${item.name}（${percent(item.rate)}，整体 ${percent(item.classRate)}）`).join('、')}。`)
  const ahead = detail.knowledge.filter(item => item.answers >= detail.minimum && item.rate != null && item.classRate != null && item.rate - item.classRate >= 10)
  if (ahead.length) lines.push(`优于整体的知识点：${ahead.map(item => item.name).join('、')}。`)
  return lines
}
