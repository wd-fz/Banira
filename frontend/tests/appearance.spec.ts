import { expect, test, type Page } from '@playwright/test'

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const token = (page: Page, role: string) => page.locator('.banira').evaluate(
  (el, key) => getComputedStyle(el).getPropertyValue('--app-' + key).trim(), role,
)
const device = (page: Page) => page.evaluate(() => JSON.parse(localStorage.getItem('banira.device-appearance')!))

test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce', colorScheme: 'light' })
})

test('Material schemes recolor real surfaces, follow the system and reset on a narrow screen', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 })
  await page.goto('/appearance')
  await expect(page.locator('#appearance [data-engine]')).toHaveCount(2)
  await expect(page.locator('.swatches button')).toHaveCount(16)
  // Reference values from SchemeTonalSpot, seed #7256B2, standard contrast.
  expect(await token(page, 'primary')).toBe('#665789')
  expect(await token(page, 'surface')).toBe('#fef7fe')
  await button(page, '2021').click()
  expect(await token(page, 'primary')).toBe('#66558e')
  expect(await token(page, 'surface')).toBe('#fef7ff')
  await button(page, '2025').click()
  const samples = new Set<string>()
  for (const name of ['柔和', '中性', '鲜艳', '表现力', '彩虹', '缤纷', '单色', '保真', '原色']) {
    await button(page, name).click()
    await expect(button(page, name)).toHaveAttribute('aria-pressed', 'true')
    samples.add((await token(page, 'primary')) + (await token(page, 'tertiary')))
  }
  expect(samples.size).toBe(9)
  await expect(page.getByText('此风格使用 2021 规范')).toBeVisible()
  await button(page, '鲜艳').click()
  await expect(button(page, '2025')).toHaveAttribute('aria-pressed', 'true')
  const primary = await token(page, 'primary')
  await page.getByRole('slider', { name: '对比度' }).press('End')
  expect(await token(page, 'primary')).not.toBe(primary)
  await page.getByRole('slider', { name: '界面字号' }).press('End')
  await expect(page.locator('html')).toHaveCSS('font-size', '20px')
  await page.getByRole('switch', { name: '深色时使用纯黑背景' }).press('Space')
  expect(await token(page, 'surface')).not.toBe('#000000')
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(page.locator('.banira')).toHaveCSS('background-color', 'rgb(0, 0, 0)')
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute('content', '#000000')
  await page.reload()
  await expect(page.locator('.banira')).toHaveCSS('background-color', 'rgb(0, 0, 0)')
  expect(await device(page)).toMatchObject({ colorStyle: 'vibrant', fontScale: 125, contrast: 100, pureBlack: true })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  await button(page, '恢复默认').click()
  expect(await device(page)).toMatchObject({ colorStyle: 'tonalSpot', fontScale: 100, contrast: 0, pureBlack: false })
  await expect(page.locator('html')).toHaveCSS('font-size', '16px')
  await expect(page.locator('.banira')).toHaveAttribute('data-color-mode', 'dark')
  expect(await token(page, 'surface')).not.toBe('#000000')
})

test('image colors stay local and invalid colors leave the active theme intact', async ({ page }) => {
  await page.goto('/appearance')
  const field = page.getByRole('textbox', { name: '十六进制颜色' })
  await field.fill('ff9318')
  await field.press('Enter')
  expect((await device(page)).accent).toBe('#ff9318')
  await field.fill('not-a-color')
  await field.press('Enter')
  await expect(field).toHaveAttribute('aria-invalid', 'true')
  expect((await device(page)).accent).toBe('#ff9318')
  const posted: string[] = []
  page.on('request', request => { if (request.method() !== 'GET') posted.push(request.url()) })
  const picker = page.getByLabel('选择取色图片')
  await picker.setInputFiles({ name: 'invalid.png', mimeType: 'image/png', buffer: Buffer.from('invalid') })
  await expect(page.getByText(/无法读取这张图片/)).toBeVisible()
  const data = await page.evaluate(() => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 112
    const ctx = canvas.getContext('2d')!
    ctx.fillStyle = '#007733'
    ctx.fillRect(0, 0, 112, 112)
    return canvas.toDataURL().split(',')[1]!
  })
  await picker.setInputFiles({ name: 'private.png', mimeType: 'image/png', buffer: Buffer.from(data, 'base64') })
  await button(page, '使用 #007733').click()
  await expect(field).toHaveValue('#007733')
  await expect(field).toHaveAttribute('aria-invalid', 'false')
  expect((await device(page)).accent).toBe('#007733')
  expect(JSON.stringify(await device(page))).not.toContain('private.png')
  expect(posted).toEqual([])
})

test('Miuix opt-in, account isolation and a round trip through the CSS-free interface', async ({ page }) => {
  await page.goto('/appearance')
  await button(page, '薄荷绿').click()
  const { csrfToken } = await (await page.request.get('/api/v1/auth/csrf')).json()
  const login = await page.request.post('/api/v1/auth/login', {
    headers: { 'X-CSRF-Token': csrfToken }, data: { username: 'theme-teacher', password: 'classroom-initial-2026' },
  })
  expect(login.ok()).toBe(true)
  // The session can finish before the initial route import. The temporary
  // route must not expose a menu that vanishes under the first click.
  let release!: () => void
  const held = new Promise<void>(resolve => { release = resolve })
  const dashboard = '**/assets/DashboardView-*.js'
  await page.route(dashboard, async route => { await held; await route.continue() }, { times: 1 })
  const downloading = page.waitForRequest(dashboard)
  await page.goto('/teacher', { waitUntil: 'domcontentloaded' })
  try {
    await downloading
    await expect(page.locator('.page-loading')).toBeVisible()
    await expect(button(page, '外观')).toHaveCount(0)
  } finally {
    release()
  }
  await button(page, '外观').click()
  await page.getByRole('link', { name: '完整外观设置' }).click()
  await expect(page.locator('.banira')).toHaveAttribute('data-accent', 'violet')
  // A floating label must repaint with its card, even without remounting the field.
  const nickname = page.getByRole('textbox', { name: '昵称' })
  for (const colorScheme of ['dark', 'light'] as const) {
    await page.emulateMedia({ colorScheme })
    await expect(page.locator('.banira')).toHaveAttribute('data-color-mode', colorScheme)
    await expect.poll(() => nickname.evaluate(field => {
      const card = field.closest('.surface-card')!
      const label = (field as HTMLInputElement).labels![0]!
      const background = getComputedStyle(card).backgroundColor
      return [label, ...label.querySelectorAll('span')].some(el => getComputedStyle(el).backgroundColor === background)
    })).toBe(true)
  }
  await page.getByRole('button', { name: /^Miuix/ }).click()
  await expect(page.locator('.banira')).toHaveAttribute('data-accent', 'blue')
  expect(await token(page, 'primary')).toBe('#1467dc')
  await expect(page.locator('.palette-editor')).toHaveCount(0)
  await page.getByRole('switch', { name: '动态配色' }).click()
  const style = page.getByRole('button', { name: /^配色风格/ })
  await expect(style).toHaveAccessibleName(/柔和/)
  await style.click()
  const styles = page.getByRole('dialog', { name: '配色风格' })
  await expect(styles.locator('[aria-pressed]')).toHaveCount(9)
  await styles.getByRole('button', { name: '表现力', exact: true }).click()
  await expect(styles).toHaveCount(0)
  await expect(style).toHaveAccessibleName(/表现力/)
  const hex = page.getByRole('textbox', { name: '十六进制颜色' })
  await hex.fill('#AB45C2')
  await hex.press('Enter')
  const primary = await token(page, 'primary')
  await page.getByRole('slider', { name: '对比度' }).press('ArrowRight')
  expect(await token(page, 'primary')).not.toBe(primary)
  await page.getByRole('slider', { name: '界面字号' }).press('End')
  await page.setViewportSize({ width: 320, height: 740 })
  await button(page, '保存外观设置').click()
  await expect(page.getByRole('status').filter({ hasText: '已保存' })).toBeVisible()
  await page.reload()
  await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', 'miuix')
  await expect(hex).toHaveValue('#AB45C2')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  const saved = { accent: '#ab45c2', colorStyle: 'expressive', miuixMonet: true, contrast: 5, fontScale: 125 }
  const account = async () => (await page.request.get('/api/v1/me/preferences')).json()
  expect(await account()).toMatchObject({ ...saved, uiEngine: 'miuix' })
  expect((await device(page)).accent).toBe('teal')

  const assets: string[] = []
  page.on('request', request => { if (request.resourceType() === 'script') assets.push(request.url()) })
  await button(page, '切换到极简 HTML').click()
  await expect(page.locator('[data-ui-engine="html"]')).toBeVisible()
  await expect(page.locator('link[rel=stylesheet],style')).toHaveCount(0)
  expect(assets.filter(url => url.includes('material-color-utilities'))).toEqual([])
  const engine = page.getByRole('combobox', { name: '界面引擎' })
  await expect(engine.locator('option')).toHaveCount(3)
  await engine.selectOption('md3e')
  await button(page, '保存外观设置').click()
  await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', 'md3e')
  await expect(hex).toHaveValue('#AB45C2')
  expect(await account()).toMatchObject({ ...saved, uiEngine: 'md3e' })
})
