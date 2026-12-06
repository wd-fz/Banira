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
  if (format === 'json') {
    // Optional: points from the file are already on the questions; teachers can add their own before publishing.
    await action(teacher, '标注知识点（可选）').click()
    const first = teacher.getByLabel('第 1 题的知识点')
    await first.fill('格式化输出')
    await first.press('Enter')
    await action(teacher, '保存知识点').click()
    await expect(teacher.getByRole('status').filter({ hasText: '知识点已保存' })).toBeVisible()
  }
  const chosenClass = teacher.getByLabel('高一 1 班', { exact: true })
  const deadlineInput = teacher.getByLabel('截止时间', { exact: true })
  await chosenClass.check()
  const deadline = new Date(Date.now() + 2 * 86_400_000 + 8 * 3_600_000).toISOString().slice(0, 16)
  await deadlineInput.fill(deadline)
  if (format === 'json') {
    await action(teacher, '外观').click()
    const settings = teacher.getByRole('dialog', { name: '外观' })
    await settings.getByText('Miuix', { exact: true }).click()
    await expect(teacher.locator('.banira')).toHaveAttribute('data-ui-engine', 'miuix')
    await expect(settings).toBeVisible()
    await settings.getByText('MD3E', { exact: true }).click()
    await expect(teacher.locator('.banira')).toHaveAttribute('data-ui-engine', 'md3e')
    await teacher.keyboard.press('Escape')
    await expect(deadlineInput).toHaveValue(deadline)
    await expect(chosenClass).toBeChecked()
  }
  await action(teacher, '预览发布').click()
  const confirmation = teacher.getByRole('dialog', { name: '确认发布作业' })
  await expect(confirmation).toContainText('1 名学生')
  if (format === 'json') {
    await teacher.emulateMedia({ colorScheme: 'dark' })
    await expect(teacher.locator('.banira')).toHaveAttribute('data-color-mode', 'dark')
    await expect(confirmation).toBeVisible()
    await expect(confirmation.getByRole('button', { name: '确认发布' })).toBeEnabled()
    await teacher.emulateMedia({ colorScheme: 'light' })
  }
  await action(teacher, '确认发布').click()
  await expect(teacher.getByRole('link', { name: title, exact: true })).toBeVisible()
}

test('Real teacher and student workflows across MD3E, Miuix and iOS, native and sandbox HTML', async ({ browser }, testInfo) => {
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
  await expect(teacher.getByRole('dialog', { name: '新建班级' })).toHaveAttribute('data-presentation', 'sheet')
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
  await action(teacher, '管理 林小满').click()
  await action(teacher, '移出班级').click()
  const confirmRemoval = teacher.getByRole('dialog', { name: '移出班级？' })
  await expect(confirmRemoval).toHaveAttribute('data-presentation', 'confirm')
  await confirmRemoval.getByRole('button', { name: '取消' }).click()
  await expect(teacher.getByRole('row').filter({ hasText: 'sample-student' })).toBeVisible()
  await importAndPublish(teacher, 'json', native, 'Python 基础练习')
  await importAndPublish(teacher, 'zip', html, '互动练习：条件分支')

  await login(student, 'sample-student', credential!)
  await initialPassword(student, credential!)
  await expect(heading(student, '你好，林小满')).toBeVisible()
  const allAssignments = student.getByRole('group', { name: '按作业状态筛选' }).getByRole('button', { name: '全部', exact: true })
  await expect(allAssignments).toHaveCSS('white-space', 'nowrap')
  expect(await student.evaluate(async () => {
    const [icons] = await document.fonts.load('400 18px "Material Symbols Outlined"', 'check')
    return icons?.status
  })).toBe('loaded')
  await student.screenshot({ path: testInfo.outputPath('student-mobile.png'), fullPage: true })
  await login(desktop, 'sample-student', password)
  await expect(heading(desktop, '你好，林小满')).toBeVisible()
  await desktop.screenshot({ path: testInfo.outputPath('student-workbench.png') })
  await expect(student.locator('[data-ui-engine]')).toHaveAttribute('data-motion', 'reduced')
  expect(await student.locator('body').evaluate(body => body.scrollWidth)).toBeLessThanOrEqual(390)

  // A slow destination keeps the current page visible. The navigation stays usable,
  // and selecting another destination supersedes the pending read.
  let releaseGrades!: () => void
  const heldGrades = new Promise<void>(resolve => { releaseGrades = resolve })
  const gradesUrl = '**/api/v1/student/grades*'
  await desktop.route(gradesUrl, async route => { await heldGrades; await route.continue() })
  const nav = desktop.getByRole('navigation', { name: '主导航' })
  try {
    await nav.getByRole('link', { name: '成绩记录' }).click()
    await expect(desktop.getByRole('status')).toContainText('正在打开成绩记录')
    await expect(nav.getByRole('link', { name: '成绩记录' })).toHaveClass(/nav-current/)
    await expect(desktop.locator('main h1')).toHaveText('你好，林小满')
    await expect(desktop.locator('main')).toHaveJSProperty('inert', true)
    await expect(desktop.locator('.page-loading')).toHaveCount(0)
    await nav.getByRole('link', { name: '个人与外观' }).click()
    await expect(heading(desktop, '个人与外观')).toBeVisible()
  } finally {
    releaseGrades()
    await desktop.unrouteAll({ behavior: 'wait' })
  }
  await expect(desktop.locator('.route-progress')).toHaveCount(0)
  await expect(desktop.locator('main')).toHaveJSProperty('inert', false)
  await action(desktop, '调整成绩记录的位置').press('ArrowUp')
  await expect(nav.getByRole('link').first()).toHaveText('成绩记录')
  await action(desktop, '下移成绩记录').click()
  await expect(nav.getByRole('link').first()).toHaveText('我的作业')
  let gradeReads = 0
  await desktop.route(gradesUrl, route => {
    gradeReads++
    if (gradeReads > 1) return route.continue()
    return route.fulfill({ status: 503, json: { error: { code: 'SERVICE_UNAVAILABLE', message: '成绩暂时无法加载' } } })
  })
  await nav.getByRole('link', { name: '成绩记录' }).click()
  await expect(desktop.getByRole('alert')).toContainText('成绩暂时无法加载')
  await action(desktop, '重新加载').click()
  await expect(heading(desktop, '成绩记录')).toBeVisible()
  expect(gradeReads).toBe(2)
  await desktop.unroute(gradesUrl)
  await nav.getByRole('link', { name: '我的作业' }).click()

  const flip = desktop.locator('.stat-flip').first()
  await flip.press('Space')
  await expect(flip).toHaveAttribute('aria-pressed', 'true')
  await expect(flip).toHaveAccessibleName(/截止前/)
  await flip.press('Enter')
  await action(desktop, '展开作业搜索').click()
  const search = desktop.getByRole('searchbox', { name: '作业名称' })
  await expect(search).toBeFocused()
  await search.fill('互动练习')
  await search.press('Enter')
  await expect(desktop.locator('.assignment-title a')).toHaveText(['互动练习：条件分支'])
  await search.press('Escape')
  await expect(desktop.locator('.assignment-title a')).toHaveCount(2)

  // Route surfaces and individual questions animate independently.
  const entries = await desktop.evaluateHandle(() => {
    const log = { directions: [] as number[], routes: [] as string[], overflow: 0 }
    const seen = new WeakSet<Animation>()
    // Every motion is a named WAAPI animation from the spring animator.
    function sample() {
      for (const animation of document.getAnimations()) {
        if (seen.has(animation)) continue
        seen.add(animation)
        if (animation.id.startsWith('banira-route-')) log.routes.push(animation.id)
        if (animation.id === 'banira-step-in') {
          const first = (animation.effect as KeyframeEffect).getKeyframes()[0]?.transform
          if (typeof first === 'string') log.directions.push(Math.sign(new DOMMatrix(first).m41))
          log.overflow = Math.max(log.overflow, document.documentElement.scrollWidth - innerWidth)
        }
      }
      requestAnimationFrame(sample)
    }
    requestAnimationFrame(sample)
    return log
  })
  const directions = () => entries.evaluate(log => log.directions)
  await desktop.locator('.assignment-row').filter({ hasText: 'Python 基础练习' }).locator('.assignment-action').click()
  await expect(desktop.getByRole('radio', { name: 'input()', exact: true })).toBeVisible()
  await expect.poll(() => entries.evaluate(log => log.routes)).toContain('banira-route-push')
  expect(await directions()).toEqual([])
  await action(desktop, '下一题').focus()
  await desktop.keyboard.press('Enter')
  await expect(desktop.locator('#question-title')).toBeFocused()
  await expect.poll(directions).toEqual([1])
  await action(desktop, '上一题').click()
  await expect.poll(directions).toEqual([1, -1])
  await desktop.goBack()
  await expect(heading(desktop, '你好，林小满')).toBeVisible()
  expect(await directions()).toEqual([1, -1])
  expect((await entries.jsonValue()).overflow).toBe(0)
  await nav.getByRole('link', { name: '成绩记录' }).click()
  await expect.poll(() => entries.evaluate(log => log.routes)).toContain('banira-route-fade-out')
  await expect.poll(() => entries.evaluate(log => log.routes)).toContain('banira-route-fade-in')
  await nav.getByRole('link', { name: '我的作业' }).click()
  await desktop.getByRole('link', { name: '打开Python 基础练习', exact: true }).click()
  await expect.poll(() => entries.evaluate(log => log.routes)).toContain('banira-route-expand')
  await student.getByRole('link', { name: 'Python 基础练习', exact: true }).click()
  await student.getByRole('radio', { name: 'print()', exact: true }).check()
  await action(student, '保存草稿').click()
  await expect(student.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()
  await desktop.getByRole('radio', { name: 'input()', exact: true }).check()
  await nav.getByRole('link', { name: '成绩记录' }).click()
  await expect(desktop.getByRole('dialog', { name: '离开作答页面？' })).toBeVisible()
  await action(desktop, '继续作答').click()
  await expect(desktop.getByRole('radio', { name: 'input()', exact: true })).toBeChecked()
  await action(desktop, '保存草稿').click()
  await action(desktop, '处理冲突').click()
  await expect(desktop.getByRole('dialog', { name: '选择保留的草稿' })).toContainText('print()')
  await action(desktop, '采用服务端草稿').click()
  await expect(desktop.getByRole('radio', { name: 'print()', exact: true })).toBeChecked()
  await student.reload()
  await expect(student.getByRole('radio', { name: 'print()', exact: true })).toBeChecked()
  await action(student, '下一题').click()
  await expect(student.locator('#question-title')).toBeFocused()
  expect(await student.locator('.question-body').evaluate(el => el.getAnimations().length)).toBe(0)
  await student.getByRole('checkbox', { name: 'int', exact: true }).check()
  await student.getByRole('checkbox', { name: 'str', exact: true }).check()

  await action(student, '外观').click()
  await action(student, '深色').click()
  await expect(student.locator('[data-ui-engine]')).toHaveAttribute('data-color-mode', 'dark')
  await expect(action(student, '深色')).toBeEnabled()
  // Switching engine mid-attempt keeps the question, the unsaved answers and the dialog's focus return.
  await action(student, 'iOS').click()
  await expect(student.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', 'konsta')
  await expect(action(student, 'iOS')).toHaveAttribute('aria-pressed', 'true')
  await expect(action(student, 'iOS')).toBeEnabled()
  await student.keyboard.press('Escape')
  await expect(action(student, '外观')).toBeFocused()
  await expect(student.getByRole('checkbox', { name: 'str', exact: true })).toBeChecked()
  await expect(student.getByRole('checkbox', { name: 'int', exact: true })).toBeChecked()
  await expect(student.getByRole('progressbar', { name: '本作业作答进度' })).toHaveAttribute('aria-valuenow', '2')
  await expect(student.getByRole('switch')).toHaveCount(0)
  expect(await student.locator('body').evaluate(body => body.scrollWidth)).toBeLessThanOrEqual(390)
  await student.screenshot({ path: testInfo.outputPath('student-attempt-ios-dark.png'), fullPage: true })
  await action(student, '下一题').click()
  await student.getByRole('radio', { name: '错误', exact: true }).check()
  await action(student, '下一题').click()
  await student.getByRole('textbox', { name: '序列长度', exact: true }).fill('len')
  await student.getByRole('textbox', { name: '转为文本', exact: true }).fill('str')
  // Programs: fill the blanks in place and run the program in the browser before submitting.
  await action(student, '下一题').click()
  const program = student.locator('.question-body:not([aria-hidden="true"])')
  await program.getByRole('textbox', { name: '起始值', exact: true }).fill('1')
  await program.getByRole('textbox', { name: '每次累加的量', exact: true }).fill('i')
  await program.getByRole('button', { name: '运行', exact: true }).click()
  await expect(program.locator('.run-output')).toContainText('与示例输出一致')
  await expect(program.locator('.run-stdout')).toHaveText('55')
  await action(student, '下一题').click()
  // ">" misses the blank and the hidden test where the score is exactly 60.
  await program.getByRole('textbox', { name: '比较运算符', exact: true }).fill('>')
  await program.getByRole('textbox', { name: '不及格时的输出', exact: true }).fill("'不及格'")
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
  // Choices 40, the first program 20 (blanks and tests), the second 25: one blank and two of three tests.
  await expect(student.getByText('85 / 100', { exact: true }).first()).toBeVisible()
  await student.unroute(submitPattern, dropFirstResponse)
  await expect(student.getByText('已批改', { exact: true }).first()).toBeVisible()

  await student.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '我的作业' }).click()
  await student.getByRole('link', { name: '互动练习：条件分支', exact: true }).click()
  const iframe = student.locator('iframe')
  await expect(iframe).toHaveAttribute('sandbox', 'allow-scripts')
  await expect(iframe).toHaveAttribute('referrerpolicy', 'no-referrer')
  const frame = student.frameLocator('iframe')
  await expect(frame.getByRole('status')).toHaveText('已连接，可以开始作答。')
  await expect(frame.locator('body')).toHaveAttribute('data-mode', 'dark')
  await expect(frame.locator('body')).toHaveAttribute('data-engine', 'konsta')
  const popup = await student.locator('iframe').elementHandle()
  const content = await popup?.contentFrame()
  expect(await content?.evaluate(() => {
    try { void window.parent.document; return false } catch { return true }
  })).toBe(true)
  await frame.getByRole('radio', { name: '条件不成立' }).check()
  await frame.getByRole('textbox', { name: '表达式的值' }).fill('False')
  await action(student, '外观').click()
  await action(student, '浅色').click()
  await expect(frame.locator('body')).toHaveAttribute('data-mode', 'light')
  await expect(action(student, '浅色')).toBeEnabled()
  await action(student, 'Miuix').click()
  await expect(frame.locator('body')).toHaveAttribute('data-engine', 'miuix')
  const miuix = student.getByRole('tab', { name: 'Miuix', exact: true })
  await expect(miuix).toBeEnabled()
  await expect(miuix).toHaveAttribute('aria-selected', 'true')
  await student.keyboard.press('Escape')
  await expect(student.getByRole('dialog', { name: '外观' })).toBeHidden()
  await expect(frame.getByRole('radio', { name: '条件不成立' })).toBeChecked()
  await frame.getByRole('button', { name: '打开交卷确认' }).click()
  await expect(student.getByRole('dialog', { name: '确认正式提交' })).toBeVisible()
  await action(student, '确认提交').click()
  await expect(student.getByText('100 / 100', { exact: true }).first()).toBeVisible()
  await expect(student.locator('iframe')).toHaveCount(0)

  await teacher.getByRole('link', { name: '提交与批改' }).click()
  // Programs were scored on the server; the teacher sees each blank and test, and may revise the score.
  // Already scored automatically, so the row offers the answers to review rather than to grade.
  await teacher.getByRole('row').filter({ hasText: 'Python 基础练习' }).getByRole('link', { name: '查看答卷' }).click()
  const fields = teacher.getByRole('spinbutton')
  await expect(fields).toHaveCount(2)
  await expect(fields.nth(0)).toHaveValue('20')
  await expect(fields.nth(1)).toHaveValue('25')
  await expect(fields.nth(1)).toHaveAttribute('step', '0.01')
  await expect(teacher.locator('.program-tests').nth(1).getByText('输出不符')).toHaveCount(1)
  await expect(teacher.locator('.program-tests').nth(1).getByText('通过', { exact: true })).toHaveCount(2)
  await fields.nth(1).fill('41')
  expect(await fields.nth(1).evaluate((input: HTMLInputElement) => input.validity.rangeOverflow)).toBe(true)
  await fields.nth(1).fill('30')
  await action(teacher, '保存评分').click()
  await expect(teacher.getByRole('status').filter({ hasText: '评分已保存' })).toBeVisible()
  await expect(teacher.getByText('90 / 100', { exact: true }).first()).toBeVisible()
  await teacher.getByRole('link', { name: '提交与批改' }).last().click()
  await teacher.getByLabel('作业', { exact: true }).selectOption({ label: '全部作业' })

  await teacher.getByRole('link', { name: '学情分析' }).click()
  await expect(heading(teacher, '学情分析')).toBeVisible()
  // The dashboard needs no choice first: key figures, trends and knowledge points are all on the overview.
  await expect(teacher.getByRole('heading', { name: '成绩走势' })).toBeVisible()
  await expect(teacher.getByRole('heading', { name: '知识点掌握排行' })).toBeVisible()
  await teacher.getByLabel('分析视角').getByRole('button', { name: '知识点' }).click()
  await expect(teacher.locator('.an-kcard', { hasText: '格式化输出' })).toBeVisible()
  await teacher.locator('.an-kcard', { hasText: '输入输出' }).click()
  await expect(teacher.getByRole('heading', { name: '同知识点题目对比' })).toBeVisible()
  await expect(teacher.locator('.an-question').first()).toContainText('Python 基础练习')
  await action(teacher, '返回总览').click()
  await teacher.getByLabel('分析视角').getByRole('button', { name: '学生' }).click()
  await teacher.locator('.student-tile').first().click()
  await expect(teacher.getByRole('heading', { name: '历次成绩（百分制）' })).toBeVisible()
  await action(teacher, '返回总览').click()
  await teacher.getByLabel('分析视角').getByRole('button', { name: '作业' }).click()
  await teacher.getByRole('button', { name: 'Python 基础练习', exact: true }).click()
  await expect(teacher.getByRole('heading', { name: '逐题得分率' })).toBeVisible()
  const report = teacher.waitForEvent('download')
  await action(teacher, '导出分析报告').click()
  expect((await report).suggestedFilename()).toMatch(/banira-analytics-report-.*\.html/)
  await teacher.locator('summary', { hasText: '导出数据' }).click()
  const download = teacher.waitForEvent('download')
  await teacher.getByRole('link', { name: '导出成绩 CSV' }).click()
  expect((await download).suggestedFilename()).toMatch(/banira-.*\.csv/)
  await teacher.screenshot({ path: testInfo.outputPath('teacher-analytics.png') })
  await student.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '成绩记录' }).click()
  await expect(student.getByText('90 / 100', { exact: true }).first()).toBeVisible()
  await expect(student.getByText('100 / 100', { exact: true }).first()).toBeVisible()

  // The desktop session picks up the account's engine on refresh; a sheet that can't load leaves the current one.
  await desktop.reload()
  await expect(desktop.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', 'miuix')
  await desktop.route('**/assets/konsta-*.css', route => route.abort())
  await desktop.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '个人与外观' }).click()
  await desktop.getByRole('button', { name: /^Konsta UI/ }).click()
  await expect(desktop.getByRole('alert')).toContainText('界面资源加载失败')
  await expect(desktop.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', 'miuix')
  await desktop.unroute('**/assets/konsta-*.css')
  await desktop.getByRole('button', { name: '重试', exact: true }).click()
  await expect(desktop.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', 'konsta')
  await expect(desktop.getByRole('alert')).toHaveCount(0)
  // The LiquidUI bundle is loaded only when the user upgrades from frost.
  const root = desktop.locator('[data-ui-engine]')
  await expect(root).toHaveAttribute('data-material', 'frost')
  await expect(desktop.locator('.lg-glass')).toHaveCount(0)
  await expect(desktop.locator('style#glisse-styles')).toHaveCount(0)
  await desktop.getByRole('button', { name: /^Liquid Glass/ }).click()
  await expect(root).toHaveAttribute('data-material', 'liquid')
  await expect(desktop.locator('style#glisse-styles')).toHaveCount(1)
  await expect(desktop.locator('.sidebar > .liquid-surface[data-rim]')).toHaveCount(1)
  const glassButton = action(desktop, '外观')
  const glass = desktop.locator('.liquid-control').filter({ has: glassButton })
  await glassButton.hover()
  await desktop.mouse.down()
  await expect(glass).toHaveAttribute('data-pressed', '')
  await desktop.emulateMedia({ reducedMotion: 'reduce' })
  await expect(root).toHaveAttribute('data-motion', 'reduced')
  await expect(glass).not.toHaveAttribute('data-pressed', '')
  await expect(glass).toHaveCSS('scale', 'none')
  await desktop.mouse.move(0, 0)
  await desktop.mouse.up()
  await glassButton.focus()
  await desktop.keyboard.press('Enter')
  const glassDialog = desktop.getByRole('dialog', { name: '外观' })
  await expect(glassDialog.locator(':scope > .liquid-surface')).toBeVisible()
  await expect(glassDialog.getByRole('button', { name: '关闭对话框' })).toBeFocused()
  await desktop.keyboard.press('Escape')
  await expect(glassDialog).toHaveCount(0)
  await expect(glassButton).toBeFocused()
  await desktop.emulateMedia({ reducedMotion: 'no-preference' })
  await desktop.getByRole('button', { name: /^毛玻璃/ }).click()
  await expect(root).toHaveAttribute('data-material', 'frost')
  await expect(desktop.locator('.lg-glass')).toHaveCount(0)
  await desktop.getByRole('button', { name: /^Material 3 Expressive/ }).focus()
  await desktop.keyboard.press('Enter')
  await expect(desktop.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', 'md3e')
  await expect(action(desktop, '保存外观设置')).toHaveCSS('background-color', 'rgb(92, 68, 150)')
  await action(desktop, '保存外观设置').click()
  await expect(desktop.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()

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

  await teacher.route(url => url.pathname === '/api/v1/teacher/classes', route => {
    const page = new URL(route.request().url()).searchParams.get('page') === '2' ? 2 : 1
    return route.fulfill({ json: {
      items: [{ id: `page-${page}`, name: `分页示例班级 ${page}`, grade: '高一', memberCount: 0 }],
      page, pageSize: 1, total: 2,
    } })
  })
  await teacher.getByRole('link', { name: '班级管理' }).click()
  const pager = teacher.getByRole('navigation', { name: '分页' })
  const previousPage = pager.getByRole('button', { name: '上一页' })
  const nextPage = pager.getByRole('button', { name: '下一页' })
  await expect(previousPage).toBeDisabled()
  await nextPage.click()
  await expect(teacher).toHaveURL(/page=2/)
  await expect(teacher.getByRole('link', { name: '分页示例班级 2' })).toBeVisible()
  await expect(nextPage).toBeDisabled()
  await previousPage.click()
  await expect(teacher.getByRole('link', { name: '分页示例班级 1' })).toBeVisible()

  expect(errors).toEqual([])
  expect(external).toEqual([])
  await Promise.all([teacherContext.close(), studentContext.close(), desktopStudent.close()])
})
