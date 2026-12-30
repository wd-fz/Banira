import { expect, test, type Page } from '@playwright/test'

const warning = (page: Page) => page.getByRole('dialog', { name: '登录即将超时' })
const login = async (page: Page, username: string, lite = false) => {
  await page.clock.install()
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto(lite ? '/lite.html#/login' : '/login')
  await page.getByLabel('账号', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill('classroom-initial-2026')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).toHaveURL(username.includes('student') ? /\/student\/assignments$/ : /\/teacher$/)
  await expect(page.getByRole('navigation').first()).toBeVisible()
}

for (const engine of ['md3e', 'miuix', 'html']) {
  test('an idle student sees a warning, can continue and times out in ' + engine, async ({ page }) => {
    const activity: string[] = []
    page.on('request', req => { if (req.url().endsWith('/auth/activity')) activity.push(req.method()) })
    await login(page, 'idle-student-' + engine, engine === 'html')
    await expect(page.locator('[data-ui-engine]').first()).toHaveAttribute('data-ui-engine', engine)
    await page.clock.fastForward(230_000)
    await expect(warning(page)).toHaveCount(0)
    await page.evaluate(() => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'a' })))
    await page.clock.fastForward(12_000)
    await expect(warning(page)).toBeVisible()
    expect(activity).toEqual([])
    if (engine === 'html') expect(await page.evaluate(() => document.styleSheets.length)).toBe(0)
    await warning(page).getByRole('button', { name: '继续使用' }).click()
    await expect(warning(page)).toHaveCount(0)
    expect(activity).toEqual(['POST'])
    await page.clock.fastForward(61_000)
    await expect(page).toHaveURL(/\/student\/assignments$/)
    await page.clock.fastForward(240_000)
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByText('登录已超时，请重新登录。')).toBeVisible()
    expect(activity).toEqual(['POST'])
  })
}

test('only confirmed activity extends sibling tabs and explicit logout closes both', async ({ page, context }) => {
  await login(page, 'idle-student-md3e')
  const sibling = await context.newPage()
  await sibling.goto('/student/assignments')
  await expect(sibling.getByRole('navigation').first()).toBeVisible()
  await page.clock.fastForward(241_000)
  await expect(warning(page)).toBeVisible()
  await expect(warning(sibling)).toBeVisible()
  const extended = sibling.waitForResponse('**/auth/activity')
  await warning(sibling).getByRole('button', { name: '继续使用' }).click()
  expect((await extended).ok()).toBe(true)
  await expect(warning(page)).toHaveCount(0)
  await page.clock.fastForward(241_000)
  await warning(page).getByRole('button', { name: '退出登录' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(sibling).toHaveURL(/\/login$/)
  expect(await (await page.request.get('/api/v1/auth/me')).json()).toEqual({ viewer: null })
})

test('input is throttled and failed renewals do not delay local sign-out', async ({ page }) => {
  await login(page, 'idle-student-md3e')
  await page.clock.fastForward(100_000)
  let count = 0
  page.on('request', req => { if (req.url().endsWith('/auth/activity')) count++ })
  const extended = page.waitForResponse('**/auth/activity')
  await page.keyboard.press('Tab')
  expect((await extended).ok()).toBe(true)
  await page.keyboard.press('Tab')
  await page.clock.fastForward(210_000)
  expect(count).toBe(1)
  await expect(warning(page)).toHaveCount(0)
  await page.clock.fastForward(31_000)
  await page.route('**/auth/activity', route => route.abort('internetdisconnected'))
  await warning(page).getByRole('button', { name: '继续使用' }).click()
  await expect(warning(page).getByRole('alert')).toContainText('检查网络')
  await page.clock.fastForward(60_000)
  await expect(page).toHaveURL(/\/login$/)
})

test('teacher cookies persist across a browser restart without an idle prompt', async ({ page, browser, context, baseURL }) => {
  await login(page, 'ai-browser-teacher')
  await page.clock.fastForward(310_000)
  await expect(warning(page)).toHaveCount(0)
  const cookies = (await context.cookies()).filter(cookie => cookie.expires > Date.now() / 1000)
  const session = cookies.find(cookie => cookie.name === 'banira_session')
  expect(session?.httpOnly).toBe(true)
  expect(session!.expires).toBeGreaterThan(Date.now() / 1000 + 29 * 86400)
  const reopened = await browser.newContext({ baseURL, storageState: { cookies, origins: [] } })
  try {
    const me = await reopened.request.get('/api/v1/auth/me')
    expect(await me.json()).toMatchObject({ role: 'teacher', studentSession: null })
  } finally { await reopened.close() }
})

test('a stale student tab cannot renew or sign out the next user of the same computer', async ({ page }) => {
  await login(page, 'idle-student-md3e')
  const { csrfToken } = await (await page.request.get('/api/v1/auth/csrf')).json()
  const switched = await page.request.post('/api/v1/auth/login', {
    headers: { 'X-CSRF-Token': csrfToken }, data: { username: 'ai-browser-teacher', password: 'classroom-initial-2026' },
  })
  expect(switched.ok()).toBe(true)
  await page.clock.fastForward(30_000)
  await page.keyboard.press('Tab')
  await expect(page).toHaveURL(/\/login$/)
  expect(await (await page.request.get('/api/v1/auth/me')).json()).toMatchObject({ role: 'teacher' })
})

test('a student opening a direct link can still reach the login page after losing connectivity', async ({ page, context }) => {
  await page.clock.install()
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const { csrfToken } = await (await page.request.get('/api/v1/auth/csrf')).json()
  const response = await page.request.post('/api/v1/auth/login', {
    headers: { 'X-CSRF-Token': csrfToken }, data: { username: 'idle-student-md3e', password: 'classroom-initial-2026' },
  })
  expect(response.ok()).toBe(true)
  await page.goto('/student/assignments')
  await expect(page.getByRole('navigation').first()).toBeVisible()
  await context.setOffline(true)
  await page.clock.fastForward(305_000)
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByText('登录已超时，请重新登录。')).toBeVisible()
  await expect(page.getByRole('navigation')).toHaveCount(0)
})
