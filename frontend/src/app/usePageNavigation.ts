import { onScopeDispose, ref, shallowRef } from 'vue'
import { isNavigationFailure, NavigationFailureType, useRouter } from 'vue-router'
import type { RouteLocationNormalized } from 'vue-router'
import type { UiController } from './controller'

export function usePageNavigation(controller: UiController) {
  const router = useRouter()
  const destination = shallowRef<RouteLocationNormalized>()
  const showProgress = ref(false)
  let pending: { to: RouteLocationNormalized; request: AbortController; ready?: Promise<void> } | undefined
  let frame = 0
  let timer: number | undefined

  function clear() {
    pending?.request.abort()
    cancelAnimationFrame(frame)
    window.clearTimeout(timer)
    pending = undefined
    destination.value = undefined
    showProgress.value = false
  }

  const removeStart = router.beforeEach((to, from) => {
    clear()
    if (!from.name || to.fullPath === from.fullPath) return
    const request = new AbortController()
    // Start the read alongside Vue Router's lazy component import. A failed
    // preparation can still use the controller's normal page loader.
    pending = { to, request, ready: controller.preparePage?.(to, request.signal).catch(() => {}) }
    // Cached routes can commit within this frame, without rendering a pending shell.
    frame = requestAnimationFrame(() => {
      destination.value = to
      timer = window.setTimeout(() => { showProgress.value = true }, 150)
    })
  })
  const removeResolve = router.beforeResolve(async to => {
    const task = pending
    if (task?.to !== to) return
    await task.ready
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

  return { destination, showProgress }
}
