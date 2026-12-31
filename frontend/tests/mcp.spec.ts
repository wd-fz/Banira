import { expect, test, type Page } from '@playwright/test'
import { createHash } from 'node:crypto'

const password = 'classroom-initial-2026'

async function login(page: Page, username: string) {
  await page.getByLabel('账号', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
}

for (const engine of ['md3e', 'miuix', 'html']) {
  test('Teacher manages an MCP client in ' + engine, async ({ page, request, baseURL }) => {
    test.setTimeout(60_000)
    await page.setViewportSize({ width: engine === 'html' ? 320 : 390, height: 850 })
    const prefix = engine === 'html' ? '/lite.html#' : ''
    let statusRequests = 0
    page.on('request', req => { if (new URL(req.url()).pathname === '/api/v1/me/mcp') statusRequests++ })
    await page.goto(prefix + '/login')
    await login(page, 'roster-teacher-' + engine)
    const toggle = page.getByRole('button', { name: /^(收起 )?MCP 服务(?:\s*\d+ 个班级 · \d+ 名学生)?$/ })
    const panel = page.getByRole('region', { name: 'MCP 服务' })
    const button = (name: string) => panel.getByRole('button', { name, exact: true })
    await expect(toggle).toHaveAttribute('aria-expanded', 'false', { timeout: 15_000 })
    await expect(page).toHaveURL(/\/teacher$/)
    await expect(panel).toHaveCount(0)
    expect(statusRequests).toBe(0)
    await toggle.click()
    await expect(toggle).toHaveAttribute('aria-expanded', 'true')
    if (engine === 'html') {
      await expect(panel.getByLabel('服务地址')).toHaveValue(baseURL + '/mcp', { timeout: 15_000 })
      await panel.getByText('查看客户端配置').click()
      await expect(panel.getByLabel('客户端配置')).toHaveValue(/mcpServers/)
    } else await expect(panel).toContainText(baseURL + '/mcp', { timeout: 15_000 })
    await expect(page.locator('[data-ui-engine]').first()).toHaveAttribute('data-ui-engine', engine)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await button('创建访问凭证').click()
    await panel.getByLabel('设备名称').fill('教师电脑')
    const full = panel.getByLabel('完整教师权限', { exact: true })
    await expect(full).toBeChecked()
    const status = await page.request.get('/api/v1/me/mcp')
    expect(status.ok()).toBe(true)
    const { tools } = await status.json()
    expect(tools.map((tool: { name: string }) => tool.name)).toContain('create_student')
    await expect(panel).toContainText(`全部 ${tools.length} 个教学工具将直接执行`)
    await panel.getByLabel('教师密码确认').fill(password)
    await button('生成凭证').click()
    const token = await panel.getByLabel('访问凭证', { exact: true }).inputValue()
    expect(token.length).toBeGreaterThan(32)
    const rpc = (name: string, args: object) => request.post('/mcp', {
      headers: { Authorization: 'Bearer ' + token, Accept: 'application/json, text/event-stream' },
      data: { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } },
    })
    const group = (await (await rpc('create_class', { name: '测试班' })).json()).result.structuredContent
    const created = (await (await rpc('create_student', { class_id: group.id, displayName: '直连', username: 'direct-' + engine })).json()).result
    expect(created.structuredContent.accounts).toEqual(['direct-' + engine])
    expect(created.structuredContent.credentials).toBeUndefined()
    await button('完成并隐藏').click()
    await button('修改权限').click()
    await full.uncheck()
    await expect(panel).toContainText(`已选 3 / ${tools.length} 个工具`)
    await button('选中全部工具').click()
    await panel.getByLabel('教师密码确认').fill(password)
    await button('保存权限').click()
    await expect(panel).toContainText('权限已更新')
    const pending = (await (await rpc('create_student', { class_id: group.id, displayName: '示例', username: 'mcp-' + engine })).json()).result
    expect(pending.structuredContent.executed).toBe(false)
    await button('刷新连接与待办').click()
    await expect(panel.getByRole('heading', { name: '待确认操作' })).toBeVisible()
    await toggle.click()
    await expect(panel).toHaveCount(0)
    await expect(page).toHaveURL(/\/teacher$/)
    await page.goto(pending.structuredContent.url)
    await expect(page).toHaveURL(/\/teacher\?mcp=pending$/)
    await expect(toggle).toHaveAttribute('aria-expanded', 'true')
    await panel.locator('summary').filter({ hasText: '前确认' }).click()
    if (engine === 'html') {
      await expect(panel.getByLabel('操作参数')).toHaveValue(/class_id/)
      expect(await panel.evaluate(element => element.scrollWidth <= innerWidth)).toBe(true)
    }
    const updated = page.waitForResponse('/api/v1/teacher/dashboard')
    await button('确认执行').click()
    const { counts } = await (await updated).json()
    await expect(page.getByText(engine === 'html' ? '学生 ' + counts.students : counts.students + ' 名学生')).toBeVisible()
    await expect(panel.getByLabel('执行结果')).toHaveValue(/temporaryPassword/)
    await button('关闭结果').click()
    await button('修改权限').click()
    await button('选中全部只读').click()
    await panel.getByLabel('教师密码确认').fill(password)
    await button('保存权限').click()
    await expect(panel).toContainText('权限已更新')
    expect((await (await rpc('create_class', { name: '拒绝写入' })).json()).result.isError).toBe(true)
    page.once('dialog', dialog => dialog.accept())
    await button('撤销连接').click()
    await expect(panel).toContainText('尚无连接')
    expect((await rpc('list_classes', {})).status()).toBe(401)
    await panel.locator('summary').filter({ hasText: '操作日志' }).click()
    await expect(panel).toContainText('创建完整教师权限凭证')
    await expect(panel).toContainText('执行成功')
    if (engine === 'html') await expect(page.locator('link[rel="stylesheet"]')).toHaveCount(0)
    await page.goto(prefix + '/settings')
    await expect(page.getByRole('heading', { name: '个人资料' })).toBeVisible()
    await expect(panel).toHaveCount(0)
    await expect(toggle).toHaveCount(0)
  })
}

test('Legacy MCP links open the teacher dashboard after login', async ({ page }) => {
  await page.goto('/settings?mcp=pending')
  await login(page, 'roster-teacher-md3e')
  await expect(page).toHaveURL(/\/teacher\?mcp=pending$/)
  await expect(page.getByRole('button', { name: '复制地址' })).toBeVisible()
})

test('A bookmarked dashboard panel survives login and the initial password change', async ({ page }) => {
  await page.goto('/teacher?mcp=pending')
  await login(page, 'mcp-new-teacher')
  await expect(page).toHaveURL(/\/change-password\?mcp=pending$/)
  await page.getByLabel('初始密码', { exact: true }).fill(password)
  await page.getByLabel('新密码', { exact: true }).fill('updated-mcp-password')
  await page.getByLabel('确认新密码', { exact: true }).fill('updated-mcp-password')
  await page.getByRole('button', { name: '保存新密码' }).click()
  await expect(page).toHaveURL(/\/teacher\?mcp=pending$/)
  await expect(page.getByRole('button', { name: '复制地址' })).toBeVisible()
})

test('A student cannot enter the teacher MCP panel through a pending link', async ({ page }) => {
  await page.goto('/login?mcp=pending')
  await login(page, 'ai-browser-student')
  await expect(page).toHaveURL(/\/student\/assignments$/)
  await expect(page.getByRole('region', { name: 'MCP 服务' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'MCP 服务' })).toHaveCount(0)
})

test('OAuth consent survives login and returns only an authorization code to the client', async ({ page, request, baseURL }) => {
  const callback = 'http://127.0.0.1:8195/callback'
  const client = await request.post('/oauth/register', { data: { client_name: '教师终端', redirect_uris: [callback] } })
  const query = new URLSearchParams({
    client_id: (await client.json()).client_id, redirect_uri: callback, response_type: 'code', state: 'state',
    resource: baseURL + '/mcp', code_challenge_method: 'S256',
    code_challenge: createHash('sha256').update('a'.repeat(50)).digest('base64url'),
  })
  await page.route(callback + '*', route => route.fulfill({ contentType: 'text/plain', body: 'ok' }))
  await page.goto('/oauth/authorize?' + query)
  await login(page, 'roster-teacher-md3e')
  const panel = page.getByRole('region', { name: 'MCP 服务' })
  await expect(panel).toContainText(callback)
  await expect(page).toHaveURL(/\/teacher\?mcp=[\w-]+$/)
  await expect(panel.getByLabel('完整教师权限', { exact: true })).toBeChecked()
  await panel.getByLabel('教师密码确认').fill(password)
  await panel.getByRole('button', { name: '同意授权' }).click()
  await page.waitForURL(callback + '*', { timeout: 10_000 })
  expect(new URL(page.url()).searchParams.get('code')).toHaveLength(43)
  expect(new URL(page.url()).searchParams.get('state')).toBe('state')
})
