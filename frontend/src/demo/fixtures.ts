import sample from '../../../examples/native-hwf.json'
import type { Answer, Answers, ClassSummary, Grade, GradeReview, Question, Student, Viewer } from '../app/models'

export const studentId = 'demo-student'
export const personas: Record<Viewer['role'], Viewer> = {
  student: { id: studentId, role: 'student', displayName: '林小满', username: 'demo-student' },
  teacher: { id: 'demo-teacher', role: 'teacher', displayName: '林老师', username: 'demo-teacher' },
}

export const classInfo: ClassSummary[] = [
  { id: 'class-1', name: '高一 1 班', grade: '高一', memberCount: 3 },
  { id: 'class-2', name: '高一 2 班', grade: '高一', memberCount: 2 },
]

function learner(id: string, displayName: string): Student {
  return { id, username: id, displayName, active: true, managed: true }
}

export const rosters: Record<string, Student[]> = {
  'class-1': [learner(studentId, personas.student.displayName), learner('demo-02', '周知夏'), learner('demo-03', '许星禾')],
  'class-2': [learner('demo-04', '陈时雨'), learner('demo-05', '吴悦宁')],
}

export const sampleTitle = sample.title
export const sampleDescription = sample.description
export const questions = sample.questions.map(({ grading: _grading, ...question }) => question) as Question[]
export const sampleGrades = Object.fromEntries(sample.questions.flatMap(question => question.grading ? [[question.id, question.grading]] : []))
export const exampleAnswers: Answers = {
  output: 'a',
  types: ['a', 'b'],
  strings: false,
  length: { length: 'len', text: 'str' },
  variable: '变量可以保存当前分数，让程序之后继续使用它。',
  algorithm: '先读取课表，再比较当前时间与开课时间，临近时发出提醒。',
}

function gradeQuestion(question: Question, answer: Answer): GradeReview {
  const rule = sample.questions.find(item => item.id === question.id)?.grading
  if (!rule) return { question, answer, editable: true, scoreUnits: null }
  let scoreUnits = 0
  if (rule.answer !== undefined) {
    scoreUnits = answer === rule.answer ? question.maxScoreUnits : 0
  } else if (rule.answers && Array.isArray(answer)) {
    const matches = answer.length === rule.answers.length && rule.answers.every(option => answer.includes(option))
    scoreUnits = matches ? question.maxScoreUnits : 0
  } else if (rule.blanks && answer && typeof answer === 'object' && !Array.isArray(answer)) {
    for (const [id, blank] of Object.entries(rule.blanks)) {
      if (blank && blank.accepted.some(option => option === answer[id]?.trim())) scoreUnits += blank.scoreUnits
    }
  }
  return { question, answer, editable: false, scoreUnits }
}

export function score(answers: GradeReview[]): Grade['score'] {
  const objective = answers.filter(item => !item.editable)
  return {
    objectiveScoreUnits: objective.reduce((sum, item) => sum + (item.scoreUnits ?? 0), 0),
    objectiveMaxUnits: objective.reduce((sum, item) => sum + item.question.maxScoreUnits, 0),
    totalScoreUnits: answers.some(item => item.scoreUnits == null)
      ? null : answers.reduce((sum, item) => sum + (item.scoreUnits ?? 0), 0),
    maxScoreUnits: answers.reduce((sum, item) => sum + item.question.maxScoreUnits, 0),
  }
}

export function buildReview(id: string, title: string, answers: Answers, submittedAt: string, complete = false): Grade {
  const responses = questions.map(question => gradeQuestion(question, answers[question.id] ?? null))
  if (complete) {
    for (const response of responses.filter(item => item.editable)) {
      response.scoreUnits = response.question.maxScoreUnits * 0.8
      response.feedback = '思路清楚，可以再补充一个具体例子。'
    }
  }
  return {
    id: `review-${id}`,
    assignmentId: id,
    assignmentTitle: title,
    studentName: personas.student.displayName,
    submittedAt,
    revision: complete ? 1 : 0,
    score: score(responses),
    answers: responses,
  }
}
