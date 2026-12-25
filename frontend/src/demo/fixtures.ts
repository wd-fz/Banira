import sample from '../../../examples/native-hwf.json' with { type: 'json' }
import type { Answer, Answers, AnswerReview, ClassSummary, Grade, GradeReview, ProgramTest, Question, SchoolRole, Student, Viewer } from '../app/models'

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

function gradeQuestion(question: Question, answer: Answer): GradeReview {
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
    for (const [id, blank] of Object.entries(rule.blanks)) if (blanks[id]) scoreUnits += blank.scoreUnits
    if (question.type === 'programming') {
      // The demo has no server sandbox: a program passes its hidden tests when every blank is right.
      const passed = Object.values(blanks).every(Boolean)
      const tests = rule.tests ?? []
      if (passed) scoreUnits += tests.reduce((sum, test) => sum + test.scoreUnits, 0)
      return { question, answer, editable: true, scoreUnits, tests,
        detail: { blanks, tests: tests.map(() => ({ passed, status: passed ? 'ok' as const : 'error' as const })) } }
    }
  }
  return { question, answer, editable: false, scoreUnits }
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
export function studentView({ editable: _editable, detail, tests: _tests, solution: _solution, accepted: _accepted, ...entry }: GradeReview, closed = false): AnswerReview {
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

export function buildReview(id: string, title: string, answers: Answers, submittedAt: string, complete = false): Grade {
  const responses = questions.map(question => {
    const entry = gradeQuestion(question, answers[question.id] ?? null)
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
