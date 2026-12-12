import { expect, test } from '@playwright/test'
import { assignmentDetail, dashboard, knowledgeDetail, percent, type AnalyticsFacts } from '../src/app/analytics'
import { answerText } from '../src/app/format'
import { statusOption, type Palette } from '../src/views/teacher/analytics/charts'
import { buildCsv, buildReport } from '../src/views/teacher/analytics/report'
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
