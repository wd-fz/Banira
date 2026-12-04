import { expect, test } from '@playwright/test'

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
        { id: 'example', type: 'true_false', content: '课堂只显示匿名人数。', maxScoreUnits: 100, grading: { answer: true } },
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
  await button('开始测验').click()

  const context = await browser.newContext({ baseURL, serviceWorkers: 'block', viewport: { width: 320, height: 770 } })
  try {
    const student = await context.newPage()
    const studentButton = (name: string) => student.getByRole('button', { name, exact: true })
    await student.goto('/lite.html')
    await student.getByLabel('账号', { exact: true }).fill('sample-live-student')
    await student.getByLabel('密码', { exact: true }).fill(credentials[0].temporaryPassword)
    await studentButton('登录').click()
    await student.getByLabel('初始密码', { exact: true }).fill(credentials[0].temporaryPassword)
    await student.getByLabel('新密码', { exact: true }).fill('fictional-live-2026')
    await student.getByLabel('确认新密码', { exact: true }).fill('fictional-live-2026')
    await studentButton('保存新密码').click()
    await student.getByRole('link', { name: '实时课堂', exact: true }).click()
    await student.getByRole('link', { name: '匿名课堂演练' }).click()
    await studentButton('加入课堂').click()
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
    await projection.close()
  } finally { await context.close() }
})
