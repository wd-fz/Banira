import { expect, test } from '@playwright/test'
import type { Page, Route } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const native = fileURLToPath(new URL('../../examples/native-hwf.json', import.meta.url))
const html = fileURLToPath(new URL('../../examples/conditional-branches.zip', import.meta.url))
const heading = (page: Page, name: string) => page.getByRole('heading', { level: 1, name })
const action = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const password = 'fictional-updated-2026'

async function login(page: Page, username: string, pass: string) {
  await page.goto('/login')
  await heading(page, '登录 Banira').waitFor()
  await page.getByLabel('账号', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(pass)
  await action(page, '登录').click()
}

async function initialPassword(page: Page, current: string) {
  await expect(heading(page, '修改初始密码')).toBeVisible()
  await page.getByLabel('初始密码', { exact: true }).fill(current)
  await page.getByLabel('新密码', { exact: true }).fill(password)
  await page.getByLabel('确认新密码', { exact: true }).fill(password)
  await action(page, '保存新密码').click()
}

async function importAndPublish(teacher: Page, format: 'json' | 'zip', file: string, title: string) {
  await teacher.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '作业模板' }).click()
  await action(teacher, '导入作业').click()
  await teacher.getByLabel('作业格式').selectOption(format)
  await teacher.getByLabel('作业文件').setInputFiles(file)
  await action(teacher, '校验并导入').click()
  await teacher.getByRole('link', { name: title, exact: true }).click()
  if (format === 'zip') {
    const preview = teacher.frameLocator('iframe')
    await expect(preview.getByRole('status')).toHaveText('作业预览')
    await expect(preview.getByRole('button', { name: '打开交卷确认' })).toBeDisabled()
  }
  await teacher.getByRole('link', { name: '发布此版本' }).click()
  await teacher.getByLabel('高一 1 班', { exact: true }).check()
  const deadline = new Date(Date.now() + 2 * 86_400_000 + 8 * 3_600_000).toISOString().slice(0, 16)
  await teacher.getByLabel('截止时间', { exact: true }).fill(deadline)
  await action(teacher, '预览发布').click()
  await expect(teacher.getByRole('dialog', { name: '确认发布作业' })).toContainText('1 名学生')
  await action(teacher, '确认发布').click()
  await expect(teacher.getByRole('link', { name: title, exact: true })).toBeVisible()
}

test('MD3E real teacher and student workflows, native and sandbox HTML', async ({ browser }, testInfo) => {
  const teacherContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const studentContext = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' })
  const desktopStudent = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const teacher = await teacherContext.newPage()
  const student = await studentContext.newPage()
  const desktop = await desktopStudent.newPage()
  const errors: string[] = []
  const external: string[] = []
  for (const context of [teacherContext, studentContext, desktopStudent]) {
    await context.route('**/*', route => {
      const url = new URL(route.request().url())
      if (['localhost', '127.0.0.1'].includes(url.hostname)) return route.continue()
      external.push(url.origin)
      return route.abort()
    })
  }
  for (const page of [teacher, student, desktop]) page.on('pageerror', error => errors.push(error.message))

  await teacher.goto('/login')
  await expect(heading(teacher, '登录 Banira')).toBeVisible()
  await teacher.screenshot({ path: testInfo.outputPath('login.png') })
  await login(teacher, 'sample-teacher', 'classroom-initial-2026')
  await initialPassword(teacher, 'classroom-initial-2026')
  await expect(heading(teacher, '你好，林老师')).toBeVisible()
  await teacher.getByRole('link', { name: '班级管理' }).click()
  await action(teacher, '新建班级').click()
  await teacher.getByLabel('班级名称').fill('高一 1 班')
  await action(teacher, '保存班级').click()
  await teacher.getByRole('link', { name: '高一 1 班' }).click()
  await action(teacher, '添加学生').click()
  await teacher.getByLabel('学生账号').fill('sample-student')
  await teacher.getByLabel('学生昵称').fill('林小满')
  await action(teacher, '创建学生').click()
  const credential = await teacher.getByRole('dialog', { name: '临时密码' }).locator('code').textContent()
  expect(credential).toBeTruthy()
  await action(teacher, '完成').click()
  await importAndPublish(teacher, 'json', native, 'Python 基础练习')
  await importAndPublish(teacher, 'zip', html, '互动练习：条件分支')

  await login(student, 'sample-student', credential!)
  await initialPassword(student, credential!)
  await expect(heading(student, '你好，林小满')).toBeVisible()
  await student.screenshot({ path: testInfo.outputPath('student-mobile.png'), fullPage: true })
  await login(desktop, 'sample-student', password)
  await expect(heading(desktop, '你好，林小满')).toBeVisible()
  await desktop.screenshot({ path: testInfo.outputPath('student-workbench.png') })
  await expect(student.locator('[data-ui-engine]')).toHaveAttribute('data-motion', 'reduced')
  expect(await student.locator('body').evaluate(body => body.scrollWidth)).toBeLessThanOrEqual(390)

  await desktop.getByRole('link', { name: 'Python 基础练习', exact: true }).click()
  await expect(desktop.getByRole('radio', { name: 'input()', exact: true })).toBeVisible()
  await student.getByRole('link', { name: 'Python 基础练习', exact: true }).click()
  await student.getByRole('radio', { name: 'print()', exact: true }).check()
  await action(student, '保存草稿').click()
  await expect(student.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()
  await desktop.getByRole('radio', { name: 'input()', exact: true }).check()
  await action(desktop, '保存草稿').click()
  await action(desktop, '处理冲突').click()
  await expect(desktop.getByRole('dialog', { name: '选择保留的草稿' })).toContainText('print()')
  await action(desktop, '采用服务端草稿').click()
  await expect(desktop.getByRole('radio', { name: 'print()', exact: true })).toBeChecked()
  await student.reload()
  await expect(student.getByRole('radio', { name: 'print()', exact: true })).toBeChecked()
  await action(student, '下一题').click()
  await student.getByRole('checkbox', { name: 'int', exact: true }).check()
  await student.getByRole('checkbox', { name: 'str', exact: true }).check()

  await action(student, '外观').click()
  await action(student, '深色').click()
  await expect(student.locator('[data-ui-engine]')).toHaveAttribute('data-color-mode', 'dark')
  await expect(action(student, '深色')).toBeEnabled()
  await student.keyboard.press('Escape')
  await expect(action(student, '外观')).toBeFocused()
  await expect(student.getByRole('checkbox', { name: 'str', exact: true })).toBeChecked()
  await student.screenshot({ path: testInfo.outputPath('student-attempt-dark.png'), fullPage: true })
  await action(student, '下一题').click()
  await student.getByRole('radio', { name: '错误', exact: true }).check()
  await action(student, '下一题').click()
  await student.getByRole('textbox', { name: '序列长度', exact: true }).fill('len')
  await student.getByRole('textbox', { name: '转为文本', exact: true }).fill('str')
  await action(student, '下一题').click()
  await student.getByLabel('作答内容').fill('变量保存当前计数。')
  await action(student, '下一题').click()
  await student.getByLabel('作答内容').fill('读取课表，按时间排序并提示。')
  await action(student, '正式提交').click()
  await expect(student.getByRole('dialog', { name: '确认正式提交' })).toContainText('全部题目已作答')
  const submitPattern = '**/api/v1/student/assignments/*/submit'
  let firstRequest: unknown
  async function dropFirstResponse(route: Route) {
    const body = route.request().postDataJSON()
    if (!firstRequest) {
      firstRequest = body
      expect((await route.fetch()).status()).toBe(201)
      await route.abort()
    } else {
      expect(body).toEqual(firstRequest)
      await route.continue()
    }
  }
  await student.route(submitPattern, dropFirstResponse)
  await action(student, '确认提交').click()
  await expect(student.getByRole('alert')).toContainText('网络连接中断')
  await action(student, '确认提交').click()
  await expect(student.getByText('40 / 40', { exact: true })).toBeVisible()
  await student.unroute(submitPattern, dropFirstResponse)
  await expect(student.getByText('待批改', { exact: true }).first()).toBeVisible()

  await student.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '我的作业' }).click()
  await student.getByRole('link', { name: '互动练习：条件分支', exact: true }).click()
  const iframe = student.locator('iframe')
  await expect(iframe).toHaveAttribute('sandbox', 'allow-scripts')
  await expect(iframe).toHaveAttribute('referrerpolicy', 'no-referrer')
  const frame = student.frameLocator('iframe')
  await expect(frame.getByRole('status')).toHaveText('已连接，可以开始作答。')
  await expect(frame.locator('body')).toHaveAttribute('data-mode', 'dark')
  const popup = await student.locator('iframe').elementHandle()
  const content = await popup?.contentFrame()
  expect(await content?.evaluate(() => {
    try { void window.parent.document; return false } catch { return true }
  })).toBe(true)
  await frame.getByRole('radio', { name: '条件不成立' }).check()
  await frame.getByRole('textbox', { name: '判断依据' }).fill('等于 5，比较条件不成立。')
  await action(student, '外观').click()
  await action(student, '浅色').click()
  await expect(frame.locator('body')).toHaveAttribute('data-mode', 'light')
  await expect(action(student, '浅色')).toBeEnabled()
  await student.keyboard.press('Escape')
  await expect(frame.getByRole('radio', { name: '条件不成立' })).toBeChecked()
  await frame.getByRole('button', { name: '打开交卷确认' }).click()
  await expect(student.getByRole('dialog', { name: '确认正式提交' })).toBeVisible()
  await action(student, '确认提交').click()
  await expect(student.getByText('40 / 40', { exact: true })).toBeVisible()
  await expect(student.locator('iframe')).toHaveCount(0)

  await teacher.getByRole('link', { name: '提交与批改' }).click()
  for (const title of ['Python 基础练习', '互动练习：条件分支']) {
    await teacher.getByRole('row').filter({ hasText: title }).getByRole('link', { name: '批改' }).click()
    const fields = teacher.getByRole('spinbutton')
    const count = title === 'Python 基础练习' ? 2 : 1
    await expect(fields).toHaveCount(count)
    for (let i = 0; i < count; i++) {
      await fields.nth(i).fill('10.25')
      await expect(fields.nth(i)).toHaveValue('10.25')
    }
    await action(teacher, '保存评分').click()
    await expect(teacher.getByRole('status').filter({ hasText: '评分已保存' })).toBeVisible()
    await expect(teacher.getByText(count === 2 ? '60.5 / 100' : '50.25 / 100', { exact: true })).toBeVisible()
    await teacher.getByRole('link', { name: '提交与批改' }).last().click()
    await teacher.getByLabel('作业', { exact: true }).selectOption({ label: '全部作业' })
  }

  await teacher.getByRole('link', { name: '学情分析' }).click()
  await expect(heading(teacher, '学情分析')).toBeVisible()
  await teacher.getByLabel('作业', { exact: true }).selectOption({ label: 'Python 基础练习' })
  await expect(teacher.getByRole('heading', { name: '客观题错误率' })).toBeVisible()
  const download = teacher.waitForEvent('download')
  await teacher.getByRole('link', { name: '导出成绩 CSV' }).click()
  expect((await download).suggestedFilename()).toMatch(/banira-.*\.csv/)
  await teacher.screenshot({ path: testInfo.outputPath('teacher-analytics.png') })
  await student.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '成绩记录' }).click()
  await expect(student.getByText('60.5 / 100', { exact: true })).toBeVisible()
  await expect(student.getByText('50.25 / 100', { exact: true })).toBeVisible()

  await teacher.getByRole('link', { name: '作业模板' }).click()
  await action(teacher, '导入作业').click()
  await teacher.getByLabel('作业格式').selectOption('html')
  await teacher.getByLabel('HTML 文件', { exact: true }).setInputFiles({
    name: 'single-page.html',
    mimeType: 'text/html',
    buffer: Buffer.from('<!doctype html><meta charset="utf-8"><p id="label">等待连接</p><script src="/sdk/banira.js"></script><script>HomeworkSDK.ready().then(c => { document.getElementById("label").textContent = c.readOnly ? "单页预览已连接" : "单页作答"; });</script>'),
  })
  await teacher.getByLabel('私有题目定义').setInputFiles({
    name: 'single-page-questions.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({ title: '单页练习', questions: [
      { id: 'q', type: 'true_false', content: '虚构题目', maxScoreUnits: 100, grading: { answer: true } },
    ] })),
  })
  await action(teacher, '校验并导入').click()
  await teacher.getByRole('link', { name: '单页练习' }).click()
  await expect(teacher.frameLocator('iframe').getByText('单页预览已连接')).toBeVisible()
  expect(errors).toEqual([])
  expect(external).toEqual([])
  await Promise.all([teacherContext.close(), studentContext.close(), desktopStudent.close()])
})

test('iOS Liquid Glass engine loads on demand, survives a failed load and follows the account', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } })
  const page = await context.newPage()
  const errors: string[] = []
  let blockEngine = true
  await context.route('**/*', route => {
    const url = new URL(route.request().url())
    if (!['localhost', '127.0.0.1'].includes(url.hostname)) return route.abort()
    // The iOS engine is its own chunk; the first attempt to fetch it fails, as it would offline.
    if (blockEngine && /\/assets\/kit-[^/]+\.(js|css)$/.test(url.pathname)) return route.abort()
    return route.continue()
  })
  page.on('pageerror', error => errors.push(error.message))
  const root = page.locator('[data-ui-engine]')

  await login(page, 'engine-teacher', 'classroom-engine-2026')
  await expect(heading(page, '你好，周老师')).toBeVisible()
  await expect(root).toHaveAttribute('data-ui-engine', 'md3e')
  await expect(page.locator('.sidebar .side-nav')).toHaveAttribute('data-indicator', 'ready')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '个人与外观' }).click()
  await expect(heading(page, '个人与外观')).toBeVisible()

  await page.getByRole('button', { name: /iOS 液态玻璃/ }).click()
  await expect(page.getByRole('alert').filter({ hasText: '无法加载「iOS 液态玻璃」界面资源' })).toBeVisible()
  await expect(root).toHaveAttribute('data-ui-engine', 'md3e')
  await expect(heading(page, '个人与外观')).toBeVisible()

  blockEngine = false
  await action(page, '重试').click()
  await expect(root).toHaveAttribute('data-ui-engine', 'konsta')
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(heading(page, '个人与外观')).toBeVisible()

  // Konsta's toggle is a real switch: it's named by its label and works from the keyboard.
  const motion = page.getByRole('switch', { name: '显示界面动画' })
  await expect(motion).toBeChecked()
  await motion.focus()
  await page.keyboard.press('Space')
  await expect(motion).not.toBeChecked()
  await expect(root).toHaveAttribute('data-motion', 'reduced')
  await page.keyboard.press('Space')
  await expect(root).toHaveAttribute('data-motion', 'full')
  await action(page, '保存外观设置').click()
  await expect(page.getByText('外观已保存。')).toBeVisible()

  await page.reload()
  await expect(heading(page, '个人与外观')).toBeVisible()
  await expect(root).toHaveAttribute('data-ui-engine', 'konsta')
  await expect(page.getByRole('button', { name: /iOS 液态玻璃/ })).toHaveAttribute('aria-pressed', 'true')

  await action(page, '外观').click()
  await action(page, 'Material 3 Expressive').click()
  await expect(root).toHaveAttribute('data-ui-engine', 'md3e')
  await expect(action(page, 'Material 3 Expressive')).toBeEnabled()
  await page.keyboard.press('Escape')
  await expect(action(page, '外观')).toBeFocused()
  await page.reload()
  await expect(root).toHaveAttribute('data-ui-engine', 'md3e')

  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByRole('button', { name: '打开导航' })).toBeVisible()
  expect(errors).toEqual([])
  await context.close()
})
