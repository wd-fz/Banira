import { expect, test } from '@playwright/test'

test('full Python work survives the four interfaces and receives a server grade', async ({ page, context, playwright, baseURL }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const teacher = await playwright.request.newContext({ baseURL })
  async function post(path: string, data: object) {
    const { csrfToken } = await (await teacher.get('/api/v1/auth/csrf')).json()
    const response = await teacher.post('/api/v1' + path, { data, headers: { 'X-CSRF-Token': csrfToken } })
    expect(response.ok(), await response.text()).toBe(true)
    return response.json()
  }
  await post('/auth/login', { username: 'ai-browser-teacher', password: 'classroom-initial-2026' })
  const { id: classroom } = await post('/teacher/classes', { name: '完整编程验收' })
  const { credentials } = await post(`/teacher/classes/${classroom}/students`, {
    username: 'full-program-browser', displayName: '编程验收学生',
  })
  const { csrfToken } = await (await teacher.get('/api/v1/auth/csrf')).json()
  const imported = await teacher.post('/api/v1/teacher/homeworks/import', {
    headers: { 'X-CSRF-Token': csrfToken },
    multipart: { file: { name: 'programming.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
      schemaVersion: 2, renderer: 'native', title: '完整编程验收', questions: [{
        id: 'program', type: 'programming_full', content: '输入一个整数并输出它的平方。', starterCode: '', language: 'python',
        maxScoreUnits: 100, samples: [{ input: '4', output: '16' }],
        grading: { tests: [{ input: '41', output: '1681', scoreUnits: 100 }], referenceCode: 'print(1681) # PRIVATE_EXAMPLE' },
      }],
    })) } },
  })
  expect(imported.status(), await imported.text()).toBe(201)
  const { versionId } = await imported.json()
  const { id } = await post('/teacher/assignments', {
    versionId, classIds: [classroom], expectedAudienceCount: 1,
    deadlineLocal: new Date(Date.now() + 2 * 86_400_000).toISOString().slice(0, 16),
  })
  await teacher.dispose()

  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await page.goto('/login')
  await page.getByLabel('账号', { exact: true }).fill('full-program-browser')
  await page.getByLabel('密码', { exact: true }).fill(credentials[0].temporaryPassword)
  await button('登录').click()
  await page.getByLabel('初始密码', { exact: true }).fill(credentials[0].temporaryPassword)
  await page.getByLabel('新密码', { exact: true }).fill('fictional-programming-2026')
  await page.getByLabel('确认新密码', { exact: true }).fill('fictional-programming-2026')
  await button('保存新密码').click()
  await expect(page).toHaveURL(/\/student\/assignments$/)
  const path = `/student/assignments/${id}/work`
  await page.goto(path)
  const code = 'print(int(input()) ** 2)'
  await page.locator('.cm-content').fill(code)
  for (const [label, engine] of [['Miuix', 'miuix'], ['iOS', 'konsta']]) {
    await button('外观').click()
    await page.getByRole('dialog', { name: '外观' }).getByText(label!, { exact: true }).click()
    await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', engine!)
    await page.keyboard.press('Escape')
    await expect(page.locator('.cm-content')).toHaveText(code)
  }
  await button('保存草稿').click()
  await expect(page.locator('.draft-state')).toContainText('已保存')
  await page.goto('/lite.html#' + path)
  await expect(page.getByLabel('Python 代码')).toHaveValue(code)
  await expect(page.locator('link[rel="stylesheet"]')).toHaveCount(0)
  await page.getByText('试运行 Python', { exact: true }).click()
  await button('运行').click()
  await expect(page.getByText('与样例输出一致')).toBeVisible({ timeout: 35_000 })
  await expect(page.getByText('PRIVATE_EXAMPLE', { exact: false })).toHaveCount(0)
  await button('正式提交').click()
  const received = context.waitForEvent('response', response => response.url().endsWith('/submit'))
  await button('确认提交').click()
  const receipt = await received
  expect(receipt.status()).toBe(202)
  expect((await receipt.json()).totalScoreUnits).toBeNull()
  await expect.poll(async () => {
    const response = await page.request.get(`/api/v1/student/assignments/${id}/result`)
    return (await response.json()).totalScoreUnits
  }).toBe(100)
})
