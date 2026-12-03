import { test, expect, type Page } from '@playwright/test'
import { createServer, type ViteDevServer } from 'vite'
import type { AddressInfo } from 'node:net'

let server: ViteDevServer
let demo: string
test.beforeAll(async () => {
  server = await createServer({ mode: 'pages', logLevel: 'error', server: { host: '127.0.0.1', port: 0 } })
  await server.listen()
  demo = 'http://127.0.0.1:' + (server.httpServer!.address() as AddressInfo).port + '/Banira/#'
})
test.afterAll(async () => { await server?.close() })

async function setup(page: Page, engine: string, fallback = false) {
  await page.addInitScript(({ engine, fallback }) => {
    localStorage.setItem('banira.device-appearance', JSON.stringify({ uiEngine: engine, animations: true }))
    if (fallback) Object.defineProperty(document, 'startViewTransition', { value: undefined })
  }, { engine, fallback })
  await page.goto(demo + '/student/assignments')
  await expect(page.locator('.banira')).toHaveAttribute('data-ui-engine', engine)
  await expect(page.locator('main h1')).toBeVisible()
  await page.evaluate(() => document.fonts.ready.then(() => true))
}

async function observe(page: Page) {
  return page.evaluateHandle(() => {
    const log = { exits: [] as boolean[], kinds: [] as string[], shared: [] as string[], duplicates: [] as string[] }
    function sample() {
      const exit = document.querySelector<HTMLElement>('.route-outgoing')
      if (exit) log.exits.push(exit.inert && exit.getAttribute('aria-hidden') === 'true' && !exit.querySelector('[id]'))
      const ids = new Set<string>()
      for (const el of document.querySelectorAll('[id]')) {
        if (ids.has(el.id)) log.duplicates.push(el.id)
        ids.add(el.id)
      }
      const kind = document.querySelector<HTMLElement>('[data-route-motion]')?.dataset.routeMotion
      if (kind) log.kinds.push(kind)
      for (const animation of exit?.getAnimations() ?? []) {
        if (animation.id.startsWith('banira-route-')) log.kinds.push(animation.id.slice('banira-route-'.length))
      }
    }
    new MutationObserver(sample).observe(document.querySelector('main')!, { subtree: true, childList: true })
    document.addEventListener('animationstart', e => {
      if (e.animationName === 'shared-travel') log.shared.push(e.pseudoElement)
    })
    return log
  })
}

for (const engine of ['md3e', 'miuix', 'konsta']) {
  test(engine + ' push, back and sheet preserve interactive ownership', async ({ page }) => {
    await setup(page, engine)
    const log = await observe(page)
    await page.locator('.assignment-action').first().click()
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
}

for (const fallback of [false, true]) {
  test('rapid navigation retains the final screen and focus, fallback=' + fallback, async ({ page }) => {
    await setup(page, 'md3e', fallback)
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
}

test('assignment icon and title both travel to matching detail anchors', async ({ page }) => {
  await setup(page, 'konsta')
  const log = await observe(page)
  await page.locator('.assignment-icon').first().click()
  await expect(page.locator('#page-title')).toBeFocused()
  await expect.poll(() => log.evaluate(l => l.shared)).toEqual(expect.arrayContaining([
    '::view-transition-group(assignment-python-basics-icon)', '::view-transition-group(assignment-python-basics-title)',
  ]))
  await expect(page.locator('.route-outgoing')).toHaveCount(0)
  await expect(page.locator('[style*="view-transition-name:"]')).toHaveCount(0)
})

test('reduced motion commits route, dialog and backdrop without animations', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await setup(page, 'konsta')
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

test('mobile push starts a screen away and back restores the list scroll', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 650 })
  await setup(page, 'md3e')
  const distances = await page.evaluateHandle(() => {
    const values: number[] = []
    document.addEventListener('animationstart', e => {
      if (e.animationName !== 'page-enter') return
      const track = document.getAnimations().find(a => a instanceof CSSAnimation && a.animationName === 'page-enter')
      const frame = (track?.effect as KeyframeEffect)?.getKeyframes()[0]
      if (typeof frame?.transform === 'string') values.push(new DOMMatrix(frame.transform).m41)
    })
    return values
  })
  const button = page.locator('.assignment-action').nth(1)
  await button.scrollIntoViewIfNeeded()
  const offset = await page.evaluate(() => scrollY)
  expect(offset).toBeGreaterThan(100)
  await button.click()
  await expect(page.locator('#page-title')).toBeFocused()
  await expect.poll(() => distances.evaluate(list => list[0])).toBe(390)
  expect(await page.evaluate(() => scrollY)).toBe(0)
  await expect(page.locator('.route-outgoing')).toHaveCount(0)
  await page.goBack()
  await expect(page.locator('#page-title')).toHaveText(/林小满/)
  await expect.poll(async () => Math.abs(await page.evaluate(() => scrollY) - offset)).toBeLessThanOrEqual(1)
})

test('interrupted live push exits from its painted position', async ({ page }) => {
  await setup(page, 'md3e', true)
  const log = await page.evaluateHandle(() => {
    const measured = { from: -1, next: -1 }
    const stage = document.querySelector('.route-stage')!
    let surface: HTMLElement | undefined
    const observer = new MutationObserver(() => {
      if (!surface) {
        const incoming = stage.querySelector<HTMLElement>('.route-surface:not(.route-outgoing)')
        if (!incoming?.getAnimations().some(a => a.id === 'banira-route-push')) return
        surface = incoming
        for (const animation of surface.getAnimations()) {
          animation.pause()
          animation.currentTime = 80
        }
        measured.from = new DOMMatrix(getComputedStyle(surface).transform).m41
        document.querySelector<HTMLAnchorElement>('.sidebar a[href*="/student/grades"]')!.click()
        return
      }
      if (!surface.classList.contains('route-outgoing')) return
      const track = surface.getAnimations().map(a => (a.effect as KeyframeEffect).getKeyframes())
        .find(frames => typeof frames[0]?.transform === 'string')
      const transform = track?.[0]?.transform
      if (typeof transform === 'string') { measured.next = new DOMMatrix(transform).m41; observer.disconnect() }
    })
    observer.observe(stage, { childList: true })
    return measured
  })
  await page.locator('.assignment-action').first().click()
  await expect.poll(() => log.evaluate(v => v.next)).toBeGreaterThan(1)
  const departure = await log.jsonValue()
  expect(departure.next).toBeCloseTo(departure.from, 2)
  await expect(page.locator('#page-title')).toBeFocused()
})
