import { onScopeDispose, ref, shallowRef } from 'vue'
import { isNavigationFailure, NavigationFailureType, useRouter } from 'vue-router'
import type { RouteLocationNormalized } from 'vue-router'
import type { UiController } from './controller'
import { useAppearance } from '../stores/appearance'

/** Entering an attempt shows a loading card for at least this long, with motion on. */
const PREPARE_MIN = 600

/** The title shown on the loading card: the assignment's as the list or heading shows it. */
function assignmentTitle(id: unknown) {
  if (typeof id !== 'string') return undefined
  const shared = document.querySelector('[data-assignment="' + CSS.escape(id) + '"][data-share="title"]')
  return shared?.textContent?.trim() || undefined
}

export function usePageNavigation(controller: UiController) {
  const router = useRouter()
  const destination = shallowRef<RouteLocationNormalized>()
  const showProgress = ref(false)
  const appearance = useAppearance()
  // Opening an attempt gets its own loading card (AttemptLoader.vue).
  const preparing = shallowRef<{ title?: string; ready?: boolean }>()
  let pending: { to: RouteLocationNormalized; request: AbortController; ready?: Promise<void>; shown?: Promise<void> } | undefined
  let frame = 0
  let timer: number | undefined

  function clear() {
    pending?.request.abort()
    cancelAnimationFrame(frame)
    window.clearTimeout(timer)
    pending = undefined
    destination.value = undefined
    showProgress.value = false
    preparing.value = undefined
  }

  const removeStart = router.beforeEach((to, from) => {
    clear()
    if (!from.name || to.fullPath === from.fullPath) return
    const request = new AbortController()
    // Start the read alongside Vue Router's lazy component import. A failed
    // preparation can still use the controller's normal page loader.
    pending = { to, request, ready: controller.preparePage?.(to, request.signal).catch(() => {}) }
    if (to.name === 'student-attempt' && from.name !== 'student-attempt' && from.meta.role === 'student') {
      const card = { title: assignmentTitle(to.params.id) }
      if (appearance.motionEnabled) {
        // Shown at once and held long enough to be read, then handed to the page's own entrance.
        preparing.value = card
        pending.shown = new Promise(resolve => window.setTimeout(resolve, PREPARE_MIN))
      } else {
        // Without motion it appears only if loading is actually slow.
        const task = pending
        window.setTimeout(() => { if (pending === task) preparing.value = card }, 150)
      }
    }
    // Cached routes can commit within this frame, without rendering a pending shell.
    frame = requestAnimationFrame(() => {
      destination.value = to
      timer = window.setTimeout(() => { showProgress.value = true }, 150)
    })
  })
  const removeResolve = router.beforeResolve(async to => {
    const task = pending
    if (task?.to !== to) return
    await Promise.all([task.ready, task.shown])
    // A snapshot may take a frame after data is ready. Do not make a cached
    // page inert and render the entire pending shell just for that frame.
    if (pending === task) cancelAnimationFrame(frame)
  })
  const removeFinish = router.afterEach((to, _from, failure) => {
    if (pending?.to === to || isNavigationFailure(failure, NavigationFailureType.duplicated)) clear()
  })
  const removeError = router.onError((_error, to) => { if (pending?.to === to) clear() })
  onScopeDispose(() => {
    removeStart()
    removeResolve()
    removeFinish()
    removeError()
    clear()
  })

  return { destination, showProgress, preparing }
}
