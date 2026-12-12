import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import type { HomeworkContext } from '../../sdk/src/protocol'

const app = process.env.BANIRA_TEST_APP_ORIGIN
const resource = process.env.BANIRA_TEST_RESOURCE_ORIGIN
// Only the separately verified v0.4.0 release fixture uses the original name.
const historical = process.env.BANIRA_TEST_RELEASE === 'v0.4.0'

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
  test(engine + ' serves real teacher and student sessions over HTTPS', async ({ context, page, request }) => {
    await test.step('Teacher signs in and previews the isolated HTML attachment', async () => {
      const teacher = page
      await login(teacher, engine, 'teacher')
      await teacher.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '作业模板' }).click()
      const resourceResponse = teacher.waitForResponse(response => (
        new URL(response.url()).origin === resource && response.url().includes('/work/')
      ), { timeout: 40_000 })
      await teacher.getByRole('link', { name: '合成附件', exact: true }).click()
      const html = await resourceResponse
      expect(html.ok()).toBe(true)
      expect(html.headers()['content-security-policy']).toContain('frame-ancestors ' + app)
      expect((await html.request().allHeaders()).cookie).toBeUndefined()
      const frame = teacher.frameLocator('iframe')
      await expect(frame.getByText('Fixture', { exact: true })).toBeVisible()
      await expect.poll(() => frame.locator('body').evaluate(async () => {
        const sdk = (window as Window & { HomeworkSDK?: { ready(): Promise<HomeworkContext> } }).HomeworkSDK
        const context = await sdk?.ready()
        return { readOnly: context?.readOnly, question: context?.questions[0]?.id }
      }), { timeout: 15_000 }).toEqual({ readOnly: true, question: 'answer' })
    })

    await test.step('Student signs in with a separate session on the same origin', async () => {
      await context.clearCookies()
      const pupil = await context.newPage()
      await login(pupil, engine, 'student')
      await expect(pupil.getByRole('link', { name: '部署验收题', exact: true })).toBeVisible()
      const cookies = await context.cookies(app)
      const expected = historical ? 'banira_session' : '__Host-banira_session'
      const sessions = cookies.filter(cookie => cookie.name.endsWith('banira_session'))
      expect(sessions).toHaveLength(1)
      expect(sessions[0]).toMatchObject({
        name: expected,
        path: '/',
        domain: new URL(app!).hostname, secure: true, httpOnly: true, sameSite: 'Lax',
      })
      expect(await context.cookies(resource)).toEqual([])
      expect(await pupil.evaluate(() => window.isSecureContext)).toBe(true)
      const sdk = await request.get(resource + '/sdk/banira.js')
      if (!historical) {
        expect(sdk.headers()['strict-transport-security']).toBe('max-age=31536000')
        expect(sdk.headers()['server']).toBeUndefined()
      }
      expect(await sdk.text()).toContain('__BANIRA_PARENT_ORIGIN__=' + JSON.stringify(app))
    })
  })
}

test('PWA registration uses the deployed HTTPS origin and port', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: app, serviceWorkers: 'allow' })
  try {
    const page = await context.newPage()
    await login(page, 'md3e', 'student')
    const expected = new URL('/', app!).href
    await expect.poll(() => page.evaluate(async () => {
      const registration = await navigator.serviceWorker.getRegistration()
      return registration?.scope
    }), { timeout: 45_000 }).toBe(expected)
    expect(await page.evaluate(() => window.location.origin)).toBe(app)
  } finally {
    await context.close()
  }
})
