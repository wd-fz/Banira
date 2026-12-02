/**
 * Morphs the whole page from one theme to the next with the View Transitions API: the new
 * theme is revealed in a circle that grows from where the person last pressed, as the
 * colour-mode switch on iOS and in ScreenBench's motion lab does. Browsers without the API,
 * and people who turned animations off, get the change at once.
 */
let origin = { x: 0, y: 0 }
let tracking = false

function track() {
  if (tracking || typeof window === 'undefined') return
  tracking = true
  window.addEventListener('pointerdown', event => { origin = { x: event.clientX, y: event.clientY } }, { capture: true, passive: true })
}

interface TransitionDocument {
  startViewTransition?: (update: () => Promise<void> | void) => { finished: Promise<void>; ready: Promise<void> }
}

let running: Promise<void> | null = null

export async function startThemeTransition(animate: boolean, update: () => Promise<void> | void) {
  track()
  const start = (document as TransitionDocument).startViewTransition?.bind(document)
  if (!animate || !start || running) {
    await update()
    return
  }
  const root = document.documentElement
  const x = origin.x || window.innerWidth / 2
  const y = origin.y || window.innerHeight / 2
  const radius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y))
  root.style.setProperty('--theme-x', `${x}px`)
  root.style.setProperty('--theme-y', `${y}px`)
  root.style.setProperty('--theme-r', `${radius}px`)
  root.dataset.themeTransition = ''
  const transition = start(update)
  running = transition.finished.catch(() => undefined).finally(() => {
    delete root.dataset.themeTransition
    running = null
  })
  await transition.ready.catch(() => undefined)
}
