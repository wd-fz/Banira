import { test, expect, type Page } from '@playwright/test'
import { createServer, type ViteDevServer } from 'vite'
import type { AddressInfo } from 'node:net'

let server: ViteDevServer
let demo: string
test.beforeAll(async () => {
  server = await createServer({
    mode: 'pages', logLevel: 'error', server: { host: '127.0.0.1', port: 0 },
    // Discover the worker dependencies before the first test run so Vite doesn't reload an in-progress submission.
    optimizeDeps: { include: ['@micropython/micropython-webassembly-pyscript/micropython.mjs', 'pyodide'] },
  })
  await server.listen()
  demo = 'http://127.0.0.1:' + (server.httpServer!.address() as AddressInfo).port + '/Banira/#'
})
test.afterAll(async () => { await server?.close() })

async function setup(page: Page, engine: string) {
  await page.addInitScript(engine => {
    localStorage.setItem('banira.device-appearance', JSON.stringify({ uiEngine: engine, animations: true }))
  }, engine)
  await page.goto(demo + '/student/assignments')
  await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', engine, { timeout: 15_000 })
  await expect(page.locator('main h1')).toBeVisible()
  await page.evaluate(() => document.fonts.ready.then(() => true))
}

test('Pages runs submitted code and gives proportional credit for the boundary case', async ({ page }) => {
  await page.goto(demo + '/student/assignments/python-basics/work')
  await page.getByRole('button', { name: /^第 6 题，/ }).click()
  await page.getByRole('textbox', { name: '比较运算符', exact: true }).fill('>')
  await page.getByRole('textbox', { name: '不及格时的输出', exact: true }).fill("'不及格'")
  await page.getByRole('button', { name: '提交本题', exact: true }).click()
  await page.getByRole('button', { name: '确认提交本题', exact: true }).click()
  const feedback = page.locator('.answer-feedback')
  await expect(feedback).toContainText('通过 2 / 3 组', { timeout: 30_000 })
  await expect(feedback).toContainText('26.67 / 40 分')
})

test('a retired device theme falls back to MD3E while keeping dark mode, accent and reduced motion', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.addInitScript(() => {
    localStorage.setItem('banira.device-appearance', JSON.stringify({
      uiEngine: 'konsta', material: 'liquid', colorMode: 'dark', accent: 'teal', animations: false,
    }))
  })
  await page.goto(demo + '/student/assignments')
  const root = page.locator('.banira')
  await expect(root).toHaveAttribute('data-ui-engine', 'md3e', { timeout: 15_000 })
  await expect(root).toHaveAttribute('data-accent', 'teal')
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('banira.device-appearance')!))
  expect(saved).toMatchObject({ uiEngine: 'md3e', colorMode: 'dark', accent: 'teal', animations: false })
  expect(saved).not.toHaveProperty('material')
  await expect(root).toHaveAttribute('data-theme', 'dark')
  await expect(root).toHaveAttribute('data-motion', 'reduced')
  const tabBar = page.locator('.bottom-nav')
  await expect(tabBar).toBeVisible()
  await expect(tabBar).not.toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
  await expect(tabBar).toHaveCSS('backdrop-filter', 'none')
  await expect(page.locator('.bottom-nav a[aria-current="page"]')).toBeVisible()

  await page.goto(demo + '/teacher/classes')
  const trigger = page.getByRole('button', { name: '新建班级' })
  await trigger.click()
  const sheet = page.getByRole('dialog', { name: '新建班级' })
  await expect(sheet).toHaveAttribute('data-presentation', 'sheet')
  await expect(sheet).not.toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
  await expect(sheet).toHaveCSS('backdrop-filter', 'none')
  await expect(page.locator('link[data-banira-engine]')).toHaveCount(0)
  await expect(sheet.getByLabel('班级名称', { exact: true })).toBeEditable()
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0)
  await page.keyboard.press('Escape')
  await expect(sheet).toHaveCount(0)
  await expect(trigger).toBeFocused()

  const appearance = page.getByRole('button', { name: '外观' })
  await appearance.click()
  const settings = page.getByRole('dialog', { name: '外观' })
  const engineOptions = settings.locator('.md3-segments[aria-label="界面引擎"]')
  await expect(engineOptions.getByRole('button')).toHaveCount(2)
  await expect(engineOptions.getByRole('button', { name: 'MD3E', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(settings.getByRole('button', { name: '切换到极简 HTML' })).toBeVisible()
  await settings.getByRole('button', { name: 'Miuix' }).click()
  await expect(root).toHaveAttribute('data-ui-engine', 'miuix')
  await page.keyboard.press('Escape')
  await expect(settings).toHaveCount(0)
  await expect(appearance).toBeFocused()
})

/** Records, every frame, the route motions playing and whether retired layers stay inert. */
async function observe(page: Page) {
  return page.evaluateHandle(() => {
    const log = { exits: [] as boolean[], kinds: [] as string[], duplicates: [] as string[], ghosts: 0, overlap: 0 }
    function sample() {
      const exit = document.querySelector<HTMLElement>('.route-outgoing')
      if (exit) log.exits.push(exit.inert && exit.getAttribute('aria-hidden') === 'true' && !exit.querySelector('[id]'))
      const ids = new Set<string>()
      for (const el of document.querySelectorAll('[id]')) {
        if (ids.has(el.id)) log.duplicates.push(el.id)
        ids.add(el.id)
      }
      for (const animation of document.getAnimations()) {
        if (animation.id.startsWith('banira-route-') && !log.kinds.includes(animation.id.slice(13))) log.kinds.push(animation.id.slice(13))
      }
      const ghosts = [...document.querySelectorAll<HTMLElement>('.motion-ghost')].filter(ghost => getComputedStyle(ghost).visibility === 'visible')
      log.ghosts = Math.max(log.ghosts, ghosts.length)
      // Both pages showing at once is what fade-through rules out.
      const incoming = document.querySelector<HTMLElement>('.route-surface:not(.route-outgoing)')
      if (exit && incoming) {
        const both = Math.min(Number(getComputedStyle(exit).opacity), Number(getComputedStyle(incoming).opacity))
        log.overlap = Math.max(log.overlap, both)
      }
      requestAnimationFrame(sample)
    }
    requestAnimationFrame(sample)
    return log
  })
}

for (const engine of ['md3e', 'miuix']) {
  test(engine + ' push, back and sheet preserve interactive ownership', async ({ page }) => {
    await setup(page, engine)
    const log = await observe(page)
    const link = page.locator('.assignment-action').first()
    await expect(link).toHaveRole('link')
    await link.click()
    await expect(page.locator('#page-title')).toBeFocused()
    await expect.poll(() => log.evaluate(l => l.kinds)).toContain('push')
    await expect(page.locator('.route-outgoing')).toHaveCount(0)
    await page.goBack()
    await expect(page.locator('#page-title')).toContainText('林小满')
    await expect(page.locator('#page-title')).toBeFocused()
    await expect.poll(() => log.evaluate(l => l.kinds)).toContain('back')
    await expect(page.locator('.route-outgoing')).toHaveCount(0)
    expect(await log.evaluate(l => l.exits.length > 0 && l.exits.every(Boolean))).toBe(true)
    expect(await log.evaluate(l => l.duplicates)).toEqual([])
    await page.goto(demo + '/teacher/classes')
    const trigger = page.getByRole('button', { name: '新建班级' })
    await trigger.click()
    await expect(page.getByRole('dialog')).toHaveAttribute('data-presentation', 'sheet')
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(trigger).toBeFocused()
  })

  test(engine + ' text fields and answer controls preserve form and keyboard behavior', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await setup(page, engine)
    await page.goto(demo + '/teacher/classes')
    await page.getByRole('button', { name: '新建班级' }).click()
    const name = page.getByLabel('班级名称', { exact: true })
    await expect(name).toHaveAttribute('maxlength', '100')
    expect(await name.evaluate((input: HTMLInputElement) => input.validity.valueMissing)).toBe(true)
    await name.fill('组件校验班')
    expect(await name.evaluate((input: HTMLInputElement) => input.validity.valid)).toBe(true)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)

    await page.goto(demo + '/settings')
    const password = page.getByLabel('当前密码', { exact: true })
    await password.fill('fictional-password')
    await expect(password).toHaveAttribute('type', 'password')
    await expect(password).toHaveAttribute('autocomplete', 'current-password')
    await page.getByRole('button', { name: '显示密码', exact: true }).first().click()
    await expect(password).toHaveAttribute('type', 'text')
    await expect(password).toHaveValue('fictional-password')

    await page.goto(demo + '/student/assignments/python-basics/work')
    const first = page.getByRole('radio', { name: 'A. print()', exact: true })
    const second = page.getByRole('radio', { name: 'B. input()', exact: true })
    await first.press('Space')
    await expect(first).toBeChecked()
    await first.press('ArrowRight')
    await expect(second).toBeFocused()
    await expect(second).toBeChecked()
    await expect(first).not.toBeChecked()
    await page.getByRole('button', { name: '下一题', exact: true }).click()
    const int = page.getByRole('checkbox', { name: 'A. int', exact: true })
    const str = page.getByRole('checkbox', { name: 'B. str', exact: true })
    await int.press('Space')
    await str.press('Space')
    await expect(int).toBeChecked()
    await expect(str).toBeChecked()
    await int.press('Space')
    await expect(int).not.toBeChecked()
    await expect(str).toBeChecked()
  })
}

test('MD3E assignment links navigate with Enter and retain browser history', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await setup(page, 'md3e')
  const listURL = page.url()
  const link = page.locator('.assignment-action').first()
  await expect(link).toHaveRole('link')
  await expect(link).toHaveAttribute('href', /\/student\/assignments\/[^/]+/)
  const destination = await link.evaluate((anchor: HTMLAnchorElement) => anchor.href)
  await link.press('Enter')
  await expect(page).toHaveURL(destination)
  await page.goBack()
  await expect(page).toHaveURL(listURL)
  await expect(link).toHaveRole('link')
})

test('MD3E color mode labels fit and all modes are selectable on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 })
  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' })
  await setup(page, 'md3e')
  await page.locator('.bottom-nav').getByRole('link', { name: '个人与外观' }).click()

  const settings = page.locator('#appearance .mode-options')
  const system = settings.getByRole('button', { name: '跟随系统', exact: true })
  const light = settings.getByRole('button', { name: '浅色', exact: true })
  const dark = settings.getByRole('button', { name: '深色', exact: true })
  const root = page.locator('.banira')
  await expect(light).toHaveText('浅色')
  await expect(dark).toHaveText('深色')
  await expect(system).toHaveAttribute('aria-pressed', 'true')
  expect(await settings.locator('.segmented-control').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
  const labels = settings.locator('.md3-segments [data-segment-label]')
  await expect(labels).toHaveCount(3)
  expect(await labels.evaluateAll(nodes => nodes.every(el => el.scrollWidth <= el.clientWidth))).toBe(true)

  await light.click()
  await expect(root).toHaveAttribute('data-color-mode', 'light')
  await expect(light).toHaveAttribute('aria-pressed', 'true')
  await dark.press('Space')
  await expect(root).toHaveAttribute('data-color-mode', 'dark')
  await expect(dark).toHaveAttribute('aria-pressed', 'true')
  await system.click()
  await page.emulateMedia({ colorScheme: 'light' })
  await expect(root).toHaveAttribute('data-color-mode', 'light')
  await expect(system).toHaveAttribute('aria-pressed', 'true')
})

test('Miuix draws native-style groups and retains other engines’ accent settings', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 720 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const miuixRequests: string[] = []
  page.on('request', request => {
    if (request.resourceType() === 'stylesheet' && request.url().includes('miuix')) miuixRequests.push(request.url())
  })

  await setup(page, 'md3e')
  expect(miuixRequests).toEqual([])
  await page.getByRole('button', { name: '外观', exact: true }).click()
  await page.getByRole('button', { name: 'Miuix', exact: true }).click()
  await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', 'miuix')
  await expect(page.locator('.banira')).toHaveAttribute('data-accent', 'blue')
  await expect(page.locator('.m-top-app-bar')).toContainText('我的作业')
  expect(miuixRequests.some(url => url.includes('miuix-vue'))).toBe(true)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: '外观', exact: true })).toBeFocused()
  await expect(page.locator('.hero-art')).toHaveCount(0)
  await expect(page.locator('.assignments-list')).toHaveCSS('row-gap', '0px')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)

  const todo = page.getByRole('tablist', { name: '按作业状态筛选' }).getByRole('tab', { name: '待完成' })
  await todo.press('Space')
  await expect(todo).toHaveAttribute('aria-selected', 'true')
  await expect(page).toHaveURL(/status=todo/)

  await page.locator('.bottom-nav').getByRole('link', { name: '个人与外观' }).click()
  const animations = page.getByRole('switch', { name: '显示界面动画' })
  await expect(animations).toBeChecked()
  await animations.press('Space')
  await expect(animations).not.toBeChecked()
  const darkOption = page.getByRole('button', { name: '深色', exact: true })
  await expect(darkOption).toHaveClass(/m-basic-component/)
  await darkOption.press('Space')
  await expect(page.locator('.banira')).toHaveClass(/m-theme-dark/)
  await expect(darkOption).toHaveAttribute('aria-pressed', 'true')

  await page.getByRole('button', { name: /^Material 3 Expressive/ }).click()
  await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', 'md3e')
  await expect(page.locator('.banira')).toHaveAttribute('data-accent', 'violet')
  await expect(page.locator('.m-basic-component')).toHaveCount(0)
})

test('Native selects keep their labels, form constraints and filter state', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await setup(page, 'miuix')
  await page.goto(demo + '/teacher/publish')
  const version = page.getByLabel('作业版本', { exact: true })
  await expect(version).toHaveValue('')
  expect(await version.evaluate((select: HTMLSelectElement) => select.validity.valueMissing)).toBe(true)
  const [chosen] = await version.selectOption({ index: 1 })
  await expect(version).toHaveValue(chosen!)
  expect(await version.evaluate((select: HTMLSelectElement) => select.validity.valid)).toBe(true)

  await page.goto(demo + '/teacher/submissions')
  const status = page.getByLabel('状态', { exact: true })
  await status.selectOption('GRADED')
  await expect(page).toHaveURL(/status=GRADED/)
  await expect(status).toHaveValue('GRADED')
  await page.reload()
  await expect(status).toHaveValue('GRADED')
})

test('switching section from far down the page fades through without two pages showing', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 500 })
  await setup(page, 'md3e')
  await page.mouse.wheel(0, 900)
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(200)
  const log = await observe(page)
  await page.locator('.bottom-nav a').nth(1).click()
  await expect(page.locator('#page-title')).toHaveText('成绩记录')
  await expect(page.locator('.route-outgoing')).toHaveCount(0)
  expect(await log.evaluate(l => l.kinds)).toEqual(expect.arrayContaining(['fade-in', 'fade-out']))
  expect(await log.evaluate(l => l.overlap)).toBeLessThan(.5)
})

test('rapid navigation retains the final screen and focus', async ({ page }) => {
  await setup(page, 'md3e')
  const log = await observe(page)
  const nav = page.locator('.sidebar nav')
  // Start each next input while a previous pair of layers still exists.
  const targets = ['成绩记录', '我的作业', '成绩记录', '我的作业', '成绩记录']
  const points = await nav.locator('a').evaluateAll(links => Object.fromEntries(links.map(link => {
    const rect = link.getBoundingClientRect()
    return [link.textContent!.trim(), { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 }]
  })))
  for (const label of targets) {
    const point = points[label]!
    await page.mouse.click(point.x, point.y)
    await page.waitForTimeout(75)
  }
  await expect(page.locator('#page-title')).toHaveText('成绩记录')
  await expect(page.locator('#page-title')).toBeFocused()
  await expect(page.locator('.route-outgoing')).toHaveCount(0)
  await expect(page.locator('#main-content')).toHaveCount(1)
  expect(await log.evaluate(l => l.duplicates)).toEqual([])
  expect(await log.evaluate(l => l.exits.length > 0 && l.exits.every(Boolean))).toBe(true)
})

test('assignment icon and title fly to the detail heading and leave no copies behind', async ({ page }) => {
  await setup(page, 'miuix')
  const log = await observe(page)
  await page.locator('.assignment-icon').first().click()
  await expect(page.locator('#page-title')).toBeFocused()
  await expect.poll(() => log.evaluate(l => l.kinds)).toContain('expand')
  await expect.poll(() => log.evaluate(l => l.ghosts)).toBe(2)
  await expect(page.locator('.motion-ghost')).toHaveCount(0)
  await expect(page.locator('.route-outgoing')).toHaveCount(0)
  await expect(page.locator('.heading-symbol')).toBeVisible()
  await expect(page.locator('[data-share="title"]')).toHaveCSS('opacity', '1')
})

test('reduced motion commits route, dialog and backdrop without animations', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await setup(page, 'miuix')
  const count = () => page.evaluate(() => document.getAnimations().length)
  await page.locator('.assignment-action').first().click()
  await expect(page.locator('#page-title')).toBeFocused()
  expect(await count()).toBe(0)
  await page.getByRole('button', { name: '正式提交', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  expect(await count()).toBe(0)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(await count()).toBe(0)
})

test('mobile push resets scroll and back restores the list position', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 650 })
  await setup(page, 'md3e')
  const button = page.locator('.assignment-action').nth(1)
  await button.scrollIntoViewIfNeeded()
  await expect(button).toBeInViewport()
  const offset = await page.evaluate(() => scrollY)
  expect(offset).toBeGreaterThan(100)
  await button.click()
  await expect(page.locator('#page-title')).toBeFocused()
  expect(await page.evaluate(() => scrollY)).toBe(0)
  await expect(page.locator('.route-outgoing')).toHaveCount(0)
  await page.goBack()
  await expect(page.locator('#page-title')).toHaveText(/林小满/)
  await expect.poll(async () => Math.abs(await page.evaluate(() => scrollY) - offset)).toBeLessThanOrEqual(1)
})

test('a push interrupted mid-flight turns around from where it is painted', async ({ page }) => {
  await setup(page, 'md3e')
  const trace = await page.evaluateHandle(() => {
    const result = { before: NaN, after: NaN }
    function step() {
      const surface = document.querySelector<HTMLElement>('.route-surface[data-route-motion="push"]')
      const moving = surface?.getAnimations().find(a => a.id === 'banira-route-push')
      if (!surface || !moving?.effect) {
        requestAnimationFrame(step)
        return
      }

      // Loading a lazy destination can take longer than the entire push. Hold a real
      // intermediate pose so we measure the handoff, not travel while the route loads.
      moving.pause()
      moving.currentTime = (moving.effect.getTiming().delay ?? 0) + 72
      result.before = new DOMMatrix(getComputedStyle(surface).transform).m41
      const observer = new MutationObserver(() => {
        if (!surface.classList.contains('route-outgoing')) return
        observer.disconnect()
        result.after = new DOMMatrix(getComputedStyle(surface).transform).m41
      })
      observer.observe(surface, { attributes: true, attributeFilter: ['class'] })
      document.querySelector<HTMLAnchorElement>('.sidebar a[href*="/student/grades"]')!.click()
    }
    requestAnimationFrame(step)
    return result
  })
  await page.locator('.assignment-action').first().click()
  await expect.poll(() => trace.evaluate(v => v.after)).not.toBeNaN()
  const { before, after } = await trace.jsonValue()
  // It continues from its painted offset; restarting would jump by the full 40px travel.
  expect(before).toBeGreaterThan(1)
  expect(before).toBeLessThan(39)
  expect(Math.abs(after - before)).toBeLessThan(1)
  await expect(page.locator('#page-title')).toHaveText('成绩记录')
  await expect(page.locator('#page-title')).toBeFocused()
})

test('a sheet follows a drag, springs back from a short one and closes on a long one', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page, 'miuix')
  await page.goto(demo + '/teacher/classes')
  const trigger = page.getByRole('button', { name: '新建班级' })
  await trigger.click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toHaveAttribute('data-presentation', 'sheet')
  await expect.poll(() => dialog.evaluate(d => d.getAnimations().length)).toBe(0)
  const head = (await dialog.locator('.dialog-heading').boundingBox())!
  await page.mouse.move(head.x + 40, head.y + 20)
  await page.mouse.down()
  await page.mouse.move(head.x + 40, head.y + 60, { steps: 8 })
  expect(await dialog.evaluate(d => new DOMMatrix(getComputedStyle(d).transform).m42)).toBeGreaterThan(30)
  await page.mouse.up()
  await expect.poll(() => dialog.evaluate(d => getComputedStyle(d).transform)).toBe('none')
  await page.mouse.move(head.x + 40, head.y + 20)
  await page.mouse.down()
  await page.mouse.move(head.x + 40, head.y + 320, { steps: 8 })
  await page.mouse.up()
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('a quick attempt opens without holding a loading card, and focused titles draw no ring', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page, 'md3e')
  const attempt = page.locator('.assignment-action').first()
  // Warm the lazy route so this checks navigation without Vite compilation time.
  await attempt.click()
  await expect(page.locator('#question-title')).toBeVisible()
  await page.goBack()
  await expect(page.locator('.attempt-loader, .route-outgoing')).toHaveCount(0)
  const seen = await page.evaluateHandle(() => {
    const log = { loader: false }
    new MutationObserver(() => { if (document.querySelector('.attempt-loader')) log.loader = true })
      .observe(document.body, { childList: true, subtree: true })
    return log
  })
  const started = Date.now()
  await attempt.click()
  await expect(page.locator('#question-title')).toBeVisible()
  expect(Date.now() - started).toBeLessThan(1500)
  // The card is only for slow loads; a quick open goes straight to the attempt.
  expect(await seen.evaluate(log => log.loader)).toBe(false)
  // An attempt keeps the phone's bottom bar for its own buttons, so the way out is the link above the title.
  await expect(page.locator('.bottom-nav')).toBeHidden()
  await page.locator('.back-link').click()
  const title = page.locator('#page-title')
  await expect(title).toBeFocused()
  await expect(title).toHaveCSS('outline-style', 'none')
})

test('the assignment search opens as one capsule with its ring around the whole of it', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setup(page, 'md3e')
  const search = page.locator('.assignment-search')
  await search.getByRole('button', { name: '展开作业搜索' }).click()
  const input = search.getByRole('searchbox', { name: '作业名称' })
  await expect(input).toBeFocused()
  await expect(input).toHaveCSS('outline-style', 'none')
  await expect(input).toHaveCSS('border-top-width', '0px')
  await expect.poll(() => search.evaluate(el => getComputedStyle(el).boxShadow)).not.toBe('none')
  const [capsule, field] = await Promise.all([search.boundingBox(), input.boundingBox()])
  expect(field!.x).toBeGreaterThanOrEqual(capsule!.x)
  expect(field!.x + field!.width).toBeLessThanOrEqual(capsule!.x + capsule!.width + .5)
  expect(field!.y).toBeGreaterThanOrEqual(capsule!.y - .5)
  expect(field!.y + field!.height).toBeLessThanOrEqual(capsule!.y + capsule!.height + .5)
})

test('student mobile progress, answer bubbles and recovery work before hand-in', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' })
  await setup(page, 'md3e')
  const labels = page.locator('.md3-segments [data-segment-label]')
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 844 })
    await expect(labels).toHaveCount(6)
    expect(await labels.evaluateAll(nodes => nodes.every(el => el.scrollWidth <= el.clientWidth))).toBe(true)
  }
  await page.locator('.assignment-action').first().click()
  await expect(page.locator('#question-title')).toBeInViewport({ ratio: 1 })
  await expect(page.locator('.choice').nth(2)).toBeInViewport({ ratio: 1 })
  const third = await page.locator('.choice').nth(2).boundingBox()
  expect(third!.y + third!.height).toBeLessThanOrEqual((await page.locator('.question-controls').boundingBox())!.y)
  // Only the chosen option's bubble is filled in, and the fill is a colour of its own in both modes.
  const filled = () => page.locator('.choice .answer-bubble').evaluateAll(nodes => {
    const painted = nodes.map(el => getComputedStyle(el).backgroundColor)
    return nodes.map((el, index) => el.hasAttribute('data-filled') && painted.filter(color => color === painted[index]).length === 1)
  })
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme })
    await expect(page.locator('.banira')).toHaveAttribute('data-theme', colorScheme)
    await expect.poll(filled).toEqual([false, false, false])
    await page.getByRole('radio').nth(1).check()
    await expect.poll(filled).toEqual([false, true, false])
    await page.getByRole('button', { name: '清空作答' }).click()
    await expect.poll(filled).toEqual([false, false, false])
  }
  await page.getByRole('button', { name: '撤销清空' }).click()
  await expect.poll(filled).toEqual([false, true, false])
  await page.setViewportSize({ width: 320, height: 640 })
  await page.evaluate(() => scrollTo(0, 0))
  await expect(page.locator('#question-title')).toBeInViewport({ ratio: 1 })
  await page.getByRole('button', { name: '正式提交', exact: true }).click()
  const changes = page.getByRole('navigation', { name: '跳至未完成的题目' })
  await expect(changes.getByRole('button')).toHaveCount(5)
  await changes.getByRole('button', { name: '跳至第 3 题' }).click()
  await expect(page.locator('#question-title')).toBeFocused()
  await expect(page.getByRole('radio', { name: '错误' })).toBeVisible()
  await expect.poll(filled).toEqual([false, false])
  await page.getByRole('radio', { name: '错误' }).check()
  await expect.poll(filled).toEqual([false, true])
})

for (const engine of ['md3e', 'miuix']) {
  test(engine + ' keeps date fields apart, text links visible and grades in the mobile viewport', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.setViewportSize({ width: 390, height: 844 })
    await setup(page, engine)
    for (const [route, selector] of [
      ['/teacher/publish/python-basics', '.controls input[type=datetime-local], .controls button[type=submit]'],
      ['/teacher/analytics', '.an-filters input[type=date]'],
    ] as const) {
      await page.goto(demo + route)
      const controls = page.locator(selector)
      await expect(controls).toHaveCount(2)
      await expect(controls.first()).toBeVisible()
      for (const width of [320, 360, 390]) {
        await page.setViewportSize({ width, height: 844 })
        const rects = await controls.evaluateAll(elements => elements.map(el => {
          const { left, right, top, bottom } = el.getBoundingClientRect()
          const card = el.closest('.surface-card')!.getBoundingClientRect()
          return { left, right, top, bottom, inside: left >= card.left && right <= card.right && right <= innerWidth }
        }))
        const a = rects[0]!, b = rects[1]!
        expect([a.inside, b.inside, a.right <= b.left || a.bottom <= b.top], JSON.stringify(rects)).toEqual([true, true, true])
      }
    }
    await page.goto(demo + '/student/grades')
    const grades = page.locator('.grades')
    await expect(grades.locator('td[data-label="最终成绩"]').first()).toBeVisible()
    expect(await grades.locator('.table-scroll').evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
    await expect(grades.locator('a').first()).toHaveCSS('text-decoration-line', 'underline')
    await expect(page.locator('.bottom-nav a').first()).toHaveCSS('text-decoration-line', 'none')
    await page.goto(demo + '/student/review')
    const history = page.getByRole('link', { name: '练习记录', exact: true })
    await expect(history).toHaveCSS('text-decoration-line', 'underline')
    await history.hover()
    await expect(history).not.toHaveCSS('text-decoration-thickness', 'auto')
  })
}
