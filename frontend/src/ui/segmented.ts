import type { Directive } from 'vue'
import { useAppearance } from '../stores/appearance'
import { place, reset, springTo } from './motion/spring'
import { token } from './motion/tokens'

interface Tracked extends HTMLElement {
  _segmented?: { mutations: MutationObserver; sizes: ResizeObserver; frame: number; animate: boolean; pane: HTMLElement }
}

/*
 * A row of aria-pressed buttons gets one selection pane that slides between
 * them, instead of each button filling in on its own. The pane's position
 * springs (and carries its speed into a quick second choice); its size
 * follows with a CSS transition on the same curve. The first placement, and
 * any change of layout, put it in place without motion.
 */
function measure(row: Tracked) {
  const state = row._segmented
  if (!state) return
  const animate = state.animate
  state.frame = 0
  state.animate = false
  const pressed = row.querySelector<HTMLElement>(':scope > button[aria-pressed="true"]')
  // A row mounted in a closed dialog is measured by the resize observer once it is visible.
  if (!pressed || !pressed.offsetWidth) {
    delete row.dataset.segmented
    return
  }
  const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = pressed
  const first = row.dataset.segmented === undefined
  if (first) row.dataset.segmented = 'placing'
  state.pane.style.width = offsetWidth + 'px'
  state.pane.style.height = offsetHeight + 'px'
  const appearance = useAppearance()
  if (first || !animate || !appearance.motionEnabled) place(state.pane, { x: offsetLeft, y: offsetTop })
  else void springTo(state.pane, { x: offsetLeft, y: offsetTop }, { spatial: token(appearance.active.uiEngine, 'spatial', 'fast'), track: false })
  if (first) requestAnimationFrame(() => { if (row.dataset.segmented === 'placing') row.dataset.segmented = '' })
}

function schedule(row: Tracked, animate: boolean) {
  const state = row._segmented
  if (!state) return
  // A new choice in the same frame as a resize still moves.
  state.animate ||= animate
  if (!state.frame) state.frame = requestAnimationFrame(() => measure(row))
}

export const vSegmented: Directive<Tracked> = {
  mounted(row) {
    const pane = document.createElement('span')
    pane.className = 'seg-pane'
    pane.setAttribute('aria-hidden', 'true')
    row.append(pane)
    const mutations = new MutationObserver(records => {
      if (records.some(record => record.type === 'attributes')) schedule(row, true)
      else schedule(row, false)
    })
    mutations.observe(row, { subtree: true, childList: true, attributes: true, attributeFilter: ['aria-pressed'] })
    const sizes = new ResizeObserver(() => schedule(row, false))
    sizes.observe(row)
    row._segmented = { mutations, sizes, frame: 0, animate: false, pane }
  },
  unmounted(row) {
    const state = row._segmented
    if (!state) return
    state.mutations.disconnect()
    state.sizes.disconnect()
    cancelAnimationFrame(state.frame)
    reset(state.pane)
    state.pane.remove()
    delete row._segmented
  },
}
