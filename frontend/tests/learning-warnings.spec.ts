import { expect, request, test, type APIRequestContext } from '@playwright/test'

async function post(api: APIRequestContext, path: string, data: object) {
  const { csrfToken } = await (await api.get('/api/v1/auth/csrf')).json()
  const result = await api.post('/api/v1' + path, { data, headers: { 'X-CSRF-Token': csrfToken } })
  expect(result.ok(), await result.text()).toBe(true)
  return result.json()
}

async function setup(api: APIRequestContext, baseURL: string | undefined, engine: string) {
  await post(api, '/auth/login', { username: 'warnings-teacher-' + engine, password: 'classroom-initial-2026' })
  const { id: source } = await post(api, '/teacher/classes', { name: '一班', grade: '高一' })
  const { id: target } = await post(api, '/teacher/classes', { name: '二班', grade: '高一' })
  const pupils = ['示例甲', '示例乙', '示例丙']
  for (const [i, displayName] of pupils.entries()) {
    await post(api, '/teacher/classes/' + (i ? target : source) + '/students', { username: `warning-${engine}-${i}`, displayName })
  }
  const { csrfToken } = await (await api.get('/api/v1/auth/csrf')).json()
  const imported = await api.post('/api/v1/teacher/homeworks/import', {
    headers: { 'X-CSRF-Token': csrfToken },
    multipart: { file: { name: 'work.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
      schemaVersion: 2, renderer: 'native', title: '年级练习',
      questions: [{ id: 'q', type: 'true_false', content: '判断题', maxScoreUnits: 100, grading: { answer: true } }],
    })) } },
  })
  expect(imported.status()).toBe(201)
  const { versionId } = await imported.json()
  const tasks: string[] = []
  for (const title of ['第一课', '第二课']) {
    const { id } = await post(api, '/teacher/assignments', { title, versionId, classIds: [source, target], expectedAudienceCount: 3 })
    tasks.push(id)
  }
  for (const i of [0, 1]) {
    const student = await request.newContext({ baseURL })
    try {
      await post(student, '/auth/login', { username: `warning-${engine}-${i}`, password: '123456' })
      for (const task of tasks.slice(0, i + 1)) {
        await post(student, `/student/assignments/${task}/submit`, {
          requestId: 'exercise-' + task, baseRevision: 0, answers: { q: i === 1 },
        })
      }
    } finally { await student.dispose() }
  }
  return { source, target }
}

for (const engine of ['md3e', 'miuix', 'html']) {
  test(`Grade warnings, class filters, roster transfers and undo deletion (${engine})`, async ({ page, baseURL }) => {
    const lite = engine === 'html'
    const prefix = lite ? '/lite.html#' : ''
    const button = (name: string) => page.getByRole('button', { name, exact: true })
    const link = (name: string) => page.getByRole('link', { name, exact: true })
    // A Miuix record links the whole row, including the account and diagnostic details.
    const record = (name: string) => engine === 'miuix'
      ? page.getByRole('link').filter({ has: page.getByText(name, { exact: true }) })
      : link(name)
    const group = page.getByRole('combobox', { name: '班级', exact: true })
    const classes = page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '班级管理', exact: true })
    const { source, target } = await setup(page.request, baseURL, engine)
    if (engine === 'miuix') await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(prefix + '/teacher/analytics')
    await expect(page.locator('[data-ui-engine]').first()).toHaveAttribute('data-ui-engine', engine)
    await link('学情预警').click()
    await expect(record('示例甲')).toBeVisible()
    await expect(record('示例乙')).toHaveCount(0)
    await expect(record('示例丙')).toBeVisible()
    await expect(page.getByText(/年级倒数第 1 名（共 2 人）/).first()).toBeVisible()
    if (lite) await expect(page.locator('style,link[rel="stylesheet"]')).toHaveCount(0)
    else expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await group.selectOption(source)
    if (lite) await button('筛选').click()
    await expect(record('示例丙')).toHaveCount(0)
    await expect(record('示例甲')).toBeVisible()
    await page.getByRole('combobox', { name: '预警类型' }).selectOption('completion')
    if (lite) await button('筛选').click()
    await expect(page.getByText('没有符合此预警类型的学生')).toBeVisible()
    await button('清除筛选').click()
    await record('示例甲').click()
    await expect(page).toHaveURL(/student=/)

    await page.goto(prefix + '/teacher/classes/' + source)
    await page.getByLabel('搜索学生').fill('示例甲')
    await button('搜索').click()
    await expect(button('清除筛选')).toBeVisible()
    if (lite) await page.getByRole('checkbox', { name: /选择 示例甲/ }).check()
    else await button('调班 示例甲').click()
    await page.getByRole('combobox', { name: '目标班级' }).selectOption(target)
    if (lite) page.once('dialog', dialog => dialog.accept())
    await button(lite ? '调班（1）' : '确认调班').click()
    await expect(page.getByText('未找到匹配的学生', { exact: false })).toBeVisible()
    await page.goto(prefix + '/teacher/classes/' + target)
    await page.getByRole('checkbox', { name: '全选本页' }).check()
    await expect(page.getByRole('checkbox', { name: /选择 示例/ }).first()).toBeChecked()
    if (!lite) await button('批量调班（3）').click()
    await page.getByRole('combobox', { name: '目标班级' }).selectOption(source)
    if (lite) page.once('dialog', dialog => dialog.accept())
    await button(lite ? '调班（3）' : '确认调班').click()
    await expect(page.getByText('班级暂无学生', { exact: false })).toBeVisible()
    if (engine === 'miuix') await page.setViewportSize({ width: 1280, height: 840 })
    await classes.click()
    const row = page.getByRole(engine === 'md3e' ? 'row' : 'listitem').filter({ has: record('一班') })
    if (lite) page.once('dialog', dialog => dialog.accept())
    await row.getByRole('button', { name: '删除班级' }).click()
    if (!lite) await button('确认删除').click()
    await expect(record('一班')).toHaveCount(0)
    await link('已删除班级').click()
    if (lite) page.once('dialog', dialog => dialog.accept())
    await button('恢复班级').click()
    if (!lite) await button('确认恢复').click()
    await expect(page.getByText(/暂无已删除班级/)).toBeVisible()
    await classes.click()
    await record('一班').click()
    await expect(page.getByText(/3 名学生/).first()).toBeVisible()
    await expect(page.getByRole('checkbox', { name: /选择 示例/ })).toHaveCount(3)
  })
}
