// Usage: node scripts/profile-motion.mjs http://localhost:4173/Banira/ /tmp/banira-traces
import { mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { chromium } from '@playwright/test'

const [url, output, checkBudget] = process.argv.slice(2)
if (!url || !output) throw new Error('Pass the built demo URL and a trace directory.')
await mkdir(output, { recursive: true })
const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE })
const rows = []

async function record(page, cdp, label, button) {
  await button.scrollIntoViewIfNeeded()
  const box = await button.boundingBox()
  if (!box) throw new Error('Missing control: ' + label)
  await cdp.send('Tracing.start', { categories: 'devtools.timeline,blink.user_timing,cc,benchmark', transferMode: 'ReturnAsStream' })
  await page.waitForTimeout(300)
  await page.evaluate(() => {
    let armed
    const firstFrame = new Promise(resolve => { armed = resolve })
    window.motionReport = new Promise(resolve => {
      const frames = [], shifts = [], long = []
      const observers = []
      for (const [type, records] of [['long-animation-frame', long], ['layout-shift', shifts]]) {
        if (!PerformanceObserver.supportedEntryTypes.includes(type)) throw new Error('Missing observer: ' + type)
        const observer = new PerformanceObserver(list => records.push(...list.getEntries()))
        observer.observe({ type })
        observers.push([observer, records])
      }
      let previous = 0, start = Infinity
      document.addEventListener('pointerdown', () => { start = performance.now(); performance.mark('motion-input') }, { once: true, capture: true })
      function frame(t) {
        if (t >= start && previous) frames.push(t - previous)
        previous = t
        armed()
        const elapsed = t - start
        // The native snapshot step can suspend rAF. Include the entire
        // transition, even when its last presentation is later than 900 ms.
        const moving = elapsed >= 900 && document.querySelector('.route-outgoing, .banira[data-transitioning] [data-moving], .question-body[class*="enter-active"]')
        if (elapsed < 900 || (moving && elapsed < 10000)) { requestAnimationFrame(frame); return }
        performance.mark('motion-settled')
        setTimeout(() => {
          for (const [observer, records] of observers) { records.push(...observer.takeRecords()); observer.disconnect() }
          const inWindow = entry => entry.startTime < t && entry.startTime + entry.duration >= start
          const loaf = long.filter(inWindow)
          frames.sort((a, b) => a - b)
          const ms = n => Math.round(n * 10) / 10
          resolve({ windowMs: ms(t - start), settled: !moving, frames: frames.length, p95: ms(frames[Math.ceil(.95 * frames.length) - 1]), maxGap: ms(frames.at(-1)),
            over50: loaf.length, longest: ms(Math.max(0, ...loaf.map(entry => entry.duration))),
            cls: shifts.filter(entry => inWindow(entry) && !entry.hadRecentInput).reduce((s, e) => s + e.value, 0) })
        }, 100)
      }
      requestAnimationFrame(frame)
    })
    return firstFrame
  })
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2)
  const metrics = await page.evaluate(() => window.motionReport)
  const finished = new Promise(resolve => cdp.once('Tracing.tracingComplete', resolve))
  await cdp.send('Tracing.end')
  const { stream } = await finished
  const chunks = []
  for (;;) {
    const part = await cdp.send('IO.read', { handle: stream })
    chunks.push(Buffer.from(part.data, part.base64Encoded ? 'base64' : 'utf8'))
    if (part.eof) break
  }
  await cdp.send('IO.close', { handle: stream })
  await writeFile(join(output, label + '.trace.json'), Buffer.concat(chunks))
  return metrics
}

try {
  for (const material of ['frost', 'liquid']) for (const colorMode of ['light', 'dark']) for (const width of [390, 1440]) {
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 900 }, colorScheme: colorMode })
    await context.addInitScript(prefs => localStorage.setItem('banira.device-appearance', JSON.stringify(prefs)), { uiEngine: 'konsta', animations: true, material, colorMode })
    const page = await context.newPage()
    const cdp = await context.newCDPSession(page)
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 })
    const settle = async () => { await page.evaluate(() => document.fonts.ready.then(() => true)); await page.waitForTimeout(1100) }
    const go = async path => {
      await page.goto(url + '#' + path)
      await page.locator('.banira[data-ui-engine="konsta"][data-theme="' + colorMode + '"][data-material="' + material + '"] main h1').waitFor()
      await settle()
    }
    const add = async (scenario, button, check) => {
      const label = [material, colorMode, width, scenario].join('-')
      const metrics = await record(page, cdp, label, button)
      await check.waitFor({ timeout: 3000 })
      const row = { material, colorMode, width, scenario, ...metrics }
      rows.push(row)
      console.log(JSON.stringify(row))
      await writeFile(join(output, 'results.json'), JSON.stringify(rows, null, 2))
    }
    await go('/student/assignments/python-basics/work')
    await go('/student/assignments')
    await add('push', page.locator('.assignment-action').first(), page.locator('#question-title'))
    const title = await page.locator('#question-title').innerText()
    await add('question', page.getByRole('button', { name: '下一题' }), page.locator('#question-title').filter({ hasNotText: title }))
    await go('/teacher/classes')
    const create = page.getByRole('button', { name: '新建班级', exact: true })
    await create.click()
    await page.getByRole('dialog').waitFor()
    await page.keyboard.press('Escape')
    await settle()
    await add('sheet', create, page.locator('dialog[open][data-presentation="sheet"]'))
    await context.close()
  }
} finally { await browser.close() }

if (checkBudget === '--check' && rows.some(row => !row.settled || row.over50 || row.cls !== 0)) process.exitCode = 1
