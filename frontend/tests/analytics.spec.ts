import { expect, test } from '@playwright/test'
import { assignmentDetail, dashboard, knowledgeDetail, percent, type AnalyticsFacts } from '../src/app/analytics'
import { answerText } from '../src/app/format'
import { statusOption, type Palette } from '../src/views/teacher/analytics/charts'
import { buildCsv, buildReport } from '../src/views/teacher/analytics/report'
import { demoWarnings } from '../src/demo/analytics'
import examples from './fixtures/scoring.json' with { type: 'json' }

const day = '2026-01-01T00:00:00Z'
function facts(scores: (number | null)[], maximum = 10000): AnalyticsFacts {
  const people = scores.length ? scores : [null]
  return {
    generatedAt: day, classes: [{ id: 'a', name: '甲班', archived: false }],
    students: people.map((_, i) => ({ id: String(i), name: '学生' + i, username: 'student' + i, active: true })),
    questions: [{ key: 'q', type: 'programming_full', content: '平方', knowledge: ['计算'], maxUnits: maximum }],
    assignments: [{ id: 'task', title: '单元练习', publishedAt: day, deadlineAt: day, questions: [0] }],
    members: people.map((_, i) => [0, i]), recipients: people.map((_, i) => [0, i, 0]),
    submissions: scores.map((total, i) => [0, i, day, total == null ? 'PENDING_JUDGE' : 'GRADED', total]),
    answers: scores.map((total, i) => [i, 0, total]),
  }
}

for (const { maximum, scores, display, pass, excellent, bins } of examples) {
  test('score thresholds and exports for ' + JSON.stringify(scores) + '/' + maximum, () => {
    const board = dashboard(facts(scores, maximum))
    const detail = assignmentDetail(board, 'task')!
    for (const aggregate of [board.kpis, board.classes[0]!, detail.stat]) {
      expect(percent(aggregate.passRate)).toBe(percent(pass))
      expect(percent(aggregate.averageRate)).toBe(display)
    }
    for (const aggregate of [board.kpis, board.classes[0]!]) expect(percent(aggregate.excellentRate)).toBe(percent(excellent))
    expect(board.distribution.map(row => row.count)).toEqual(bins)
    expect(detail.distribution).toEqual(board.distribution)
    expect(percent(board.questions[0]!.rate)).toBe(display)
    expect(percent(board.knowledge[0]!.rate)).toBe(display)
    const report = buildReport(board, { title: '统计', scope: '甲班' })
    if (display !== '—') {
      expect(report).toContain(display)
      for (const kind of ['questions', 'knowledge'] as const) {
        expect(buildCsv(board, kind).split('\r\n')[1]!.split(',')).toContain(display.slice(0, -1))
      }
    }
  })
}

test('knowledge and assignment detail respect the classes frozen at publication', () => {
  const data = facts([5000])
  data.classes.push({ id: 'b', name: '乙班', archived: false })
  data.members.push([1, 0])
  const board = dashboard(data)
  expect(board.classes[1]!.submitted).toBe(0)
  expect(knowledgeDetail(board, '计算')!.byClass.map(x => x.id)).toEqual(['a'])
  expect(assignmentDetail(board, 'task')!.students[0]!.classNames).toBe('甲班')
  data.recipients.push([0, 0, 1])
  expect(dashboard(data).kpis.expected).toBe(1)
  const limited = dashboard(data, { classId: 'b' })
  expect(assignmentDetail(limited, 'task')!.byClass.map(x => x.id)).toEqual(['b'])
  expect(knowledgeDetail(limited, '计算')!.byClass.map(x => x.id)).toEqual(['b'])
})

test('answer summaries number missing and whitespace-only blank labels', () => {
  const blanks = [undefined, '', '   ', '自定义'].map((label, i) => ({ id: String(i), label }))
  expect(answerText({ id: 'q', type: 'fill_blank', content: '填写', maxScoreUnits: 100, blanks },
    { 0: '甲', 1: '乙', 2: '丙' })).toBe('第 1 空：甲\n第 2 空：乙\n第 3 空：丙\n自定义：未填写')
})

test('the completion chart counts each hand-in once, including pending judging', () => {
  const palette: Palette = { mint: 'green', blue: 'blue', gold: 'gold', border: 'gray', text: 'black',
    primary: 'indigo', error: 'red', muted: 'gray', surface: 'white' }
  for (const statuses of [
    ['PENDING_JUDGE', 'PENDING_JUDGE'], ['GRADED', 'PENDING_JUDGE'],
    ['PENDING_REVIEW', 'PENDING_JUDGE'], ['GRADED', 'GRADED'],
  ]) {
    const input = facts(statuses.map(s => s === 'GRADED' ? 8425 : null))
    input.submissions.forEach((row, i) => { row[3] = statuses[i]! })
    const detail = assignmentDetail(dashboard(input), 'task')!
    const option = statusOption(detail.students, palette)
    const [series] = option.series as [{ data: { name: string; value: number }[]; label: { formatter(): string } }]
    expect(series.label.formatter()).toBe('2 人')
    expect(series.data.reduce((sum, item) => sum + item.value, 0)).toBe(detail.stat.expected)
    for (const [key, label] of Object.entries({ GRADED: '已批改', PENDING_JUDGE: '判分中', PENDING_REVIEW: '待批改' })) {
      expect(series.data.find(row => row.name === label)?.value ?? 0).toBe(statuses.filter(s => s === key).length)
    }
  }
})

test('one miss or two blank answers are not grounds for a weak topic alert', () => {
  const data = facts([0])
  const once = dashboard(data)
  expect(once.attention).toHaveLength(0)
  expect(once.students[0]!.weakest).toEqual([])
  expect(once.knowledge[0]!.level).toBe('limited')
  data.assignments[0]!.questions.push(1, 2)
  data.questions.push({ ...data.questions[0]!, key: 'q2' }, { ...data.questions[0]!, key: 'q3' })
  data.answers.push([0, 1, 0], [0, 2, 0])
  data.unanswered = [1, 2]
  expect(dashboard(data).attention).toHaveLength(0)
  data.unanswered = []
  const weak = dashboard(data)
  expect(weak.attention[0]!.weakest).toEqual(['计算'])
  expect(weak.attention[0]!.reasons[0]).toContain('3 次作答')
  expect(buildReport(weak, { title: '讲评', scope: '全部班级' })).toContain('3 次作答')
  expect(dashboard(data, {}, { samples: 4, lowRate: 60, decline: 10, openDays: 7 }).attention).toHaveLength(0)
})

test('decline compares frozen classmates, ignoring common difficulty changes and counting overlaps only once', () => {
  const data = facts([9500, 8500, 9800])
  data.classes.push({ id: 'b', name: '乙班', archived: false })
  data.members.push([1, 0], [1, 2])
  data.recipients = [[0, 0, 0], [0, 1, 0], [0, 2, 1]]
  const date = '2026-01-08T00:00:00Z'
  data.generatedAt = date
  data.assignments.push({ ...data.assignments[0]!, publishedAt: date, deadlineAt: null, id: 'difficult' })
  data.recipients.push([1, 0, 0], [1, 1, 0], [1, 2, 1])
  data.submissions.push([1, 0, date, 'GRADED', 6500], [1, 1, date, 'GRADED', 5500], [1, 2, date, 'GRADED', 9800])
  const board = dashboard(data)
  expect(board.students.map(item => item.trend)).toEqual([0, 0, null])
  expect(board.attention).toHaveLength(0)
  data.submissions[3]![4] = 3500
  const focus = dashboard(data).attention
  expect(focus.map(item => item.id)).toEqual(['0'])
  expect(focus[0]!.trend).toBe(-15)
  expect(focus[0]!.reasons.join(' ')).toContain('前 1 份与后 1 份')
  expect(dashboard(data, {}, { samples: 3, lowRate: 60, decline: 20, openDays: 7 }).attention).toHaveLength(0)
  data.recipients.push([0, 0, 1])
  expect(dashboard(data).averages.get(0)).toBeCloseTo((95 + 85 + 98) / 3)
  expect(dashboard(data, { classId: 'a' }).averages.get(0)).toBe(90)
  expect(dashboard(data, { classId: 'unknown' }).students).toHaveLength(0)
  expect(dashboard(data, { from: '2026-01-07' }).attention).toHaveLength(0)
})

test('open ended assignments surface a private, evidence-based reminder after the configured age', () => {
  const data = facts([])
  data.assignments[0]!.deadlineAt = null
  data.generatedAt = '2026-01-07T23:59:59Z'
  expect(dashboard(data).attention).toHaveLength(0)
  data.generatedAt = '2026-01-08T00:00:00Z'
  const row = dashboard(data).attention[0]!
  expect(row.overdueOpen).toBe(1)
  expect(row.missing).toBe(0)
  expect(row.reasons[0]).toContain('7 天仍未交（已交 0 / 1 份）')
  expect(dashboard(data, {}, { samples: 3, lowRate: 60, decline: 10, openDays: 14 }).attention).toHaveLength(0)
  for (let i = 1; i < 3; i++) {
    data.assignments.push({ ...data.assignments[0]!, id: String(i) })
    data.recipients.push([i, 0, 0])
  }
  expect(dashboard(data).attention[0]!.priority).toBe('优先跟进')
  for (const item of data.assignments) item.stoppedAt = data.generatedAt
  expect(dashboard(data).attention).toHaveLength(0)
})

test('Pages warnings keep grade-wide denominators after class selection and count each task once', () => {
  const data = facts([0, 8000, 9500, null, null])
  data.classes.push({ id: 'b', name: '乙班', archived: false })
  data.members = [[0, 0], [0, 1], [1, 2], [1, 3], [1, 4]]
  data.recipients.push([0, 2, 1])
  data.submissions.pop()
  data.answers.pop()
  const rooms = data.classes.map(item => ({ ...item, grade: '高二', memberCount: 0 }))
  const board = demoWarnings(data, rooms, { kind: '' })
  expect(board.counts).toEqual({ average: 1, completion: 1, both: 0, total: 2 })
  expect(board.cohorts).toEqual([{ grade: '高二', students: 5, averageCount: 3, completionCount: 5 }])
  const scoped = demoWarnings(data, rooms, { classId: 'b', kind: '' })
  expect(scoped.cohorts).toEqual(board.cohorts)
  expect(scoped.rows.items).toMatchObject([{ id: '4', submitted: 0, assigned: 1, average: null, lowCompletion: true }])
  expect(demoWarnings(data, rooms, { kind: 'average' }).rows.items).toMatchObject([{ id: '0', average: 0, graded: 1 }])
  expect(demoWarnings(data, rooms, { kind: 'both' }).rows.items).toEqual([])
  expect(demoWarnings(data, rooms, { kind: '', to: '2020-01-01' }).rows.items).toEqual([])
})
