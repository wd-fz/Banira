import { nextTick, onScopeDispose, watch, type Ref } from 'vue'
import { useRouter, type RouteLocationNormalized } from 'vue-router'
import type { UiEngine } from './models'
import { useAppearance } from '../stores/appearance'
import { retireLayer } from '../ui/motion/activity'
import { place, reset, sample, springTo } from '../ui/motion/spring'
import { token } from '../ui/motion/tokens'

/*
 * Route transitions on two live layers, driven by one spring per layer.
 *
 * The outgoing page is pinned where it is painted (position: fixed, so the
 * router may reset or restore scroll under it) and the incoming page is laid
 * out in place at its starting pose. Motion begins only after the new page
 * has been rendered and painted once, so the costly first layout never lands
 * inside an animated frame. A navigation that interrupts another takes each
 * layer over from its current position and velocity.
 */

type Kind = 'push' | 'back' | 'fade' | 'sheet' | 'expand'
interface Plan { kind: Kind; shared?: { id: string; rects: Map<string, DOMRect>; nodes: HTMLElement[] } }

const mobile = () => matchMedia('(max-width: 720px)').matches
const frame = () => new Promise<void>(resolve => requestAnimationFrame(() => resolve()))

function routeKind(to: RouteLocationNormalized, from: RouteLocationNormalized, link?: HTMLAnchorElement): Kind {
  if (link?.dataset.pageMotion === 'expand' && link.dataset.assignment) return 'expand'
  if (link?.dataset.pageMotion === 'sheet') return 'sheet'
  if (link?.classList.contains('back-link') || (from.params.id && !to.params.id && from.meta.section === to.meta.section)) return 'back'
  return to.params.id ? 'push' : 'fade'
}

function sharedNodes(layer: ParentNode, id: string) {
  return Array.from(layer.querySelectorAll<HTMLElement>('[data-assignment="' + CSS.escape(id) + '"][data-share]'))
}

/*
 * Poses for each layer. Pages never cross-fade on top of one another: they
 * fade through. The old page drops out along the motion's axis. The new page
 * enters from the other side once the old one is nearly gone.
 */
function poses(kind: Kind, engine: UiEngine) {
  const axis = mobile() ? 56 : 40
  const slow = token(engine, 'spatial', 'slow'), soft = token(engine, 'spatial', 'default')
  const fade = token(engine, 'effects', 'default'), quick = token(engine, 'effects', 'fast')
  // The incoming page waits for about half the outgoing fade.
  const handoff = Math.round(quick.natural * .45)
  const out = { spatial: soft, effects: quick }
  switch (kind) {
    case 'push':
    case 'back': {
      const dir = kind === 'push' ? 1 : -1
      return {
        in: { from: { x: dir * axis, opacity: 0 }, spatial: slow, effects: fade, delay: handoff },
        out: { ...out, to: { x: -dir * axis * .5, opacity: 0 } },
      }
    }
    case 'sheet':
      return {
        in: { from: { y: mobile() ? 96 : 72, opacity: 0 }, spatial: slow, effects: fade, delay: handoff },
        out: { ...out, to: { scale: .97, opacity: 0 } },
      }
    case 'expand':
      return {
        in: { from: { scale: .985, opacity: 0 }, spatial: soft, effects: fade, delay: handoff },
        out: { ...out, to: { opacity: 0 } },
      }
    default:
      return {
        in: { from: { y: 12, opacity: 0 }, spatial: soft, effects: fade, delay: handoff },
        out: { ...out, to: { opacity: 0 } },
      }
  }
}

/** Takes a layer out of flow at the spot it is painted, minus any spring offset it is carrying. */
function pin(layer: HTMLElement) {
  if (layer.classList.contains('route-outgoing')) return
  const { value } = sample(layer)
  const rect = layer.getBoundingClientRect()
  const left = rect.left - value.x, top = rect.top - value.y
  const width = rect.width / (value.scale * value.sx || 1)
  Object.assign(layer.style, {
    position: 'fixed', left: left + 'px', top: top + 'px', width: width + 'px',
    // Only what the viewport shows is kept for the exit, so the layer stays cheap.
    height: Math.max(0, innerHeight - top) + 'px', overflow: 'hidden', margin: '0',
  })
  layer.classList.add('route-outgoing')
}

/** Moves a copy of each shared node from where it was in the list to its place in the new heading. */
function travel(plan: NonNullable<Plan['shared']>, incoming: HTMLElement, engine: UiEngine) {
  const root = incoming.closest('.banira')
  const spring = token(engine, 'spatial', 'slow'), effects = token(engine, 'effects', 'default')
  const jobs: Promise<unknown>[] = []
  for (const target of sharedNodes(incoming, plan.id)) {
    const key = target.dataset.share!
    const source = plan.rects.get(key)
    const origin = plan.nodes.find(node => node.dataset.share === key)
    const dest = target.getBoundingClientRect()
    if (!source || !origin || !root || !dest.width) continue
    const ghost = origin.cloneNode(true) as HTMLElement
    ghost.removeAttribute('id')
    // The source is hidden while its copy flies; the copy itself must show.
    ghost.style.removeProperty('visibility')
    ghost.setAttribute('aria-hidden', 'true')
    ghost.classList.add('motion-ghost')
    Object.assign(ghost.style, { left: source.left + 'px', top: source.top + 'px', width: source.width + 'px', height: source.height + 'px' })
    root.append(ghost)
    const dx = dest.left - source.left, dy = dest.top - source.top
    if (key === 'icon') {
      // The icon itself flies: the copy grows into the heading's symbol, which then takes its place.
      target.style.visibility = 'hidden'
      ghost.style.transformOrigin = '0 0'
      jobs.push(springTo(ghost, { x: dx, y: dy, sx: dest.width / source.width, sy: dest.height / source.height }, { spatial: spring, track: false })
        .then(() => { target.style.removeProperty('visibility'); ghost.remove() }))
    } else {
      // Text keeps its own size: the list title travels and fades as the heading arrives from the same spot.
      jobs.push(springTo(ghost, { x: dx, y: dy, opacity: 0 }, { spatial: spring, effects, track: false }).then(() => ghost.remove()))
      jobs.push(springTo(target, { x: 0, y: 0, opacity: 1 }, { from: { x: -dx, y: -dy, opacity: 0 }, spatial: spring, effects, track: false }))
    }
  }
  return Promise.all(jobs)
}

export function usePageMotion(stageRef: Ref<HTMLElement | undefined>, viewerRole: () => string | undefined, finishTheme: () => void) {
  const router = useRouter()
  const appearance = useAppearance()
  let trigger: HTMLAnchorElement | undefined
  let popBack: string | undefined
  let plan: Plan | undefined
  const unlisten = router.options.history.listen((to, _from, info) => { popBack = info.direction === 'back' ? to : undefined })
  const layers = new Set<HTMLElement>()

  function capture(event: MouseEvent) {
    trigger = undefined
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    if (event.target instanceof Element) trigger = event.target.closest<HTMLAnchorElement>('a[href]') ?? undefined
  }

  const removeGuard = router.beforeResolve((to, from) => {
    const link = trigger
    trigger = undefined
    plan = undefined
    if (to.path === from.path) return
    const kindBack = popBack === to.fullPath
    popBack = undefined
    if (!stageRef.value || !from.name || from.meta.bare || to.meta.bare || !appearance.motionEnabled
      || (to.meta.role && to.meta.role !== (from.meta.role ?? viewerRole()))) return
    const matching = link?.href === new URL(router.resolve(to.fullPath).href, location.href).href ? link : undefined
    const kind = kindBack ? 'back' : routeKind(to, from, matching)
    finishTheme()
    plan = { kind }
    const id = kind === 'expand' ? matching?.dataset.assignment : undefined
    const current = stageRef.value.querySelector('.route-surface:not(.route-outgoing)')
    if (id && current) {
      const nodes = sharedNodes(current, id)
      plan.shared = { id, nodes, rects: new Map(nodes.map(node => [node.dataset.share!, node.getBoundingClientRect()])) }
    }
  })

  function enter(element: Element, done: () => void) {
    const layer = element as HTMLElement
    const motion = plan
    if (!motion) { done(); return }
    const engine = appearance.active.uiEngine
    const pose = poses(motion.kind, engine)
    layers.add(layer)
    layer.dataset.routeMotion = motion.kind
    layer.style.zIndex = '1'
    place(layer, pose.in.from)
    const id = 'banira-route-' + (motion.kind === 'fade' ? 'fade-in' : motion.kind)
    // Render first, move second: the new page's first layout and paint happen
    // while it waits at its starting pose, outside the animated frames.
    void frame().then(frame).then(() => {
      if (!layer.isConnected || layer.classList.contains('route-outgoing')) { done(); return }
      const jobs: Promise<unknown>[] = [springTo(layer, { x: 0, y: 0, scale: 1, opacity: 1 }, { spatial: pose.in.spatial, effects: pose.in.effects, delay: pose.in.delay, id })]
      if (motion.shared) {
        for (const node of motion.shared.nodes) node.style.visibility = 'hidden'
        jobs.push(travel(motion.shared, layer, engine))
      }
      return Promise.all(jobs)
    }).finally(() => {
      if (layer.classList.contains('route-outgoing')) return
      layers.delete(layer)
      layer.style.removeProperty('z-index')
      delete layer.dataset.routeMotion
      reset(layer)
      done()
    })
  }

  function leave(element: Element, done: () => void) {
    const layer = element as HTMLElement
    const motion = plan
    if (!motion) { reset(layer); done(); return }
    const pose = poses(motion.kind, appearance.active.uiEngine)
    pin(layer)
    retireLayer(layer)
    layers.add(layer)
    layer.style.zIndex = '0'
    layer.style.transformOrigin = '50% ' + Math.min(innerHeight / 2, layer.offsetHeight / 2) + 'px'
    const id = 'banira-route-' + (motion.kind === 'fade' ? 'fade-out' : motion.kind + '-out')
    void springTo(layer, pose.out.to, { spatial: pose.out.spatial, effects: pose.out.effects, id }).finally(() => {
      layers.delete(layer)
      done()
    })
  }

  /** Lands every moving layer where it is heading, at once. */
  function settle() {
    for (const layer of layers) reset(layer)
  }

  const removeFinish = router.afterEach(async (to, from, failure) => {
    if (failure || to.path === from.path) return
    await nextTick()
    if (router.currentRoute.value !== to) return
    // A confirmation that led here stays open on the page that is leaving, and an open modal keeps focus from everything else.
    for (const dialog of document.querySelectorAll<HTMLDialogElement>('.route-outgoing dialog[open]')) dialog.close()
    document.querySelector<HTMLElement>('main .route-surface:not(.route-outgoing) h1#page-title')?.focus({ preventScroll: true })
  })
  watch(() => appearance.motionEnabled, enabled => { if (!enabled) settle() }, { flush: 'sync' })
  onScopeDispose(() => { unlisten(); removeGuard(); removeFinish(); settle() })
  return { capture, enter, leave }
}
