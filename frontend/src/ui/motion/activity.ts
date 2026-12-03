// Multiple independent surfaces may be moving at the same time.
const active = new Map<HTMLElement, number>()
const surfaces = new Map<Element, number>()
const deferred = new Set<() => void>()
let draining = false

function drain() {
  if (draining || active.size || !deferred.size) return
  draining = true
  const next = () => {
    draining = false
    if (active.size) return
    const [job] = deferred
    if (job) { deferred.delete(job); job() }
    drain()
  }
  if (typeof requestIdleCallback === 'function') requestIdleCallback(next, { timeout: 140 })
  else setTimeout(next, 24)
}

export function beginMotion(surface: Element) {
  const root = surface.closest<HTMLElement>('.banira')
  if (!root) return () => {}
  active.set(root, (active.get(root) ?? 0) + 1)
  if (!root.hasAttribute('data-transitioning')) root.setAttribute('data-transitioning', '')
  surfaces.set(surface, (surfaces.get(surface) ?? 0) + 1)
  surface.setAttribute('data-moving', '')
  let released = false
  return () => {
    if (released) return
    released = true
    const remaining = (surfaces.get(surface) ?? 1) - 1
    if (remaining) surfaces.set(surface, remaining)
    else { surfaces.delete(surface); surface.removeAttribute('data-moving') }
    const count = (active.get(root) ?? 1) - 1
    if (count) active.set(root, count)
    else { active.delete(root); root.removeAttribute('data-transitioning') }
    drain()
  }
}

export const motionBusy = () => active.size > 0

export function afterMotion(job: () => void) {
  if (active.size) deferred.add(job)
  else job()
  return () => { deferred.delete(job) }
}

export function trackScroll(root: HTMLElement) {
  let release: (() => void) | undefined
  let timer: number
  function scroll() {
    if (root.dataset.uiEngine !== 'konsta') return
    if (!release) { root.setAttribute('data-scrolling', ''); release = beginMotion(root) }
    clearTimeout(timer)
    timer = window.setTimeout(() => { release?.(); release = undefined; root.removeAttribute('data-scrolling') }, 140)
  }
  window.addEventListener('scroll', scroll, { capture: true, passive: true })
  return () => { window.removeEventListener('scroll', scroll, true); clearTimeout(timer); release?.() }
}

export function retireLayer(element: HTMLElement) {
  if (document.activeElement instanceof HTMLElement && element.contains(document.activeElement)) document.activeElement.blur()
  element.inert = true
  element.setAttribute('aria-hidden', 'true')
  element.removeAttribute('id')
  for (const child of element.querySelectorAll('[id]')) child.removeAttribute('id')
}

// A snapshot that misses the long-frame budget is expensive on this renderer.
// Keep ordinary navigation on live compositor layers until a later native trial.
let retrySnapshotsAt = 0
export function recordCapture(since: number) {
  if (performance.now() - since > 50) retrySnapshotsAt = performance.now() + 30_000
}
export const snapshotsWithinBudget = () => performance.now() >= retrySnapshotsAt
