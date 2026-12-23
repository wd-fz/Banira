import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const native = fileURLToPath(new URL('../../examples/native-hwf.json', import.meta.url))
const html = fileURLToPath(new URL('../../examples/conditional-branches.zip', import.meta.url))
const password = 'fictional-html-mode-2026'

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const nav = (page: Page, name: string) => page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name, exact: true })

async function login(page: Page, username: string, temporary: string, initial = false) {
  await page.goto('/lite.html')
  await page.getByLabel('账号', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(temporary)
  await button(page, '登录').click()
  if (!initial) return
  await expect(page.getByRole('heading', { name: '修改初始密码' })).toBeVisible()
  await page.getByLabel('初始密码', { exact: true }).fill(temporary)
  await page.getByLabel('新密码', { exact: true }).fill(password)
  await page.getByLabel('确认新密码', { exact: true }).fill(password)
  await button(page, '保存新密码').click()
}

async function publish(page: Page, title: string, path: string, format: 'json' | 'zip') {
  await nav(page, '作业模板').click()
  await page.getByText('导入作业', { exact: true }).click()
  await page.getByLabel('作业格式').selectOption(format)
  await page.getByLabel('作业文件').setInputFiles(path)
  await button(page, '校验并导入').click()
  await page.getByRole('link', { name: title, exact: true }).click()
  if (format === 'zip') {
    const preview = page.frameLocator('iframe')
    await expect(preview.getByRole('status')).toHaveText('作业预览')
    await expect(preview.locator('body')).toHaveAttribute('data-engine', 'html')
  }
  await page.getByRole('link', { name: '发布此版本' }).click()
  const deadline = page.getByLabel('截止时间')
  await expect(deadline).toHaveValue('')
  if (format === 'json') await deadline.fill(new Date(Date.now() + 172_800_000).toISOString().slice(0, 16))
  await page.getByLabel('极简测试班').check()
  await button(page, '预览发布').click()
  await expect(page.getByText('作业将发布给 1 名学生。')).toBeVisible()
  await button(page, '确认发布').click()
  await expect(page.getByRole('link', { name: title, exact: true })).toBeVisible()
}

function watchResources(page: Page) {
  const heavy: string[] = []
  page.on('request', request => {
    // The embedded assignment may ship styles of its own in the resource origin.
    if (['stylesheet', 'font', 'image'].includes(request.resourceType()) && request.frame() === page.mainFrame()) heavy.push(request.url())
  })
  return heavy
}

async function expectUnstyled(page: Page, heavy: string[]) {
  expect(heavy).toEqual([])
  expect(await page.evaluate(() => ({
    sheets: document.styleSheets.length,
    authored: document.querySelectorAll('link[rel="stylesheet"], style, [style]').length,
    fits: document.documentElement.scrollWidth <= innerWidth,
  }))).toEqual({ sheets: 0, authored: 0, fits: true })
}

test('CSS-free teacher and student workflows preserve the HTML assignment sandbox', async ({ browser }) => {
  const teacherContext = await browser.newContext()
  const studentContext = await browser.newContext({ viewport: { width: 320, height: 700 } })
  const teacher = await teacherContext.newPage()
  const student = await studentContext.newPage()
  const teacherAssets = watchResources(teacher)
  const studentAssets = watchResources(student)
  const pythonAssets: string[] = []
  student.on('request', request => {
    if (/python\.worker|micropython|\/pyodide\//i.test(request.url())) pythonAssets.push(request.url())
  })

  try {
    await login(teacher, 'lite-teacher', 'classroom-initial-2026', true)
    await nav(teacher, '班级管理').click()
    await teacher.getByText('新建班级', { exact: true }).click()
    await teacher.getByLabel('班级名称').fill('极简测试班')
    await button(teacher, '保存班级').click()
    await teacher.getByRole('link', { name: '极简测试班' }).click()
    await teacher.getByText('添加学生', { exact: true }).click()
    await teacher.getByLabel('学生账号').fill('lite-student')
    await teacher.getByLabel('学生昵称').fill('极简学生')
    await button(teacher, '创建学生').click()
    const credential = teacher.getByRole('region', { name: '初始密码' }).locator('code')
    await expect(credential).toBeVisible()
    const temporary = await credential.innerText()
    expect(temporary).toBe('123456')
    await button(teacher, '完成').click()
    await publish(teacher, 'Python 基础练习', native, 'json')
    await publish(teacher, '互动练习：条件分支', html, 'zip')

    await login(student, 'lite-student', temporary)
    await student.getByRole('link', { name: 'Python 基础练习' }).click()
    await student.getByRole('radio', { name: 'A. print()', exact: true }).check()
    await expectUnstyled(student, studentAssets)
    await button(student, '下一题').click()
    await student.getByRole('checkbox', { name: 'A. int', exact: true }).check()
    await student.getByRole('checkbox', { name: 'B. str', exact: true }).check()
    await button(student, '下一题').click()
    await student.getByRole('radio', { name: '错误' }).check()
    await button(student, '下一题').click()
    await student.getByLabel('序列长度', { exact: true }).fill('len')
    await student.getByLabel('转为文本', { exact: true }).fill('str')
    await button(student, '下一题').click()
    await student.getByRole('textbox', { name: '起始值', exact: true }).fill('1')
    await student.getByRole('textbox', { name: '每次累加的量', exact: true }).fill('i')
    await expect(student.getByLabel('Python 代码')).toHaveValue(/range\(1, n \+ 1\)/)
    expect(pythonAssets).toEqual([])
    await student.getByText('试运行 Python', { exact: true }).click()
    await button(student, '运行').click()
    await expect(student.getByLabel('运行输出')).toHaveValue(/^55\s*$/)
    expect(pythonAssets.some(url => /python\.worker/i.test(url))).toBe(true)
    expect(pythonAssets.every(url => !url.includes('/pyodide/'))).toBe(true)
    await student.getByLabel('Python 运行环境').selectOption('pyodide')
    await student.getByLabel('运行输入').fill('4')
    await button(student, '运行').click()
    await expect(student.getByLabel('运行输出')).toHaveValue(/^10\s*$/, { timeout: 30_000 })
    expect(pythonAssets.some(url => url.endsWith('/pyodide.asm.wasm'))).toBe(true)
    expect(pythonAssets.every(url => new URL(url).hostname !== new URL(student.url()).hostname)).toBe(true)
    await expectUnstyled(student, studentAssets)
    await button(student, '下一题').click()
    await student.getByRole('textbox', { name: '比较运算符', exact: true }).fill('>')
    await student.getByRole('textbox', { name: '不及格时的输出', exact: true }).fill("'不及格'")
    await button(student, '保存草稿').click()
    await expect(student.getByRole('status')).toHaveText('草稿已保存')
    await student.reload()
    await expect(student.getByRole('radio', { name: 'A. print()', exact: true })).toBeChecked()
    await expect(student.getByText('已答 6 / 6 题')).toBeVisible()
    await button(student, '正式提交').click()
    await button(student, '确认提交').click()
    await expect(student.getByRole('heading', { name: '作业成绩' })).toBeVisible()
    await expect(student.getByText('85 / 100 分', { exact: true }).last()).toBeVisible()
    await expect(student.getByText('标准答案：', { exact: false }).first()).toBeVisible()

    await nav(teacher, '提交与批改').click()
    await teacher.getByRole('link', { name: '查看答卷' }).click()
    await expect(teacher.getByLabel('第 5 题得分')).toHaveValue('20')
    await expect(teacher.getByLabel('第 6 题得分')).toHaveValue('25')
    await teacher.getByLabel('第 6 题得分').fill('40')
    await button(teacher, '保存评分').click()
    await expect(teacher.getByText('总分 100 / 100 分')).toBeVisible()
    await nav(teacher, '学情分析').click()
    await expect(teacher.getByRole('heading', { name: '班级总览' })).toBeVisible()
    await teacher.getByText(/极简测试班 · 1 名学生/).click()
    await teacher.getByRole('link', { name: '极简学生' }).click()
    await expect(teacher.getByRole('heading', { name: '历次成绩（百分制）' })).toBeVisible()
    await teacher.getByRole('link', { name: '返回总览' }).click()
    await teacher.getByRole('link', { name: 'Python 基础练习' }).click()
    await expect(teacher.getByRole('link', { name: '导出成绩 CSV' })).toBeVisible()

    await nav(student, '我的作业').click()
    await student.getByRole('link', { name: '互动练习：条件分支' }).click()
    await expect(student.locator('iframe')).toHaveAttribute('sandbox', 'allow-scripts')
    const frame = student.frameLocator('iframe')
    await expect(frame.locator('body')).toHaveAttribute('data-engine', 'html')
    await expectUnstyled(student, studentAssets)
    const radio = frame.getByRole('radio', { name: 'B. 条件不成立', exact: true })
    await expect(student.getByText(/大于号不包含相等的情况/)).toHaveCount(0)
    await radio.check()
    await button(student, '提交本题').click()
    await button(student, '确认提交本题').click()
    await expect(radio).toBeDisabled()
    await expect(student.getByText(/大于号不包含相等的情况/)).toBeVisible()
    await expect(student.getByText(/比较表达式的结果是布尔值/)).toHaveCount(0)
    await frame.getByRole('button', { name: '打开交卷确认' }).click()
    await button(student, '确认提交').click()
    await expect(student.getByRole('heading', { name: '作业成绩' })).toBeVisible()
    await expect(student.getByText(/比较表达式的结果是布尔值/)).toBeVisible()
    await nav(student, '成绩记录').click()
    await expect(student.getByRole('link', { name: '互动练习：条件分支' })).toBeVisible()
    await expectUnstyled(teacher, teacherAssets)
    await expectUnstyled(student, studentAssets)

    await nav(student, '个人与外观').click()
    await button(student, '保存外观设置').click()
    await expect(student.getByText('外观已保存。')).toBeVisible()
    await student.goto('/student/grades')
    await expect(student).toHaveURL(/\/lite\.html#\/student\/grades$/)
    await expectUnstyled(student, studentAssets)

    await nav(student, '个人与外观').click()
    await student.getByLabel('界面引擎').selectOption('md3e')
    await button(student, '保存外观设置').click()
    await expect(student.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', 'md3e')
    await student.getByRole('button', { name: /极简 HTML/ }).click()
    await expect(student.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', 'html')
    await expect(student).toHaveURL(/\/lite\.html#\/settings$/)
  } finally {
    await Promise.all([teacherContext.close(), studentContext.close()])
  }
})
