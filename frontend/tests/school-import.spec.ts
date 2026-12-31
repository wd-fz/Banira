import { expect, test, type Page } from '@playwright/test'

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const nav = (page: Page, name: string) => page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name, exact: true })

async function login(page: Page, lite: boolean, username: string, password: string) {
  await page.goto(lite ? '/lite.html' : '/login')
  await page.getByLabel('账号', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await button(page, '登录').click()
}

for (const [index, engine] of ['md3e', 'miuix', 'html'].entries()) {
  test(`School-wide import, student password and teacher reset (${engine})`, async ({ page, browser }) => {
    const lite = engine === 'html'
    const prefix = `00${index}`
    const number = `${prefix}100`
    if (lite) await page.setViewportSize({ width: 375, height: 780 })
    await login(page, lite, 'roster-teacher-' + engine, 'classroom-initial-2026')
    await nav(page, '班级管理').click()
    if (!lite) await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', engine)
    const panel = page.locator('details.school-import')
    await panel.locator('summary').click()
    const rows = engine === 'md3e' ? 25 : 2
    const data = ['年级,班级,姓名,学号', ...Array.from({ length: rows }, (_, i) =>
      `测试年级,${i ? '乙班' : '甲班'},合成学生${i},${prefix}${100 + i}`), '测试年级,错误班,缺少学号,']
    await page.getByLabel('全校学生名单').setInputFiles({
      name: 'school.csv', mimeType: 'text/csv', buffer: Buffer.from(data.join('\n')),
    })
    await button(page, '预览全校名单').click()
    await expect(panel).toContainText(`有效 ${rows} 人`)
    await expect(panel).toContainText('将新建 2 个班级')
    await expect(button(page, '确认导入全校学生')).toBeDisabled()
    await panel.getByLabel('仅导入有效行').check()
    await button(page, '确认导入全校学生').click()
    if (rows > 20) {
      await expect(panel).toContainText('正在准备账号')
      await page.reload()
      await expect(panel).toContainText(`已导入 ${rows} 名学生`, { timeout: 45_000 })
    }
    await expect(panel).toContainText(`已导入 ${rows} 名学生`)
    // In Miuix the entire record is the link, including grade, size and status.
    const classroom = page.getByRole('link', { name: engine === 'miuix' ? /^甲班\s+测试年级 · 1 名学生 · 使用中$/ : /^甲班$/ })
    await expect(classroom).toBeVisible()
    await classroom.click()
    await expect(page.getByText('合成学生0', { exact: !lite })).toBeVisible()
    const context = await browser.newContext()
    try {
      const student = await context.newPage()
      await login(student, lite, number, '123456')
      await expect(nav(student, '我的作业')).toBeVisible()
      await nav(student, '个人与外观').click()
      await student.getByLabel('当前密码', { exact: true }).fill('123456')
      const next = student.getByLabel('新密码', { exact: true })
      await expect(next).toHaveAttribute('minlength', '4')
      await next.fill('9876')
      await student.getByLabel('确认新密码', { exact: true }).fill('9876')
      await button(student, '保存新密码').click()
      await expect(student.getByText('密码已更新。', { exact: true })).toBeVisible()
      if (lite) {
        await page.getByText('合成学生0', { exact: false }).click()
        page.once('dialog', dialog => dialog.accept())
        await button(page, '重置密码').click()
      } else {
        await button(page, '管理 合成学生0').click()
        await button(page, '重置密码').click()
        await button(page, '确认操作').click()
      }
      await expect(page.getByText('已恢复初始密码', { exact: true })).toBeVisible()
      await expect(page.locator('code').filter({ hasText: '123456' })).toBeVisible()
      await login(student, lite, number, '123456')
      await expect(nav(student, '我的作业')).toBeVisible()
      if (!lite) await button(page, '完成').click()
      const confirm = async (name: string, confirmLabel = '确认操作') => {
        if (lite) page.once('dialog', dialog => dialog.accept())
        await button(page, name).click()
        if (!lite) await button(page, confirmLabel).click()
      }
      if (!lite) await button(page, '管理 合成学生0').click()
      if (lite && !await button(page, '停用账号').isVisible()) await page.getByText('合成学生0', { exact: false }).click()
      await confirm('停用账号')
      await expect(page.getByText(/已停用/).first()).toBeVisible()
      await confirm('归档班级', '确认归档')
      await expect(button(page, '取消归档')).toBeVisible()
      await expect(button(page, '添加学生')).toHaveCount(0)
      await confirm('取消归档')
      await expect(button(page, '归档班级')).toBeVisible()
      if (lite) await page.getByText('合成学生0', { exact: false }).click()
      else await button(page, '管理 合成学生0').click()
      await confirm('重新启用')
      await expect(page.getByText(/学生账号已重新启用/)).toBeVisible()
      expect((await student.request.get('/api/v1/auth/me')).ok()).toBe(true)
      expect(await (await student.request.get('/api/v1/auth/me')).json()).toEqual({ viewer: null })
      await login(student, lite, number, '123456')
      await expect(nav(student, '我的作业')).toBeVisible()
    } finally {
      await context.close()
    }
  })
}
