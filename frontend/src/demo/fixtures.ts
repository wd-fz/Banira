import sample from '../../../examples/native-hwf.json' with { type: 'json' }
import type { Answer, Answers, AnswerReview, ClassSummary, Grade, GradeReview, ProgramCheck, ProgramTest, Question, SchoolRole, Student, Viewer } from '../app/models'
import { answerText, hasAnswer } from '../app/format'
import { firstDifference } from '../ui/python/trial'

export const studentId = 'demo-student'
export const personas: Record<SchoolRole, Viewer> = {
  student: { id: studentId, role: 'student', displayName: '林小满', username: 'demo-student' },
  teacher: { id: 'demo-teacher', role: 'teacher', displayName: '林老师', username: 'demo-teacher' },
}

export const classInfo: ClassSummary[] = [
  { id: 'class-1', name: '高一 1 班', grade: '高一', memberCount: 3 },
  { id: 'class-2', name: '高一 2 班', grade: '高一', memberCount: 2 },
]

function learner(id: string, displayName: string): Student {
  return { id, username: id, displayName, active: true, managed: true, canReactivate: false }
}

export const rosters: Record<string, Student[]> = {
  'class-1': [learner(studentId, personas.student.displayName), learner('demo-02', '周知夏'), learner('demo-03', '许星禾')],
  'class-2': [learner('demo-04', '陈时雨'), learner('demo-05', '吴悦宁')],
}

export const sampleTitle = sample.title
export const sampleDescription = sample.description
export const questions = sample.questions.map(({ grading: _grading, explanation: _explanation, knowledgePoints: _knowledge, ...question }) => question) as Question[]
export const sampleKnowledge: Record<string, string[]> = Object.fromEntries(sample.questions.map(question => [question.id, [...(question.knowledgePoints ?? [])]]))
export const sampleExplanations = Object.fromEntries(sample.questions.flatMap(question => 'explanation' in question && question.explanation ? [[question.id, question.explanation]] : []))
export const sampleGrades = Object.fromEntries(sample.questions.flatMap(question => question.grading ? [[question.id, question.grading]] : []))
export const exampleAnswers: Answers = {
  output: 'a',
  types: ['a', 'b'],
  strings: false,
  length: { length: 'len', text: 'str' },
  sum: { start: '1', step: 'i' },
  pass: { compare: '>', other: "'不及格'" },
}

interface BlankRule { accepted: string[]; scoreUnits: number; trim?: boolean; caseSensitive?: boolean; ignoreSpaces?: boolean }
function blankMatches(rule: BlankRule, given = '') {
  const normalize = (text: string) => {
    let value = rule.trim === false ? text : text.trim()
    if (rule.ignoreSpaces) value = value.replace(/\s+/g, '')
    return rule.caseSensitive === false ? value.toLowerCase() : value
  }
  return Boolean(given.trim()) && rule.accepted.some(option => normalize(option) === normalize(given))
}

export type DemoChecks = Record<string, ProgramCheck['tests']>

// The pre-existing sample submission has two correct sums and misses the boundary score of 60.
export const exampleChecks: DemoChecks = {
  sum: [{ passed: true, status: 'ok' }, { passed: true, status: 'ok' }],
  pass: [{ passed: true, status: 'ok' }, { passed: true, status: 'ok' }, { passed: false, status: 'ok' }],
}

/** Pages has no grading server. Run submitted programs in the same isolated runner as trial runs. */
export async function runDemoTests(answers: Answers, ids: string[]): Promise<DemoChecks | undefined> {
  const checks: DemoChecks = {}
  for (const question of questions) {
    if (question.type !== 'programming' || !ids.includes(question.id)) continue
    const tests = (sampleGrades[question.id] as { tests?: ProgramTest[] })?.tests
    const answer = answers[question.id]
    if (!tests?.length || !hasAnswer(question, answer)) continue
    const code = answerText(question, answer)
    const { isolatedRun } = await import('../ui/python/programRunner')
    const results: ProgramCheck['tests'] = []
    for (const test of tests) {
      const { status, stdout, stderr } = await isolatedRun('micropython', new AbortController().signal, {
        code, stdin: test.input ?? '', ignorePrompts: !!question.ignoreInputPrompts,
      })
      if (status === 'unavailable') return undefined
      results.push({ status, passed: status === 'ok' && !firstDifference(stdout, test.output), stdout, stderr })
    }
    checks[question.id] = results
  }
  return checks
}

function gradeQuestion(question: Question, answer: Answer, checks?: ProgramCheck['tests']): GradeReview {
  const rule = sample.questions.find(item => item.id === question.id)?.grading as
    | { answer?: unknown; answers?: string[]; blanks?: Record<string, BlankRule>; tests?: ProgramTest[] }
    | undefined
  if (!rule) return { question, answer, editable: true, scoreUnits: null }
  let scoreUnits = 0
  const filled = answer && typeof answer === 'object' && !Array.isArray(answer) ? answer : {}
  if (rule.answer !== undefined) {
    scoreUnits = answer === rule.answer ? question.maxScoreUnits : 0
  } else if (rule.answers && Array.isArray(answer)) {
    const matches = answer.length === rule.answers.length && rule.answers.every(option => answer.includes(option))
    scoreUnits = matches ? question.maxScoreUnits : 0
  } else if (rule.blanks) {
    const blanks = Object.fromEntries(Object.entries(rule.blanks).map(([id, blank]) => [id, blankMatches(blank, filled[id])]))
    if (question.type === 'programming' && rule.tests?.length) {
      const tests = checks ?? rule.tests.map(() => ({ passed: false, status: 'skipped' as const }))
      scoreUnits = Math.round(question.maxScoreUnits * tests.filter(test => test.passed).length / tests.length)
      return { question, answer, editable: true, scoreUnits, tests: rule.tests, detail: { blanks, tests, autoScoreUnits: scoreUnits } }
    }
    for (const [id, blank] of Object.entries(rule.blanks)) if (blanks[id]) scoreUnits += blank.scoreUnits
  }
  return { question, answer, editable: question.type === 'programming', scoreUnits }
}

/** The standard answer, shaped like a student's answer. */
function solution(question: Question): Answer | undefined {
  const rule = sampleGrades[question.id] as { answer?: Answer; answers?: string[]; blanks?: Record<string, BlankRule> } | undefined
  if (!rule) return undefined
  if (rule.answer !== undefined) return rule.answer
  if (rule.answers) return rule.answers
  if (rule.blanks) return Object.fromEntries(Object.entries(rule.blanks).map(([id, blank]) => [id, blank.accepted[0] ?? '']))
  return undefined
}

/**
 * Keep teacher-only answer keys and diagnostics out of the rendered student view.
 */
export function studentView({ editable: _editable, manuallyGraded: _manual, detail, tests: _tests, solution: _solution, accepted: _accepted, ...entry }: GradeReview, closed = false): AnswerReview {
  const view: AnswerReview = detail ? { ...entry, tests: { passed: detail.tests.filter(test => test.passed).length, total: detail.tests.length } } : { ...entry }
  if (closed) {
    const standard = solution(entry.question)
    const explanation = (sample.questions.find(item => item.id === entry.question.id) as { explanation?: string } | undefined)?.explanation
    if (standard !== undefined) view.solution = standard
    if (explanation) view.explanation = explanation
  }
  return view
}

export function score(answers: GradeReview[]): Grade['score'] {
  const objective = answers.filter(item => !item.editable || item.question.type === 'programming')
  return {
    objectiveScoreUnits: objective.reduce((sum, item) => sum + (item.scoreUnits ?? 0), 0),
    objectiveMaxUnits: objective.reduce((sum, item) => sum + item.question.maxScoreUnits, 0),
    totalScoreUnits: answers.some(item => item.scoreUnits == null)
      ? null : answers.reduce((sum, item) => sum + (item.scoreUnits ?? 0), 0),
    maxScoreUnits: answers.reduce((sum, item) => sum + item.question.maxScoreUnits, 0),
  }
}

export function buildReview(id: string, title: string, answers: Answers, submittedAt: string, checks: DemoChecks = {}, complete = false): Grade {
  const responses = questions.map(question => {
    const entry = gradeQuestion(question, answers[question.id] ?? null, checks[question.id])
    const rule = sampleGrades[question.id] as { blanks?: Record<string, BlankRule> } | undefined
    const answer = entry.answer
    const filled = answer && typeof answer === 'object' && !Array.isArray(answer) ? answer : {}
    if (rule?.blanks) {
      entry.blankMatches = Object.fromEntries(Object.entries(rule.blanks).map(([key, part]) => [key, blankMatches(part, filled[key])]))
      entry.accepted = Object.fromEntries(Object.entries(rule.blanks).map(([key, part]) => [key, part.accepted]))
    }
    entry.solution = solution(question)
    return entry
  })
  if (complete) {
    for (const response of responses.filter(item => item.editable && item.scoreUnits == null)) {
      response.scoreUnits = response.question.maxScoreUnits * 0.8
      response.feedback = '思路清楚，可以再补充一个具体例子。'
    }
  }
  return {
    id: `review-${id}`,
    draftVersionId: null,
    assignmentId: id,
    assignmentTitle: title,
    studentName: personas.student.displayName, studentId, username: personas.student.username,
    classLabel: classInfo[0]!.name, nextId: null, previousId: null,
    submittedAt,
    revision: complete ? 1 : 0,
    score: score(responses),
    answers: responses,
  }
}
