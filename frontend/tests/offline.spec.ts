import { expect, test } from '@playwright/test'

test.use({ serviceWorkers: 'allow' })

test('offline shell and personal drafts keep private API out of the service worker cache', async ({ browser, page, context, baseURL }) => {
  const teacher = await browser.newContext({ baseURL, serviceWorkers: 'block' })
  const request = teacher.request
  const csrf = async () => (await (await request.get('/api/v1/auth/csrf')).json()).csrfToken as string
  const post = async (path: string, data: object) => {
    const response = await request.post('/api/v1' + path, { data, headers: { 'X-CSRF-Token': await csrf() } })
    expect(response.ok(), await response.text()).toBe(true)
    return response.json()
  }
  await post('/auth/login', { username: 'offline-teacher', password: 'classroom-initial-2026' })
  const group = await post('/teacher/classes', { name: '断网测试班' })
  const { credentials } = await post('/teacher/classes/' + group.id + '/students', { username: 'offline-student', displayName: '测试学生' })
  const assignment = {
    schemaVersion: 1, renderer: 'native', title: '断网练习', questions: [
      { id: 'sample', type: 'true_false', content: '断网期间仍可以作答。', maxScoreUnits: 100, grading: { answer: true } },
    ],
  }
  const imported = await request.post('/api/v1/teacher/homeworks/import', {
    headers: { 'X-CSRF-Token': await csrf() },
    multipart: { file: { name: 'offline.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(assignment)) } },
  })
  expect(imported.status(), await imported.text()).toBe(201)
  const versions = await imported.json()
  const published = await post('/teacher/assignments', {
    versionId: versions.versionId, classIds: [group.id],
    deadlineLocal: new Date(Date.now() + 2 * 86_400_000).toISOString().slice(0, 16), expectedAudienceCount: 1,
  })
  await teacher.close()

  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await page.goto('/login')
  await page.getByLabel('账号', { exact: true }).fill('offline-student')
  await page.getByLabel('密码', { exact: true }).fill(credentials[0].temporaryPassword)
  await button('登录').click()
  await page.getByLabel('初始密码', { exact: true }).fill(credentials[0].temporaryPassword)
  await page.getByLabel('新密码', { exact: true }).fill('fictional-offline-2026')
  await page.getByLabel('确认新密码', { exact: true }).fill('fictional-offline-2026')
  await button('保存新密码').click()
  await expect(page.getByRole('link', { name: '断网练习', exact: true })).toBeVisible()
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true))
  await page.goto('/student/assignments/' + published.id + '/work')
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true)
  await page.getByRole('radio', { name: '正确', exact: true }).waitFor()
  await context.setOffline(true)
  await expect(button('正式提交')).toBeDisabled()
  await page.getByRole('radio', { name: '正确', exact: true }).check()
  expect(await page.evaluate(async () => (await indexedDB.databases()).map(database => database.name))).not.toContain('banira-personal-drafts')
  await context.setOffline(false)
  await expect(page.locator('.draft-state')).toContainText('已保存')
  await page.goto('/settings')
  const optIn = page.getByLabel('在这台个人设备上保留草稿')
  await optIn.check()
  await expect(optIn).toBeEnabled()
  await expect(optIn).toBeChecked()
  await page.goto('/student/assignments/' + published.id + '/work')
  await expect(page.getByRole('radio', { name: '正确', exact: true })).toBeChecked()
  await context.setOffline(true)
  await page.getByRole('radio', { name: '错误', exact: true }).check()
  const storedDrafts = (tab: typeof page) => tab.evaluate(async () => {
    const name = 'banira-personal-drafts'
    if (!(await indexedDB.databases()).some(db => db.name === name)) return []
    return new Promise<unknown[]>((resolve, reject) => {
      const request = indexedDB.open(name, 1)
      request.onerror = () => reject(request.error)
      request.onsuccess = () => {
        const database = request.result
        const tx = database.transaction('drafts', 'readonly')
        const entries = tx.objectStore('drafts').getAll()
        tx.oncomplete = () => {
          database.close()
          resolve(entries.result.map(row => row.answers.sample))
        }
        tx.onerror = () => reject(tx.error)
      }
    })
  })
  await expect.poll(() => storedDrafts(page)).toEqual([false])
  const cached = await page.evaluate(async () => (await Promise.all((await caches.keys()).map(async key =>
    (await (await caches.open(key)).keys()).map(request => request.url),
  ))).flat())
  expect(cached.every(url => !/\/api\/|\/work\//.test(new URL(url).pathname))).toBe(true)
  const shell = await context.newPage()
  await shell.goto('/student/assignments')
  await expect(shell.getByRole('heading', { name: 'Banira 暂时离线' })).toBeVisible()
  await shell.close()
  await page.close()
  await context.setOffline(false)
  const reopened = await context.newPage()
  await reopened.goto('/student/assignments/' + published.id + '/work')
  await expect(reopened.getByRole('radio', { name: '错误', exact: true })).toBeChecked()
  await reopened.evaluate(() => {
    sessionStorage.setItem('banira.draft.fixture.old', '{')
    sessionStorage.setItem('banira.draft.fixture.stale', '{}')
  })
  await reopened.getByRole('button', { name: '退出登录', exact: true }).click()
  await reopened.getByRole('dialog', { name: '退出登录？' }).getByRole('button', { name: '退出登录', exact: true }).click()
  await expect(reopened.getByLabel('账号', { exact: true })).toBeVisible()
  expect(await storedDrafts(reopened)).toEqual([])
  expect(await reopened.evaluate(() => Object.keys(sessionStorage).filter(key => key.startsWith('banira.draft.')))).toEqual([])
  await reopened.getByLabel('账号', { exact: true }).fill('ai-browser-student')
  await reopened.getByLabel('密码', { exact: true }).fill('classroom-initial-2026')
  await reopened.getByRole('button', { name: '登录', exact: true }).click()
  await expect(reopened.getByRole('heading', { name: '我的作业' })).toBeVisible()
  expect(await storedDrafts(reopened)).toEqual([])
  await reopened.goto('/student/assignments/' + published.id + '/work')
  await expect(reopened.getByRole('radio', { name: '错误', exact: true })).toHaveCount(0)
})
