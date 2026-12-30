import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { expect, test } from '@playwright/test'

for (const engine of ['md3e', 'miuix', 'html']) {
  test('AI first-run settings, reviewed feedback and guided study in ' + engine, async ({ page, context }) => {
    const child = spawn('uv', ['run', '--directory', '../backend', 'python', '-m', 'tests.browser_ai', engine])
    let logs = ''
    child.stderr.on('data', chunk => { logs = (logs + chunk).slice(-2000) })
    try {
      const lines = createInterface({ input: child.stdout })
      const info = (await lines[Symbol.asyncIterator]().next()).value
      if (!info) throw new Error(logs)
      const { url, api, proxy, path } = JSON.parse(info)
      const prefix = url + (engine === 'html' ? '/lite.html#' : '')
      const password = 'fictional-classroom-042'
      const button = (name: string) => page.getByRole('button', { name, exact: true })
      const field = (name: string) => page.getByLabel(name, { exact: true })
      const check = (name: string) => page.getByRole('checkbox', { name }).check()
      const assertWidth = async () => {
        if (engine === 'html') expect(await page.evaluate(() => document.styleSheets.length)).toBe(0)
        else expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1)
      }
      await page.setViewportSize({ width: 390, height: 844 })
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await page.addInitScript(uiEngine => {
        localStorage.setItem('banira.device-appearance', JSON.stringify({ uiEngine, animations: false }))
      }, engine)
      async function login(name: string) {
        // Reset the in-memory session too. Lite hash changes keep the same Vue app.
        await page.goto('about:blank')
        await context.clearCookies()
        await page.goto(prefix + '/login')
        await field('账号').fill(name)
        await field('密码').fill(password)
        await button('登录').click()
        await expect(page).not.toHaveURL(/\/login$/)
        await expect(page.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', engine)
      }

      await login('web-admin')
      await page.getByRole('navigation', { name: '管理后台' }).getByRole('link', { name: 'AI 服务' }).click()
      await button('添加模型').click()
      await field('模型名称').fill('school-model')
      await expect(page.getByRole('combobox', { name: '推理强度' })).toHaveValue('default')
      await page.getByRole('combobox', { name: '推理强度' }).selectOption('high')
      await field('API 基础地址').fill(api)
      await field('API 密钥').fill('synthetic-model-key')
      await check('使用受信任的内网或本机模型')
      await field('内容审核模型（学生助手必填）').fill('school-review')
      await check('使用网络代理')
      await expect(field('代理地址')).toBeVisible()
      if (proxy) {
        await field('代理地址').fill(proxy)
        await check('受信任的内网或本机代理')
        await field('代理用户名（可选）').fill('school')
        await field('代理密码').fill('synthetic-proxy-password')
        await assertWidth()
      } else {
        await page.getByRole('checkbox', { name: '使用网络代理' }).uncheck()
      }
      await page.getByText('费用估算', { exact: false }).first().click()
      await field('输入单价').fill('2')
      await field('输出单价').fill('8')
      await check('学校已审核')
      await check('启用 AI 服务')
      await field('当前管理员密码').fill(password)
      await field('操作理由').fill('教学验收')
      if (engine === 'md3e') {
        await field('代理密码').fill('invalid-proxy-password')
        await button('测试连接 · 教学模型 1').click()
        await expect(page.getByText(/代理连接或 TLS 验证失败/)).toBeVisible()
        await field('代理密码').fill('synthetic-proxy-password')
        await field('当前管理员密码').fill(password)
      }
      await button('测试连接 · 教学模型 1').click()
      await expect(page.getByText('对话和内容审核测试通过，使用' + (proxy ? '代理' : '直连'))).toBeVisible()
      await assertWidth()
      await field('当前管理员密码').fill(password)
      await button('保存 AI 设置').click()
      await expect(page.getByText('AI 服务 · 已启用')).toBeVisible()
      await page.reload()
      await expect(field('API 密钥')).toHaveValue('')
      if (proxy) {
        await expect(field('代理地址')).toHaveValue(proxy)
        await expect(field('代理密码')).toHaveValue('')
        await expect(field('代理用户名（可选）')).toHaveValue('school')
      }
      await expect(field('模型名称')).toHaveValue('school-model')
      await expect(page.getByRole('combobox', { name: '推理强度' })).toHaveValue('high')
      await button('查看用量与费用').click()
      await expect(page.getByText(/预估费用.*0.0006/)).toBeVisible()
      await expect(page.getByText('本月模型配额')).toBeVisible()
      if (engine === 'md3e') {
        await button('查看上月').click()
        await expect(page.getByText('该月暂无调用明细。')).toBeVisible()
        await button('查看本月').click()
        await expect(page.getByText(/预估费用.*0.0006/)).toBeVisible()
      }
      await assertWidth()

      await login('real-author')
      await page.goto(prefix + '/teacher/analytics')
      await button('展开AI 学情分析').click()
      await button('预览发送内容').click()
      await check('我已核对以上数据')
      await button('生成学情报告').click()
      await expect(page.getByText('从 逻辑 的两个不同实例开始讲评。')).toBeVisible({ timeout: 15_000 })
      await page.goto(prefix + '/teacher/submissions')
      await button('展开AI 批量评语').click()
      await button('全选本页已评分答卷').click()
      await button('预览发送内容').click()
      await check('我已核对以上数据')
      await button('生成评语草稿').click()
      await field('pupil-private-0 的评语草稿').fill('请把条件写成真值表。', { timeout: 15_000 })
      await assertWidth()
      page.once('dialog', dialog => dialog.accept())
      await button('发布所选评语（2）').click()
      await expect(page.getByText(/已保存 2 份评语/)).toBeVisible()

      await login('pupil-private-0')
      await page.goto(prefix + path + '/result')
      await expect(page.getByText('请把条件写成真值表。')).toBeVisible()
      await page.goto(prefix + '/student/learn')
      await button('分步编程辅导').click()
      await field('我的尝试').fill('我应该先分析循环的输入吗？')
      await check('我已检查发送内容')
      await button('发送学习问题').click()
      await expect(page.getByText(/哪个变量发生了变化/)).toBeVisible({ timeout: 15_000 })
      await button('继续到 2 · 拆解思路').click()
      await expect(page.getByRole('combobox', { name: '当前步骤' })).toHaveValue('plan')
      await expect(button('发送学习问题')).toBeDisabled()
      await assertWidth()
      if (engine === 'md3e') {
        await field('我的尝试').fill('我想按条件拆成两步。')
        await check('我已检查发送内容')
        await button('发送学习问题').click()
        await expect(button('继续到 3 · 跟踪变量')).toBeVisible({ timeout: 15_000 })
        await page.goto(page.url().split('?')[0]!)
        await expect(page.getByRole('combobox', { name: '当前步骤' })).toHaveValue('plan')
        await expect(button('发送学习问题')).toBeDisabled()
      }
    } finally {
      child.stdin.end()
    }
  })
}
