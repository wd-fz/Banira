import { expect, test } from '@playwright/test'
import { createHash } from 'node:crypto'

const password = 'classroom-initial-2026'
for (const engine of ['md3e', 'miuix', 'konsta', 'html']) {
  test('Teacher manages an MCP client in ' + engine, async ({ page, request, baseURL }) => {
    test.setTimeout(60_000)
    await page.setViewportSize({ width: engine === 'html' ? 320 : 390, height: 850 })
    await page.goto(engine === 'html' ? '/lite.html#/login?mcp=pending' : '/login?mcp=pending')
    await page.getByLabel('账号', { exact: true }).fill('roster-teacher-' + engine)
    await page.getByLabel('密码', { exact: true }).fill(password)
    await page.getByRole('button', { name: '登录', exact: true }).click()
    const panel = page.getByRole('region', { name: 'MCP 服务' })
    const button = (name: string) => panel.getByRole('button', { name, exact: true })
    if (engine === 'html') {
      await expect(panel.getByLabel('服务地址')).toHaveValue(baseURL + '/mcp', { timeout: 15_000 })
      await panel.getByText('查看客户端配置').click()
      await expect(panel.getByLabel('客户端配置')).toHaveValue(/mcpServers/)
    } else await expect(panel).toContainText(baseURL + '/mcp', { timeout: 15_000 })
    await expect(page.locator('[data-ui-engine]').first()).toHaveAttribute('data-ui-engine', engine)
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
    await panel.locator('summary').filter({ hasText: '前确认' }).click()
    if (engine === 'html') {
      await expect(panel.getByLabel('操作参数')).toHaveValue(/class_id/)
      expect(await panel.evaluate(element => element.scrollWidth <= innerWidth)).toBe(true)
    }
    await button('确认执行').click()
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
  })
}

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
  await page.getByLabel('账号', { exact: true }).fill('roster-teacher-md3e')
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  const panel = page.getByRole('region', { name: 'MCP 服务' })
  await expect(panel).toContainText(callback)
  await expect(panel.getByLabel('完整教师权限', { exact: true })).toBeChecked()
  await panel.getByLabel('教师密码确认').fill(password)
  await panel.getByRole('button', { name: '同意授权' }).click()
  await page.waitForURL(callback + '*', { timeout: 10_000 })
  expect(new URL(page.url()).searchParams.get('code')).toHaveLength(43)
  expect(new URL(page.url()).searchParams.get('state')).toBe('state')
})
