import type { Directive } from 'vue'

interface Tracked extends HTMLElement {
  _segmented?: { mutations: MutationObserver; sizes: ResizeObserver; frame: number }
}

// A row of aria-pressed buttons gets one selection pane that slides between
// them (--seg-x/y/w/h), instead of each button filling in on its own.
function measure(row: Tracked) {
  const state = row._segmented
  if (state) state.frame = 0
  const pressed = row.querySelector<HTMLElement>(':scope > button[aria-pressed="true"]')
  // A row mounted in a closed dialog is measured by the resize observer once it is visible.
  if (!pressed || !pressed.offsetWidth) {
    delete row.dataset.segmented
    return
  }
  const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = pressed
  row.style.setProperty('--seg-x', `${offsetLeft}px`)
  row.style.setProperty('--seg-y', `${offsetTop}px`)
  row.style.setProperty('--seg-w', `${offsetWidth / 64}`)
  row.style.setProperty('--seg-h', `${offsetHeight / 36}`)
  // The first placement doesn't animate in from the corner.
  if (row.dataset.segmented === undefined) {
    row.dataset.segmented = 'placing'
    requestAnimationFrame(() => { if (row.dataset.segmented === 'placing') row.dataset.segmented = '' })
  }
}

function schedule(row: Tracked) {
  const state = row._segmented
  if (state && !state.frame) state.frame = requestAnimationFrame(() => measure(row))
}

export const vSegmented: Directive<Tracked> = {
  mounted(row) {
    const mutations = new MutationObserver(() => schedule(row))
    mutations.observe(row, { subtree: true, childList: true, attributes: true, attributeFilter: ['aria-pressed'] })
    const sizes = new ResizeObserver(() => schedule(row))
    sizes.observe(row)
    row._segmented = { mutations, sizes, frame: 0 }
  },
  unmounted(row) {
    const state = row._segmented
    if (!state) return
    state.mutations.disconnect()
    state.sizes.disconnect()
    cancelAnimationFrame(state.frame)
    delete row._segmented
  },
}
