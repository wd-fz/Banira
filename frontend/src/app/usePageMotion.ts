import { nextTick, onScopeDispose, watch, type Ref } from 'vue'
import { useRouter, type RouteLocationNormalized } from 'vue-router'
import { useAppearance } from '../stores/appearance'
import { beginMotion, recordCapture, retireLayer, snapshotsWithinBudget } from '../ui/motion/activity'
import { token } from '../ui/motion/tokens'

type Motion = 'push' | 'back' | 'fade' | 'sheet' | 'expand'
type Pose = { transform: string; opacity: string }
const rest: Pose = { transform: 'none', opacity: '1' }
const root = document.documentElement
const pose = (el: Element, pseudo?: string): Pose => {
  const css = getComputedStyle(el, pseudo)
  return { transform: css.transform, opacity: css.opacity }
}
function latch() {
  let open!: () => void
  const promise = new Promise<void>(resolve => { open = resolve })
  return { promise, open }
}
function sharedNodes(layer: Element, id?: string) {
  if (!id) return []
  return Array.from(layer.querySelectorAll<HTMLElement>('[data-assignment="' + CSS.escape(id) + '"][data-share]'))
}
function nameShared(nodes: HTMLElement[], id: string) {
  for (const el of nodes) {
    el.style.viewTransitionName = 'assignment-' + CSS.escape(id) + '-' + el.dataset.share
    el.style.setProperty('view-transition-class', 'assignment-' + el.dataset.share)
  }
}
function clearShared(nodes: HTMLElement[]) {
  for (const el of nodes) {
    el.style.removeProperty('view-transition-name')
    el.style.removeProperty('view-transition-class')
  }
}

function routeKind(to: RouteLocationNormalized, from: RouteLocationNormalized, link?: HTMLAnchorElement): Motion {
  if (link?.dataset.pageMotion === 'expand' && link.dataset.assignment) return 'expand'
  if (link?.dataset.pageMotion === 'sheet') return 'sheet'
  if (link?.classList.contains('back-link') || (from.params.id && !to.params.id && from.meta.section === to.meta.section)) return 'back'
  return to.params.id ? 'push' : 'fade'
}

export function usePageMotion(stageRef: Ref<HTMLElement | undefined>, viewerRole: () => string | undefined, finishTheme: () => void) {
  const router = useRouter()
  const appearance = useAppearance()
  let trigger: HTMLAnchorElement | undefined
  let popBack: string | undefined
  const tails = new Set<Animation>()
  const unlisten = router.options.history.listen((to, _from, info) => { popBack = info.direction === 'back' ? to : undefined })
  let current: ReturnType<typeof transition> | undefined
  const pageHeights = new Map<string, number>()
  let height = 0
  watch(stageRef, (stage, _, cleanup) => {
    height = 0
    if (!stage) return
    const sizes = new ResizeObserver(([size]) => { if (size) height = size.borderBoxSize[0]?.blockSize ?? size.contentRect.height })
    sizes.observe(stage)
    cleanup(() => sizes.disconnect())
  }, { flush: 'post' })

  function focusTitle() {
    document.querySelector<HTMLElement>('main .route-surface:not([inert]) h1#page-title')?.focus({ preventScroll: true })
  }

  function capture(event: MouseEvent) {
    trigger = undefined
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    if (event.target instanceof Element) trigger = event.target.closest<HTMLAnchorElement>('a[href]') ?? undefined
  }

  function transition(stage: HTMLElement, kind: Motion, reserved: number, id?: string) {
    const old = stage.querySelector<HTMLElement>('.route-surface:not([inert])')
    const host = kind === 'expand' ? null : stage.closest<HTMLElement>('main')
    const scoped = host as (HTMLElement & { startViewTransition?: Document['startViewTransition'] }) | null
    const scope = scoped?.startViewTransition ? scoped : root
    const previousScroll = scrollY
    const source = old ? sharedNodes(old, id) : []
    const positions = new Map(source.map(el => [el.dataset.share, el.getBoundingClientRect()]))
    const interrupted = Boolean(current)
    const initial = current?.handoff()
    const engine = appearance.active.uiEngine
    const spatial = token(engine, 'spatial', 'slow')
    const effects = token(engine, 'effects', kind === 'fade' || kind === 'expand' ? 'slow' : 'default')
    const slides = kind === 'push' || kind === 'back' || kind === 'sheet'
    const time = (slides ? spatial : effects).duration('page')
    const mobile = matchMedia('(max-width: 720px)').matches
    const length = mobile ? innerWidth : 40
    const dx = kind === 'back' ? -length : kind === 'push' ? length : 0
    const dy = kind === 'sheet' ? innerHeight : 0
    const dim = slides && mobile ? '.82' : '0'
    const first = { transform: 'translate(' + dx + 'px,' + dy + 'px)', opacity: slides && mobile ? '1' : '0' }
    const last = { transform: 'translateX(' + (-dx * .27) + 'px)', opacity: dim }
    const captured = latch(), committed = latch()
    const release = beginMotion(stage)
    let snapshotStyle: HTMLStyleElement | undefined
    const active: Animation[] = []
    let native: ViewTransition | undefined
    let ready = false, ended = false
    let incoming: HTMLElement | undefined, outgoing: HTMLElement | undefined
    let newShared: HTMLElement[] = []
    let entered: (() => void) | undefined, left: (() => void) | undefined

    if (reserved) stage.style.minHeight = Math.ceil(reserved) + 'px'
    function finish() {
      if (ended) return
      ended = true
      captured.open()
      committed.open()
      for (const a of active) a.cancel()
      if (incoming) {
        incoming.style.removeProperty('transform')
        incoming.style.removeProperty('opacity')
      }
      entered?.()
      left?.()
      clearShared([...source, ...newShared])
      snapshotStyle?.remove()
      if (current === api) {
        stage.style.removeProperty('min-height')
        delete scope.dataset.routeMotion
        current = undefined
      }
      release()
    }
    function play(el: HTMLElement, start: Pose, end: Pose, entering: boolean) {
      const duration = entering ? time : Math.round(time * .7)
      const animations: Animation[] = []
      if (slides || start.transform !== 'none' && start.transform !== end.transform) {
        animations.push(el.animate([{ transform: start.transform }, { transform: end.transform }], { duration, easing: spatial.easing, fill: 'both' }))
      }
      animations.push(el.animate([{ opacity: start.opacity }, { opacity: end.opacity }], { duration, easing: effects.easing, fill: 'both' }))
      for (const a of animations) a.id = 'banira-route-' + (kind === 'fade' ? entering ? 'fade-in' : 'fade-out' : kind)
      active.push(...animations)
      return Promise.allSettled(animations.map(a => a.finished))
    }
    function enter(el: HTMLElement, done: () => void) {
      incoming = el
      entered = done
      newShared = sharedNodes(el, id)
      if (native) {
        if (id) nameShared(newShared, id)
      } else void play(el, first, rest, true).then(finish)
    }
    function leave(el: HTMLElement, done: () => void) {
      outgoing = el
      left = done
      retireLayer(el)
      clearShared(source)
      el.classList.add('route-outgoing')
      if (native) el.style.display = 'none'
      else void play(el, initial ?? rest, last, false).then(() => { if (!ended) { done(); left = undefined } })
    }
    function start() {
      if (!document.startViewTransition || interrupted || (kind !== 'expand' && !snapshotsWithinBudget())) { captured.open(); return }
      scope.dataset.routeMotion = kind
      if (id) nameShared(source, id)
      const startTransition = scoped?.startViewTransition?.bind(scoped) ?? document.startViewTransition.bind(document)
      const captureStarted = performance.now()
      const update = async () => {
        recordCapture(captureStarted)
        captured.open()
        await committed.promise
        if (ended) return
        const pairs = newShared.map(el => ({ key: el.dataset.share!, dest: el.getBoundingClientRect(), src: positions.get(el.dataset.share) }))
        const dy = scrollY - previousScroll
        if (pairs.length || dy) {
          // These offsets belong only to the snapshot groups. Inheriting them
          // from html would invalidate every glyph and SVG node in the workbench.
          snapshotStyle = document.createElement('style')
          const rules = pairs.flatMap(({ key, dest, src }) => src
            ? ['[data-route-motion]::view-transition-group(.assignment-' + key + '){--shared-from:' + (src.left - dest.left) + 'px ' + (src.top - dest.top) + 'px}'] : [])
          if (dy) rules.push('[data-route-motion]::view-transition-old(banira-page){translate:0 ' + dy + 'px}')
          snapshotStyle.textContent = rules.join('')
          document.head.append(snapshotStyle)
        }
      }
      function live() {
        if (ended) return
        native = undefined
        delete scope.dataset.routeMotion
        clearShared([...source, ...newShared])
        if (outgoing && left) {
          outgoing.style.removeProperty('display')
          void play(outgoing, initial ?? rest, last, false).then(() => { if (!ended) { left?.(); left = undefined } })
        }
        if (incoming) void play(incoming, first, rest, true).then(finish)
        captured.open()
      }
      try { native = startTransition(update) } catch { live(); return }
      const view = native
      void view.ready.then(() => { ready = true }, live)
      const complete = () => { if (native === view) finish() }
      void view.finished.then(complete, complete)
    }
    function handoff() {
      // Keep both visible layers when a running snapshot gives way to live DOM.
      // Before ready, the browser is still presenting the old capture.
      const next = incoming && (native && !ready ? { ...rest, opacity: '0' }
        : ready ? pose(scope, '::view-transition-new(banira-page)') : pose(incoming))
      const prev = outgoing && (native && !ready ? rest
        : ready ? pose(scope, '::view-transition-old(banira-page)') : pose(outgoing))
      if (outgoing && prev && Number(prev.opacity) > .01) {
        const el = outgoing, done = left
        const tail = el.animate([prev, { ...prev, opacity: '0' }], { duration: effects.duration('micro'), easing: effects.easing, fill: 'both' })
        el.style.removeProperty('display')
        left = undefined
        tails.add(tail)
        const remove = () => { tails.delete(tail); done?.(); tail.cancel() }
        void tail.finished.then(remove, remove)
      }
      native?.skipTransition()
      finish()
      if (incoming && next) Object.assign(incoming.style, next)
      return next
    }
    function commit() {
      committed.open()
      if (!native && outgoing) requestAnimationFrame(() => {
        // Both live DOM layers share the document scroll. Anchor the visual
        // exit at the position it occupied before the router restored scroll.
        if (!ended && outgoing) outgoing.style.translate = '0 ' + (scrollY - previousScroll) + 'px'
      })
    }
    const api = { start, enter, leave, handoff, captured, commit, stop() {
      native?.skipTransition()
      if (!outgoing && initial && old) { old.style.removeProperty('transform'); old.style.removeProperty('opacity') }
      finish()
    } }
    return api
  }

  let target: RouteLocationNormalized | undefined
  const removeGuard = router.beforeResolve(async (to, from) => {
    const link = trigger
    trigger = undefined
    if (to.path === from.path) return
    const stage = stageRef.value
    if (!stage || !from.name || from.meta.bare || to.meta.bare || !appearance.motionEnabled
      || (to.meta.role && to.meta.role !== (from.meta.role ?? viewerRole()))) { stop(); return }
    const matching = link?.href === new URL(router.resolve(to.fullPath).href, location.href).href ? link : undefined
    const kind = popBack === to.fullPath ? 'back' : routeKind(to, from, matching)
    popBack = undefined
    finishTheme()
    if (height) pageHeights.set(from.fullPath, height)
    const reserved = Math.max(height, pageHeights.get(to.fullPath) ?? 0)
    const change = transition(stage, kind, reserved, kind === 'expand' ? matching?.dataset.assignment : undefined)
    current = change
    target = to
    change.start()
    await change.captured.promise
  })
  const removeFinish = router.afterEach(async (to, from, failure) => {
    const change = target === to ? current : undefined
    if (failure) { change?.stop(); return }
    if (to.path === from.path) return
    await nextTick()
    if (router.currentRoute.value !== to) return
    focusTitle()
    // Router scroll restoration also runs after Vue commits.
    await nextTick()
    change?.commit()
  })
  const removeError = router.onError((_err, to) => { if (to === target) current?.stop() })
  function stop() { current?.stop(); for (const tail of tails) tail.cancel() }
  watch(() => appearance.motionEnabled, enabled => { if (!enabled) stop() }, { flush: 'sync' })
  onScopeDispose(() => { unlisten(); removeGuard(); removeFinish(); removeError(); stop() })
  return { capture,
    enter(el: Element, done: () => void) { if (current) current.enter(el as HTMLElement, done); else done() },
    leave(el: Element, done: () => void) { if (current) current.leave(el as HTMLElement, done); else done() },
  }
}
