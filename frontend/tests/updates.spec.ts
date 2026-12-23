import { expect, test } from '@playwright/test'
import type { AddressInfo } from 'node:net'
import { createServer } from 'vite'

for (const engine of ['md3e', 'miuix', 'konsta', 'html']) {
  test('system updates render at 390 px with the ' + engine + ' interface', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.addInitScript(uiEngine => {
      localStorage.setItem('banira.device-appearance', JSON.stringify({ uiEngine, animations: false }))
    }, engine)
    await page.goto(engine === 'html' ? '/lite.html' : '/login')
    await page.getByLabel('账号', { exact: true }).fill('update-admin-' + engine)
    await page.getByLabel('密码', { exact: true }).fill('classroom-initial-2026')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    const updates = page.getByRole('link', { name: '系统更新', exact: true })
    await updates.focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: '系统更新', exact: true })).toBeVisible()
    await expect(page.getByText('未启用', { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: '申请更新' })).toHaveCount(0)
    await expect(page.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', engine)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    if (engine === 'html') expect(await page.evaluate(() => document.styleSheets.length)).toBe(0)
  })
}

test('Pages displays fictional update status without update service requests', async ({ page }) => {
  const server = await createServer({ mode: 'pages', logLevel: 'error', server: { host: '127.0.0.1', port: 0 } })
  await server.listen()
  try {
    const port = (server.httpServer!.address() as AddressInfo).port
    const calls: string[] = []
    page.on('request', request => {
      if (/\/api\/v1\/admin\/updates|ghcr\.io|api\.github\.com/.test(request.url())) calls.push(request.url())
    })
    await page.goto('http://127.0.0.1:' + port + '/Banira/#/admin?tab=updates')
    // Wait for Vite to compile and mount the lazy admin route before checking its content.
    await expect(page.locator('.banira')).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText('前端演示 · 以下是虚构的维护记录')).toBeVisible()
    await expect(page.getByRole('heading', { name: '可用更新 v0.3.1' })).toBeVisible()
    await expect(page.getByRole('button', { name: '检查更新' })).toHaveCount(0)
    expect(calls).toEqual([])
  } finally {
    await server.close()
  }
})
