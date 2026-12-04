import { expect, test, type Page } from '@playwright/test'

async function storedAnswers(page: Page) {
  return page.evaluate(async () => {
    const name = 'banira-personal-drafts'
    if (!(await indexedDB.databases()).some(item => item.name === name)) return []
    return new Promise<boolean[]>((resolve, reject) => {
      const request = indexedDB.open(name)
      request.onerror = () => reject(request.error)
      request.onsuccess = () => {
        const database = request.result
        const tx = database.transaction('drafts')
        const rows = tx.objectStore('drafts').getAll()
        tx.oncomplete = () => {
          database.close()
          resolve(rows.result.map(row => row.answers.flag as boolean).sort())
        }
        tx.onerror = () => reject(tx.error)
      }
    })
  })
}

test('independent offline tabs keep both drafts and detect the conflict on reconnect', async ({ page, context, playwright, baseURL }) => {
  const teacher = await playwright.request.newContext({ baseURL })
  const tokens = async () => ({ 'X-CSRF-Token': (await (await teacher.get('/api/v1/auth/csrf')).json()).csrfToken })
  async function post(path: string, data: object) {
    const response = await teacher.post('/api/v1' + path, { headers: await tokens(), data })
    expect(response.ok(), await response.text()).toBe(true)
    return response.json()
  }
  await post('/auth/login', { username: 'offline-teacher', password: 'classroom-initial-2026' })
  const { id: classroom } = await post('/teacher/classes', { name: '离线多窗口测试' })
  const { credentials } = await post(`/teacher/classes/${classroom}/students`, {
    username: 'offline-tabs-student', displayName: '合成测试学生',
  })
  const imported = await teacher.post('/api/v1/teacher/homeworks/import', {
    headers: await tokens(),
    multipart: { file: { name: 'offline-tabs.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
      schemaVersion: 1, renderer: 'native', title: '多窗口判断', questions: [{
        id: 'flag', type: 'true_false', content: '这是独立的一份草稿。', maxScoreUnits: 100, grading: { answer: true },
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

  const password = credentials[0].temporaryPassword as string
  await page.goto('/login')
  await page.getByLabel('账号', { exact: true }).fill('offline-tabs-student')
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.getByLabel('初始密码', { exact: true }).fill(password)
  await page.getByLabel('新密码', { exact: true }).fill('fictional-tablet-tabs')
  await page.getByLabel('确认新密码', { exact: true }).fill('fictional-tablet-tabs')
  await page.getByRole('button', { name: '保存新密码' }).click()
  await expect(page).toHaveURL(/\/student\/assignments$/)
  await page.goto('/settings')
  const optIn = page.getByLabel('在这台个人设备上保留草稿')
  await optIn.check()
  await expect(optIn).toBeEnabled()
  await expect(optIn).toBeChecked()
  const work = `/student/assignments/${id}/work`
  const second = await context.newPage()
  const tabs = [page, second]
  for (const tab of tabs) {
    await tab.goto(work)
    await expect(tab.getByRole('radio', { name: '正确', exact: true })).toBeVisible()
  }
  let release!: () => void
  const unblocked = new Promise<void>(resolve => { release = resolve })
  for (const tab of tabs) {
    await tab.route('**/api/v1/auth/me', async route => {
      await unblocked
      await route.continue()
    })
  }
  try {
    await context.setOffline(true)
    await page.getByRole('radio', { name: '正确', exact: true }).check()
    await second.getByRole('radio', { name: '错误', exact: true }).check()
    await expect.poll(() => storedAnswers(page)).toEqual([false, true])
    await context.setOffline(false)
    const reopened = await context.newPage()
    await reopened.goto('/lite.html#' + work)
    const recovery = reopened.getByRole('region', { name: '选择本机草稿' })
    await expect(recovery).toBeVisible()
    await recovery.locator('summary').nth(0).click()
    await recovery.locator('summary').nth(1).click()
    await expect(recovery.locator('li').filter({ hasText: /^正确$/ })).toBeVisible()
    await expect(recovery.locator('li').filter({ hasText: /^错误$/ })).toBeVisible()
    await expect(reopened.getByRole('button', { name: '正式提交' })).toHaveCount(0)
    await reopened.close()
  } finally {
    release()
  }

  await expect.poll(async () => (await Promise.all(tabs.map(tab => tab.locator('.draft-state').innerText())))
    .map(text => text.includes('冲突') ? 'conflict' : text.includes('已保存') ? 'saved' : text).sort())
    .toEqual(['conflict', 'saved'])
  const losingTab = (await page.locator('.draft-state').innerText()).includes('冲突') ? page : second
  await losingTab.getByRole('button', { name: '处理冲突', exact: true }).click()
  await expect(losingTab.getByRole('dialog', { name: '选择保留的草稿' })).toContainText('服务端')
})
