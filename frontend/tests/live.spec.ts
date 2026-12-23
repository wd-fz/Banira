import { expect, test, request as makeRequest, type APIRequestContext } from '@playwright/test'

test('teacher runs a classroom and a student can reconnect to the same round', async ({ browser, baseURL, page: teacher }) => {
  const button = (name: string) => teacher.getByRole('button', { name, exact: true })
  await teacher.goto('/login')
  await teacher.getByLabel('账号', { exact: true }).fill('live-teacher')
  await teacher.getByLabel('密码', { exact: true }).fill('classroom-initial-2026')
  await button('登录').click()
  await expect(teacher.getByRole('link', { name: '实时课堂', exact: true })).toBeVisible()
  const request = teacher.request
  const token = (await (await request.get('/api/v1/auth/csrf')).json()).csrfToken
  const headers = { 'X-CSRF-Token': token }
  const { id } = await (await request.post('/api/v1/teacher/classes', { headers, data: { name: '课堂测试班' } })).json()
  const { credentials } = await (await request.post('/api/v1/teacher/classes/' + id + '/students', {
    headers, data: { username: 'sample-live-student', displayName: '匿名投影需隐藏的学生' },
  })).json()
  const uploaded = await request.post('/api/v1/teacher/homeworks/import', {
    headers, multipart: { file: { name: 'live.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
      schemaVersion: 1, renderer: 'native', title: '课堂题目模板', questions: [
        { id: 'example', type: 'true_false', content: '课堂只显示匿名人数。', maxScoreUnits: 100, grading: { answer: true }, explanation: '只显示人数可以保护个人隐私。' },
      ],
    })) } },
  })
  expect(uploaded.status()).toBe(201)
  const { versionId } = await uploaded.json()
  await teacher.getByRole('link', { name: '实时课堂', exact: true }).click()
  await button('创建课堂测验').click()
  await teacher.getByLabel('测验名称').fill('匿名课堂演练')
  await teacher.getByLabel('课堂测试班', { exact: true }).check()
  await teacher.getByLabel('作业版本').selectOption(versionId)
  await teacher.getByLabel('课堂只显示匿名人数。 · 判断题').check()
  await button('保存课堂测验').click()
  await teacher.getByLabel('本题时长（秒，可留空）').fill('90')
  const context = await browser.newContext({ baseURL, serviceWorkers: 'block', viewport: { width: 320, height: 770 } })
  try {
    const student = await context.newPage()
    const studentButton = (name: string) => student.getByRole('button', { name, exact: true })
    await student.goto('/lite.html')
    await student.getByLabel('账号', { exact: true }).fill('sample-live-student')
    await student.getByLabel('密码', { exact: true }).fill(credentials[0].temporaryPassword)
    await studentButton('登录').click()
    expect(credentials[0].temporaryPassword).toBe('123456')
    await student.getByRole('link', { name: '实时课堂', exact: true }).click()
    await student.getByRole('link', { name: '匿名课堂演练' }).click()
    await studentButton('加入课堂').click()
    await expect(student.getByText(/已加入候场/)).toBeVisible()
    await expect(teacher.getByText(/1 \/ 1 人已加入/)).toBeVisible({ timeout: 10000 })
    await expect(student.getByText('课堂只显示匿名人数。')).toHaveCount(0)
    await button('开始测验').click()
    await student.getByRole('radio', { name: '正确', exact: true }).check()
    await studentButton('提交本题').click()
    await expect(student.getByText('已接收本题作答。')).toBeVisible()
    await student.reload()
    await expect(student.getByRole('radio', { name: '正确', exact: true })).toBeChecked()
    await expect(student.getByText('参考答案 正确')).toHaveCount(0)
    const opened = teacher.waitForEvent('popup')
    await teacher.getByRole('link', { name: '打开匿名投影' }).click()
    const projection = await opened
    await button('停止作答').click()
    await button('公布结果').click()
    await expect(student.getByText('参考答案 正确')).toBeVisible()
    await expect(projection.getByText('作答人数不足 5 人，暂不显示分布。')).toBeVisible()
    await expect(projection.getByText('匿名投影需隐藏的学生')).toHaveCount(0)
    await expect(projection.getByText('参考答案 正确')).toHaveCount(0)
    await expect(student.getByText('只显示人数可以保护个人隐私。')).toBeVisible()
    await expect(projection.getByText('只显示人数可以保护个人隐私。')).toHaveCount(0)
    await button('投影显示答案和解析').click()
    await expect(projection.getByText('只显示人数可以保护个人隐私。')).toBeVisible({ timeout: 10000 })
    await expect(projection.getByText('参考答案 正确')).toBeVisible()
    await projection.close()
  } finally { await context.close() }
})

test('projector shows large labelled options, then anonymous bars and opt-in explanations while reports stay private', async ({ page, baseURL }) => {
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await page.goto('/login')
  await page.getByLabel('账号', { exact: true }).fill('live-teacher')
  await page.getByLabel('密码', { exact: true }).fill('classroom-initial-2026')
  await button('登录').click()
  await expect(page.getByRole('link', { name: '实时课堂', exact: true })).toBeVisible()
  const headers = async (client: APIRequestContext) => ({
    'X-CSRF-Token': (await (await client.get('/api/v1/auth/csrf')).json()).csrfToken,
  })
  const post = async (client: APIRequestContext, path: string, data: object) => {
    const response = await client.post('/api/v1' + path, { headers: await headers(client), data })
    expect(response.ok(), await response.text()).toBe(true)
    return response.json()
  }
  const group = await post(page.request, '/teacher/classes', { name: '投影课堂' })
  const users = Array.from({ length: 7 }, (_, i) => ({ username: 'projector-pupil-' + i, displayName: '投影保密姓名' + i }))
  const clients: APIRequestContext[] = []
  try {
    for (const user of users) {
      await post(page.request, '/teacher/classes/' + group.id + '/students', user)
      if (user === users.at(-1)) continue
      const client = await makeRequest.newContext({ baseURL })
      clients.push(client)
      await post(client, '/auth/login', { username: user.username, password: '123456' })
    }
    const options = [{ id: 'first', text: '`3`', textFormat: 'markdown' }, { id: 'next', text: '4' }, { id: 'last', text: '5' }]
    const questions = [
      { id: 'q1', type: 'single_choice', content: '列表 [7, 8, 9] 中一共有几个元素？', maxScoreUnits: 100, options,
        explanation: '**逐项计数**，三个位置各有一个整数。', explanationFormat: 'markdown', grading: { answer: 'first' } },
      { id: 'q2', type: 'multiple_choice', content: '哪些数是奇数？', maxScoreUnits: 100, options,
        grading: { answers: ['first', 'last'], mode: 'exact' } },
      { id: 'q3', type: 'true_false', content: '每组数据的长度相同。', maxScoreUnits: 100, grading: { answer: false } },
    ]
    const upload = await page.request.post('/api/v1/teacher/homeworks/import', {
      headers: await headers(page.request), multipart: {
        file: { name: 'choices.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({
          schemaVersion: 2, renderer: 'native', title: '投影测试', questions,
        })) },
      },
    })
    expect(upload.status(), await upload.text()).toBe(201)
    const quiz = await post(page.request, '/teacher/live-quizzes', {
      title: '信息技术课堂练习', source: 'version', sourceId: (await upload.json()).versionId, classIds: [group.id],
      questionIds: questions.map(q => q.id), durationSeconds: 120,
    })
    const path = '/student/live-quizzes/' + quiz.id
    for (const client of clients) await post(client, path + '/join', {})
    await page.goto('/teacher/live/' + quiz.id)
    const popup = page.waitForEvent('popup')
    await page.getByRole('link', { name: '打开匿名投影' }).click()
    const screen = await popup
    const choices = screen.locator('.live-choices')
    const body = screen.locator('body')
    await expect(body).toContainText('6 / 7 人已加入')
    await button('开始测验').click()
    await expect(choices).toContainText('A.', { timeout: 10000 })
    await expect(choices.locator('li')).toHaveCount(3)
    await expect(choices.locator('li').first().locator('code')).toHaveText('3')
    await expect(choices.locator('li').nth(1)).toContainText('4')
    await expect(screen.getByRole('timer')).toBeVisible()
    for (const [width, height] of [[1280, 720], [1920, 1080]] as const) {
      await screen.setViewportSize({ width, height })
      const layout = await screen.locator('#live-question').evaluate(node => ({
        size: parseFloat(getComputedStyle(node).fontSize), left: node.getBoundingClientRect().left,
        bottom: document.querySelector('.live-choices')!.getBoundingClientRect().bottom,
        scroll: document.documentElement.scrollWidth,
      }))
      expect(layout.size).toBeGreaterThanOrEqual(32)
      expect(layout.left).toBeGreaterThan(30)
      expect(layout.bottom).toBeLessThanOrEqual(height)
      expect(layout.scroll).toBeLessThanOrEqual(width)
    }
    const round = (await (await clients[0]!.get('/api/v1' + path + '/state')).json()).round
    for (const [i, client] of clients.slice(0, 5).entries()) {
      const response = await client.put('/api/v1' + path + '/rounds/' + round.id + '/response', {
        headers: await headers(client),
        data: { requestId: 'projection-test-' + i, answer: i < 3 ? 'first' : 'next', baseRevision: 0 },
      })
      expect(response.ok(), await response.text()).toBe(true)
    }
    await expect(body).toContainText('5 人已答', { timeout: 10000 })
    await expect(screen.getByRole('progressbar')).toHaveCount(0)
    await expect(body).not.toContainText('逐项计数')
    await expect(body).not.toContainText('正确选项')
    await expect(body).not.toContainText('投影保密姓名')
    await button('停止作答').click()
    await button('公布结果').click()
    await expect(screen.getByRole('progressbar')).toHaveCount(3, { timeout: 10000 })
    await expect(choices.locator('li').first()).toContainText('3 人')
    await expect(choices.locator('li').nth(1)).toContainText('2 人')
    await expect(body).not.toContainText('正确选项')
    await button('投影仅显示答案').click()
    await expect(choices.locator('li').first()).toContainText('正确选项', { timeout: 10000 })
    await expect(body).not.toContainText('逐项计数')
    await expect(body).toContainText('参考答案 A')
    await expect(body).not.toContainText('`3`')
    await button('投影显示答案和解析').click()
    await expect(screen.locator('.live-explanation strong')).toHaveText('逐项计数', { timeout: 10000 })
    await screen.setViewportSize({ width: 1280, height: 720 })
    await expect(screen.locator('.live-explanation')).toBeInViewport()
    await button('下一题').click()
    await expect(body).toContainText('哪些数是奇数？', { timeout: 10000 })
    await expect(choices).toContainText('C.')
    await expect(body).not.toContainText('正确选项')
    await expect(body).not.toContainText('逐项计数')
    await button('停止作答').click()
    await button('下一题').click()
    await expect(body).toContainText('每组数据的长度相同。', { timeout: 10000 })
    await expect(choices.locator('li')).toHaveText(['正确', '错误'])
    page.once('dialog', dialog => dialog.accept())
    await button('结束课堂').click()
    await button('查看课后报告').click()
    const report = page.getByRole('region', { name: '课后报告' })
    await expect(report).toContainText('正确率 60%')
    await expect(report).toContainText('未加入名单：投影保密姓名6')
    await expect(report).toContainText('未作答名单：投影保密姓名5')
    await expect(report.locator('article')).toHaveCount(3)
    await expect(body).toContainText('已结束', { timeout: 10000 })
    await expect(body).not.toContainText('投影保密姓名')
    await expect(body).not.toContainText('projector-pupil')
    await expect(body).not.toContainText('课后报告')
    await screen.close()
  } finally {
    await Promise.all(clients.map(client => client.dispose()))
  }
})
