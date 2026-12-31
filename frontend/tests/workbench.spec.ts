import { expect, request, test, type APIRequestContext, type Page } from '@playwright/test'

const password = 'classroom-initial-2026'

async function call(api: APIRequestContext, path: string, data: object, method = 'POST') {
  const { csrfToken } = await (await api.get('/api/v1/auth/csrf')).json()
  const response = await api.fetch('/api/v1' + path, { method, data, headers: { 'X-CSRF-Token': csrfToken } })
  expect(response.ok(), await response.text()).toBe(true)
  return response.json()
}

/** A class with one student who has the given questions as homework without a deadline. */
async function assign(baseURL: string | undefined, username: string, questions: object[]) {
  const teacher = await request.newContext({ baseURL })
  await call(teacher, '/auth/login', { username: 'trial-teacher', password })
  const { id: classroom } = await call(teacher, '/teacher/classes', { name: username })
  const { credentials } = await call(teacher, `/teacher/classes/${classroom}/students`, { username, displayName: '虚构学生' })
  const { csrfToken } = await (await teacher.get('/api/v1/auth/csrf')).json()
  const imported = await teacher.post('/api/v1/teacher/homeworks/import', {
    headers: { 'X-CSRF-Token': csrfToken },
    multipart: { file: { name: 'homework.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
      schemaVersion: 2, renderer: 'native', title: '工作台验收', questions,
    })) } },
  })
  expect(imported.status(), await imported.text()).toBe(201)
  const { versionId } = await imported.json()
  const { id } = await call(teacher, '/teacher/assignments', { versionId, classIds: [classroom], expectedAudienceCount: 1 })
  await teacher.dispose()
  return { id: id as string, password: credentials[0].temporaryPassword as string }
}

const signIn = (page: Page, username: string, secret = password) => call(page.request, '/auth/login', { username, password: secret })
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })

test('the question bank can be filtered and the form follows the browser history', async ({ page }) => {
  await signIn(page, 'trial-teacher')
  for (const [chapter, content] of [['第一章', '变量名可以以数字开头。'], ['第二章', '循环体要缩进。']]) {
    await call(page.request, '/teacher/question-bank', {
      chapter, difficulty: 2, question: { id: 'bank', type: 'true_false', content, maxScoreUnits: 100, grading: { answer: true } },
    })
  }
  await page.goto('/teacher/question-bank')
  const rows = page.locator('.row-list li')
  await expect(rows).toHaveCount(2)
  const search = page.getByRole('search')
  await search.getByLabel('题干关键字').fill('循环')
  await button(page, '搜索题库').click()
  await expect(rows).toHaveCount(1)
  await expect(rows).toContainText('循环体要缩进。')
  await page.goBack()
  await expect(rows).toHaveCount(2)
  await expect(search.getByLabel('题干关键字')).toHaveValue('')
})

test('the appearance dialog closes while the choice is still being saved', async ({ page }) => {
  await signIn(page, 'trial-teacher')
  await page.goto('/teacher/question-bank')
  let release!: () => void
  const held = new Promise<void>(resolve => { release = resolve })
  await page.route('**/me/preferences', async route => { await held; await route.continue() })
  await button(page, '外观').click()
  const dialog = page.getByRole('dialog', { name: '外观' })
  await dialog.getByText('深色', { exact: true }).click()
  await expect(page.locator('.banira')).toHaveAttribute('data-theme', 'dark')
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  const saved = page.waitForResponse('**/me/preferences')
  release()
  expect((await saved).ok()).toBe(true)
})

test('link buttons keep their address in both styled interfaces', async ({ page, baseURL }) => {
  const { id, password } = await assign(baseURL, 'link-buttons', [
    { id: 'a', type: 'true_false', content: '对吗？', maxScoreUnits: 100, grading: { answer: true } },
  ])
  await signIn(page, 'link-buttons', password)
  const appearance = await (await page.request.get('/api/v1/me/preferences')).json()
  for (const uiEngine of ['md3e', 'miuix']) {
    await call(page.request, '/me/preferences', { ...appearance, uiEngine }, 'PUT')
    await page.goto('/student/assignments')
    await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', uiEngine, { timeout: 15_000 })
    const link = page.locator('.assignment-action').first()
    await expect(link).toHaveAttribute('href', `/student/assignments/${id}/work`)
    await link.press('Enter')
    await expect(page).toHaveURL(new RegExp(`/${id}/work$`))
  }
})

test('long papers keep the current question visible after a jump, a resize and a keyboard step', async ({ page, baseURL }) => {
  const questions = Array.from({ length: 60 }, (_, index) => ({
    id: 'q' + index, type: 'true_false', maxScoreUnits: 100, grading: { answer: true },
    content: `判断第 ${index + 1} 个说法` + (index >= 45 ? '。下面是一段需要滚动阅读的题干'.repeat(14) : ''),
  }))
  const { id, password } = await assign(baseURL, 'long-paper', questions)
  await signIn(page, 'long-paper', password)
  const appearance = await (await page.request.get('/api/v1/me/preferences')).json()
  await page.emulateMedia({ reducedMotion: 'reduce' })

  for (const uiEngine of ['md3e', 'miuix']) {
    await call(page.request, '/me/preferences', { ...appearance, uiEngine, fontScale: 125 }, 'PUT')
    await page.setViewportSize({ width: 390, height: 740 })
    await page.goto(`/student/assignments/${id}/work`)
    await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', uiEngine, { timeout: 15_000 })
    const trigger = page.getByRole('button', { name: /答题卡/ })
    const grid = page.getByRole('navigation', { name: '题号导航' })
    const current = grid.locator('[aria-current="step"]')
    const title = page.locator('#question-title')
    await trigger.click()
    await grid.getByRole('button', { name: /^第 46 题，/ }).press('Enter')
    await expect(title).toBeFocused()
    await page.setViewportSize({ width: 320, height: 612 })
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
    await button(page, '下一题').press('Enter')
    await expect(title).toHaveText(/^判断第 47 个说法/)
    await expect(title).toBeFocused()
    const panel = (await page.getByRole('complementary', { name: /答题卡|答题进度/ }).boundingBox())!
    const metadata = page.locator('.question-head')
    await expect(metadata).toContainText('47 / 60')
    expect((await metadata.boundingBox())!.y).toBeGreaterThan(panel.y + panel.height)
    await expect(title).toBeInViewport()
    await trigger.click()
    await expect(current).toHaveAccessibleName(/^第 47 题，/)
    await expect(current).toBeInViewport({ ratio: .95 })

    if (uiEngine === 'md3e') {
      await page.setViewportSize({ width: 1280, height: 720 })
      await expect(current).toBeInViewport({ ratio: .95 })
      await grid.getByRole('button', { name: /^第 1 题，/ }).scrollIntoViewIfNeeded()
      await button(page, '下一题').press('Enter')
      await expect(title).toBeFocused()
      await expect(current).toHaveAccessibleName(/^第 48 题，/)
      await expect(current).toBeInViewport({ ratio: .95 })
    }
  }
})

test('handing in moves the keyboard to the result page', async ({ page, baseURL }) => {
  const { id, password } = await assign(baseURL, 'hand-in-focus', [
    { id: 'a', type: 'true_false', content: '对吗？', maxScoreUnits: 100, grading: { answer: true } },
  ])
  await signIn(page, 'hand-in-focus', password)
  await page.goto(`/student/assignments/${id}/work`)
  await page.getByRole('radio').first().press('Space')
  await button(page, '正式提交').press('Enter')
  await button(page, '确认提交').press('Enter')
  await expect(page).toHaveURL(new RegExp(`/${id}/result$`))
  await expect(page.locator('#page-title')).toBeFocused()
  await expect(page.locator('dialog[open]')).toHaveCount(0)
})

test('a late theme switch keeps keyboard focus and the original hand-in after a lost response', async ({ page, baseURL }) => {
  const { id, password } = await assign(baseURL, 'confirm-theme', [
    { id: 'a', type: 'true_false', content: '对吗？', maxScoreUnits: 100, grading: { answer: true } },
  ])
  await signIn(page, 'confirm-theme', password)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto(`/student/assignments/${id}/work`)
  await page.getByRole('radio').first().press('Space')
  const bodies: { requestId: string; answers: unknown }[] = []
  await page.route(`**/student/assignments/${id}/submit`, async route => {
    bodies.push(route.request().postDataJSON())
    if (bodies.length > 1) return route.continue()
    // The real server commits the first hand-in. Only the reply is lost.
    expect((await route.fetch()).status()).toBe(201)
    await route.abort()
  })
  let release!: () => void
  const downloading = new Promise<void>(resolve => { release = resolve })
  await page.route('**/assets/miuix-*.css', async route => { await downloading; await route.continue() })
  const root = page.locator('.banira')
  const confirm = page.getByRole('dialog', { name: '确认正式提交' })
  try {
    await button(page, '外观').click()
    await button(page, 'Miuix').click()
    await expect(root).toHaveAttribute('data-engine-loading', 'miuix')
    await page.keyboard.press('Escape')
    await expect(button(page, '外观')).toBeFocused()
    await button(page, '正式提交').press('Enter')
    await expect(confirm).toContainText('全部题目已作答')
    await button(page, '确认提交').press('Enter')
    await expect(confirm.getByRole('alert')).toContainText('网络连接中断')
    await button(page, '关闭对话框').focus()
  } finally {
    release()
  }
  await expect(root).toHaveAttribute('data-ui-engine', 'miuix')
  await expect(confirm).toContainText('全部题目已作答')
  await expect(button(page, '关闭对话框')).toBeFocused()
  await button(page, '确认提交').press('Enter')
  await expect(page).toHaveURL(new RegExp(`/${id}/result$`))
  await expect(page.locator('#page-title')).toBeFocused()
  expect(bodies).toHaveLength(2)
  expect(bodies[0]?.requestId).toBeTruthy()
  expect(bodies[0]?.answers).toHaveProperty('a')
  expect(bodies[1]).toEqual(bodies[0])
})

for (const uiEngine of ['md3e', 'miuix']) {
  test('login stays centered without an answer sheet or an extra column (' + uiEngine + ')', async ({ page }) => {
    await page.addInitScript(uiEngine => {
      localStorage.setItem('banira.device-appearance', JSON.stringify({ uiEngine, animations: false }))
    }, uiEngine)
    await page.setViewportSize({ width: 1920, height: 955 })
    await page.goto('/login')
    await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', uiEngine)
    const account = page.getByLabel('账号', { exact: true })
    // HyperOS places labels and inputs next to one another in one centered group.
    const centered = uiEngine === 'miuix' ? page.locator('.mx-credentials') : account
    await expect(account).toBeVisible()
    await expect(page.locator('.auth-side, .auth-card, .answer-bubble')).toHaveCount(0)
    await expect(page.getByRole('link', { name: '外观设置' })).toBeVisible()
    for (const width of [1920, 375]) {
      await page.setViewportSize({ width, height: width > 600 ? 955 : 780 })
      // Dynamic viewport units and font metrics can settle on different frames.
      // Check centering and both scroll axes together after each resize.
      await page.evaluate(() => document.fonts.ready.then(() => true))
      await expect.poll(() => centered.evaluate(node => {
        const box = node.getBoundingClientRect()
        const root = document.documentElement
        return {
          centered: Math.abs(box.x + box.width / 2 - innerWidth / 2) < 2,
          overflowX: Math.max(0, root.scrollWidth - innerWidth),
          overflowY: Math.max(0, root.scrollHeight - innerHeight),
        }
      })).toEqual({ centered: true, overflowX: 0, overflowY: 0 })
    }
    const secret = page.getByLabel('密码', { exact: true })
    await expect(secret).toHaveAttribute('type', 'password')
    await secret.fill('example')
    await button(page, '显示密码').press('Enter')
    await expect(secret).toHaveAttribute('type', 'text')
    await button(page, '隐藏密码').press('Enter')
    await expect(secret).toHaveAttribute('type', 'password')
    await expect(secret).toHaveValue('example')
  })
}

for (const engine of ['md3e', 'miuix', 'html']) {
  test('select classes, delete and restore a publication (' + engine + ')', async ({ page }) => {
    const prefix = engine === 'html' ? '/lite.html#' : ''
    const title = '全班练习-' + engine
    await signIn(page, 'roster-teacher-' + engine)
    const api = page.request
    const { id } = await call(api, '/teacher/classes', { name: '发布一班' })
    await call(api, '/teacher/classes/' + id + '/students', { username: 'pupil-' + engine, displayName: '示例学生' })
    await call(api, '/teacher/classes', { name: '发布二班' })
    const { csrfToken } = await (await api.get('/api/v1/auth/csrf')).json()
    const imported = await api.post('/api/v1/teacher/homeworks/import', {
      headers: { 'X-CSRF-Token': csrfToken },
      multipart: { file: { name: 'homework.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
        schemaVersion: 2, renderer: 'native', title,
        questions: [{ id: 'a', type: 'true_false', content: '对吗？', maxScoreUnits: 100, grading: { answer: true } }],
      })) } },
    })
    expect(imported.status(), await imported.text()).toBe(201)
    const { versionId } = await imported.json()
    const link = (name: string) => page.getByRole('link', { name, exact: true })
    const all = page.getByRole('checkbox', { name: '全选班级' })
    const one = page.getByRole('checkbox', { name: '发布一班' })
    const two = page.getByRole('checkbox', { name: '发布二班' })
    if (engine !== 'html') {
      await page.goto('/teacher')
      await expect(link('查看提交')).toHaveAttribute('href', '/teacher/submissions')
    }
    await page.goto(prefix + '/teacher/publish?version=' + versionId)
    await expect(page.locator('[data-ui-engine]').first()).toHaveAttribute('data-ui-engine', engine)
    const targets = page.getByRole('button', { name: /^选择目标班级/ })
    const chooseClasses = () => targets.click()
    if (engine === 'miuix') {
      await chooseClasses()
      await one.check()
      await button(page, '取消').click()
      await expect(targets).toHaveAccessibleName(/请选择至少一个班级/)
      await chooseClasses()
      await expect(one).not.toBeChecked()
    }
    await one.check()
    await expect(all).toHaveJSProperty('indeterminate', true)
    await all.check()
    await expect(two).toBeChecked()
    await all.uncheck()
    await expect(one).not.toBeChecked()
    await expect(two).not.toBeChecked()
    await all.check()
    if (engine === 'miuix') {
      // This teacher can already have classes from an earlier workflow (e.g. MCP).
      const chooser = page.getByRole('dialog', { name: '选择目标班级' })
      const total = await chooser.getByRole('checkbox').count() - 1
      expect(total).toBeGreaterThanOrEqual(2)
      await expect(chooser.getByRole('checkbox', { checked: true })).toHaveCount(total + 1)
      await button(page, `完成（${total}）`).click()
      await expect(chooser).toHaveCount(0)
      await expect(targets).toHaveAccessibleName(new RegExp(`已选全部 ${total} 个班级`))
    }
    await button(page, '预览发布').click()
    const summary = page.locator('.fact-list').filter({ hasText: title })
    await expect(summary).toContainText('发布一班')
    await expect(summary).toContainText('发布二班')
    await button(page, '确认发布').click()
    const publication = engine === 'miuix'
      ? page.getByRole('link').filter({ has: page.getByText(title, { exact: true }) })
      : link(title)
    await publication.click()
    await button(page, '删除作业').click()
    await button(page, '取消').click()
    await button(page, '删除作业').click()
    await button(page, '确认删除').click()
    await expect(link('回收站')).toBeVisible()
    await expect(publication).toHaveCount(0)
    await link('回收站').click()
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()
    page.once('dialog', dialog => dialog.accept())
    await button(page, '恢复作业').click()
    await expect(page.getByText('回收站暂无作业。')).toBeVisible()
    await link('返回发布作业').click()
    await expect(publication).toBeVisible()
    await link('定时发布').click()
    await button(page, '新建发布计划').click()
    if (engine === 'miuix') await chooseClasses()
    await all.check()
    await expect(one).toBeChecked()
    await two.uncheck()
    await expect(all).toHaveJSProperty('indeterminate', true)
  })
}
