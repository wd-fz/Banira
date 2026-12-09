import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

const app = process.env.BANIRA_TEST_APP_ORIGIN
const resource = process.env.BANIRA_TEST_RESOURCE_ORIGIN

async function login(page: Page, engine: string, role: string) {
  await page.addInitScript(uiEngine => {
    localStorage.setItem('banira.device-appearance', JSON.stringify({ uiEngine, animations: false }))
  }, engine)
  await page.goto(engine === 'html' ? '/lite.html' : '/login', { waitUntil: 'commit' })
  await page.getByLabel('账号', { exact: true }).fill('lifecycle-ci-' + role)
  await page.getByLabel('密码', { exact: true }).fill('Synthetic-deployment-fixture-only')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.locator('[data-ui-engine]')).toHaveAttribute('data-ui-engine', engine)
}

test.skip(!app || !resource, 'Requires the deployed ingress stack.')

for (const engine of ['md3e', 'miuix', 'konsta', 'html']) {
  test(engine + ' serves real teacher and student sessions over HTTPS', async ({ browser, request }) => {
    const teachers = await browser.newContext({ baseURL: app, serviceWorkers: 'block' })
    const pupils = await browser.newContext({ baseURL: app, serviceWorkers: 'block' })
    try {
      const teacher = await teachers.newPage()
      const pupil = await pupils.newPage()
      await login(teacher, engine, 'teacher')
      await teacher.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '作业模板' }).click()
      const resourceResponse = teacher.waitForResponse(response => (
        new URL(response.url()).origin === resource && response.url().includes('/work/')
      ))
      await teacher.getByRole('link', { name: '合成附件', exact: true }).click()
      const html = await resourceResponse
      expect(html.ok()).toBe(true)
      expect(html.headers()['content-security-policy']).toContain('frame-ancestors ' + app)
      expect((await html.request().allHeaders()).cookie).toBeUndefined()
      await expect(teacher.frameLocator('iframe').getByText('Fixture', { exact: true })).toBeVisible()

      await login(pupil, engine, 'student')
      await expect(pupil.getByRole('link', { name: '部署验收题', exact: true })).toBeVisible()
      const cookies = await pupils.cookies(app)
      expect(cookies.find(cookie => cookie.name === 'banira_session')).toMatchObject({
        domain: new URL(app!).hostname, secure: true, httpOnly: true, sameSite: 'Lax',
      })
      expect(await pupils.cookies(resource)).toEqual([])
      expect(await pupil.evaluate(() => window.isSecureContext)).toBe(true)
      const sdk = await request.get(resource + '/sdk/banira.js')
      expect(await sdk.text()).toContain('__BANIRA_PARENT_ORIGIN__=' + JSON.stringify(app))
    } finally {
      await teachers.close()
      await pupils.close()
    }
  })
}
