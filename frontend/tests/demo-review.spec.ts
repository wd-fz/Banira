import { expect, test } from '@playwright/test'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createDemoController } from '../src/demo/controller'
import { type DemoChecks, exampleAnswers, exampleChecks } from '../src/demo/fixtures'

function demo() {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/student/review', name: 'student-review', component: {} }] })
  // This Node test exercises recommendations from recorded verdicts. The Pages browser test
  // runs Python in the iframe and checks its score independently.
  const verdicts: DemoChecks[] = []
  const { controller } = createDemoController(router, async () => verdicts.shift())
  const review = () => {
    const page = controller.pages!['student-review']!(router.currentRoute.value)
    if (page.status !== 'ready') throw new Error('Demo review is unavailable')
    return page.data
  }
  const counts = () => Object.fromEntries(review().recommendations.map(({ topic, sampleSize, missed }) => [topic, [sampleSize, missed]]))
  return { controller, counts, review, router, verdicts }
}

test('demo recommendations count graded answer instances, not template questions', async () => {
  const { controller, counts, review } = demo()
  // Two completed copies of the same homework have the same programming mistake.
  expect(counts()).toMatchObject({ 条件分支: [2, 2], 比较运算: [2, 2], 输入输出: [6, 2] })
  const wrong = review().items.items.filter(item => item.question.id === 'pass')
  expect(wrong).toHaveLength(2)
  expect((await controller.execute!({ type: 'review:mark', id: wrong[0]!.id, state: 'MASTERED' })).ok).toBe(true)
  // Mastering a miss removes it from the numerator but keeps its graded observation.
  expect(counts()).toMatchObject({ 条件分支: [2, 1], 比较运算: [2, 1], 输入输出: [6, 1] })
  expect((await controller.execute!({ type: 'review:mark', id: wrong[1]!.id, state: 'MASTERED' })).ok).toBe(true)
  expect(counts()).toEqual({})
  expect((await controller.execute!({ type: 'review:mark', id: wrong[1]!.id, state: 'NEW' })).ok).toBe(true)
  expect((await controller.execute!({ type: 'review:mark', id: wrong[0]!.id, state: 'NEW' })).ok).toBe(true)
  expect(counts()).toMatchObject({ 条件分支: [2, 2], 比较运算: [2, 2], 输入输出: [6, 2] })
})

test('demo counts newly graded correct answers but not drafts or withheld answers', async () => {
  const { controller, counts, router, verdicts } = demo()
  verdicts.push({ ...exampleChecks, pass: exampleChecks.pass!.map(test => ({ ...test, passed: true })) }, exampleChecks)
  const correct = { ...exampleAnswers, pass: { compare: '>=', other: '"不及格"' } }
  for (const [id, answer] of Object.entries(correct)) controller.setAnswer!('python-basics', id, answer)
  expect(counts()).toMatchObject({ 条件分支: [2, 2], 比较运算: [2, 2], 输入输出: [6, 2] })
  expect((await controller.execute!({ type: 'submit', assignmentId: 'python-basics' })).ok).toBe(true)
  expect(counts()).toMatchObject({ 条件分支: [3, 2], 比较运算: [3, 2], 输入输出: [9, 2] })

  const deadlineLocal = new Date(Date.now() + 2 * 86400000 + 8 * 3600000).toISOString().slice(0, 16)
  expect((await controller.execute!({ type: 'publish:confirm', title: '延迟公开测试', versionId: 'python-v1', classIds: ['class-1'],
    expectedAudienceCount: 3, deadlineLocal, solutionPolicy: 'deadline', allowRetry: false })).ok).toBe(true)
  const assignments = controller.pages!['student-assignments']!(router.currentRoute.value)
  if (assignments.status !== 'ready') throw new Error('Demo assignments are unavailable')
  const delayed = assignments.data.assignments.items.find(item => item.title === '延迟公开测试')!
  for (const [id, answer] of Object.entries(exampleAnswers)) controller.setAnswer!(delayed.id, id, answer)
  expect((await controller.execute!({ type: 'submit', assignmentId: delayed.id })).ok).toBe(true)
  expect(counts()).toMatchObject({ 条件分支: [3, 2], 比较运算: [3, 2], 输入输出: [9, 2] })
})
