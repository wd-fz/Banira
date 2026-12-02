import { onScopeDispose, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useAppearance } from '../stores/appearance'

type Motion = 'push' | 'back' | 'fade' | 'sheet' | 'expand'

export function usePageMotion() {
  const router = useRouter()
  const appearance = useAppearance()
  const animations = new Set<Animation>()
  let trigger: HTMLAnchorElement | null = null
  let motion: Motion | undefined
  let origin: DOMRect | undefined

  function capture(event: MouseEvent) {
    if (!(event.target instanceof Element)) return
    const link = event.target.closest<HTMLAnchorElement>('a')
    if (!link) return
    trigger = null
    if (!appearance.motionEnabled || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    if (link.dataset.pageMotion) trigger = link
  }

  function cancel() {
    for (const animation of animations) animation.cancel()
    animations.clear()
  }

  const remove = router.afterEach((to, from, failure) => {
    if (failure) {
      if (trigger?.href === new URL(router.resolve(to.fullPath).href, location.href).href) trigger = null
      return
    }
    cancel()
    const link = trigger
    trigger = null
    motion = undefined
    origin = undefined
    if (!appearance.motionEnabled || !from.name || from.path === to.path || from.meta.bare || to.meta.bare) return
    if (from.meta.role && to.meta.role && from.meta.role !== to.meta.role) return
    if (link?.isConnected && link.href === new URL(router.resolve(to.fullPath).href, location.href).href) {
      if (link.dataset.pageMotion === 'expand') {
        origin = link.getBoundingClientRect()
        motion = 'expand'
        return
      }
      if (link.dataset.pageMotion === 'sheet') { motion = 'sheet'; return }
    }
    if (to.params.id) motion = 'push'
    else if (from.params.id && from.meta.section === to.meta.section) motion = 'back'
    else motion = 'fade'
  })

  function play(element: Element, frames: Keyframe[], duration: number, id: string, done: () => void) {
    const animation = element.animate(frames, { duration, easing: 'cubic-bezier(.2,.7,.2,1)' })
    animation.id = 'banira-route-' + id
    animations.add(animation)
    const finish = () => { animations.delete(animation); done() }
    void animation.finished.then(finish, finish)
  }

  function enter(element: Element, done: () => void) {
    if (!appearance.motionEnabled || !motion || !(element instanceof HTMLElement) || !element.animate) { done(); return }
    if (motion === 'fade') { play(element, [{ opacity: 0 }, { opacity: 1 }], 125, 'fade-in', done); return }
    let transform = motion === 'sheet' ? 'translateY(min(30vh, 180px))'
      : motion === 'back' ? 'translateX(max(-18%, -80px))' : 'translateX(min(25%, 112px))'
    if (motion === 'expand' && origin) {
      const target = element.getBoundingClientRect()
      // Forward navigation scrolls to the top after Vue commits this view.
      const x = origin.left + origin.width / 2 - target.left - target.width / 2
      const pivot = Math.min(target.height, innerHeight) / 2
      const y = origin.top + origin.height / 2 - (target.top + scrollY) - pivot
      const scale = Math.min(1, origin.width / Math.max(1, target.width))
      element.style.transformOrigin = '50% ' + pivot + 'px'
      transform = 'translate(' + x + 'px,' + y + 'px) scale(' + scale + ')'
    }
    play(element, [{ transform, opacity: motion === 'expand' ? .35 : .7 }, { transform: 'none', opacity: 1 }],
      motion === 'expand' ? 210 : 175, motion, done)
  }

  function leave(element: Element, done: () => void) {
    if (motion !== 'fade' || !appearance.motionEnabled || !element.animate) { done(); return }
    const old = element as HTMLElement
    if (old.contains(document.activeElement)) old.closest('main')?.focus({ preventScroll: true })
    old.inert = true
    old.setAttribute('aria-hidden', 'true')
    // The outgoing layer is visual only. Document labels and anchors must
    // resolve to the new screen, including during the overlap.
    for (const node of old.querySelectorAll('[id]')) {
      if (node instanceof HTMLElement) node.removeAttribute('id')
    }
    old.classList.add('route-outgoing')
    play(old, [{ opacity: 1 }, { opacity: 0 }], 125, 'fade-out', done)
  }

  watch(() => appearance.motionEnabled, enabled => { if (!enabled) cancel() })
  onScopeDispose(() => { remove(); cancel() })
  return { capture, enter, leave }
}
