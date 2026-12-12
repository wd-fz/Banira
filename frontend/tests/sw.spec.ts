import { expect, test } from '@playwright/test'

test.use({ serviceWorkers: 'allow' })

test('only a scoped top-level page can activate a waiting production worker', async ({ page, context }) => {
  await page.goto('/offline.html')
  await page.evaluate(() => navigator.serviceWorker.register('/sw.js').then(() => true))
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true))
  await page.reload()
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true)
  // A script URL change creates a real second installation without changing
  // the source or exposing a test-only endpoint in the shipped application.
  const next = context.waitForEvent('serviceworker', worker => worker.url().endsWith('?upgrade'))
  await page.evaluate(() => navigator.serviceWorker.register('/sw.js?upgrade').then(() => true))
  const worker = await next
  const waiting = () => page.evaluate(async () => (await navigator.serviceWorker.getRegistration())?.waiting?.state)
  await expect.poll(waiting).toBe('installed')
  expect(await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())?.waiting?.scriptURL)).toContain('?upgrade')
  const decisions = await worker.evaluate(async () => {
    const sw = globalThis as unknown as ServiceWorkerGlobalScope
    const [sender] = await sw.clients.matchAll({ type: 'window', includeUncontrolled: true })
    if (!sender) throw new Error('Expected an active page')
    const command = { type: 'SKIP_WAITING' }
    const origin = sw.location.origin
    const samples: ExtendableMessageEventInit[] = [
      { origin: 'https://other.invalid', source: sender, data: command },
      { origin: origin + '.invalid', source: sender, data: command },
      { origin: 'null', source: sender, data: command },
      { origin: '', source: sender, data: command },
      { origin, source: null, data: command },
      { origin, source: new MessageChannel().port1, data: command },
      { origin, source: sender, data: { ...command, extra: true } },
      { origin, source: sender, data: { type: 'UNKNOWN' } },
      { origin, source: sender, data: [command] },
      { origin, source: sender, data: null },
    ]
    return samples.map(init => {
      const event = new ExtendableMessageEvent('message', init)
      let requested = false
      Object.defineProperty(event, 'waitUntil', { value: () => { requested = true } })
      sw.dispatchEvent(event)
      return requested
    })
  })
  expect(decisions).toEqual(Array(10).fill(false))
  await expect.poll(waiting).toBe('installed')
  expect(await page.evaluate(async () => (await navigator.serviceWorker.getRegistration())?.waiting?.scriptURL)).toContain('?upgrade')
  await page.evaluate(async () => {
    const registration = await navigator.serviceWorker.getRegistration()
    const channel = new MessageChannel()
    registration!.waiting!.postMessage({ type: 'SKIP_WAITING' }, [channel.port2])
  })
  await expect.poll(() => page.evaluate(async () =>
    (await navigator.serviceWorker.getRegistration())?.active?.scriptURL.endsWith('?upgrade'))).toBe(true)
  await page.goto('/login')
  await expect(page.getByLabel('账号', { exact: true })).toBeVisible()
})
