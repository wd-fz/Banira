import { ref, watch, type Ref } from 'vue'
import { ApiFailure, type BaniraApi } from './api'
import type { StudentSession, Viewer } from './models'

const warningMs = 60_000
const activityInterval = 15_000

/** Track only real input. Background refreshes, timers and iframe messages cannot keep a shared PC signed in. */
export function createStudentSession(viewer: Ref<Viewer | null>, api: BaniraApi, saveDraft: () => void, exit: () => void) {
  const seconds = ref(0)
  const pending = ref(false)
  const error = ref('')
  const notice = ref('')
  let renew = async () => {}
  let notifyLogout = () => {}

  watch(() => viewer.value?.studentSession?.key ?? viewer.value?.id, (key, _, cleanup) => {
    seconds.value = 0
    pending.value = false
    error.value = ''
    if (viewer.value) notice.value = ''
    const session = viewer.value?.studentSession
    if (!key || !session || viewer.value?.role !== 'student') return

    let active = true
    let timer: number | undefined
    let deadline = Date.now() + session.remainingMs
    let monotonic = performance.now() + session.remainingMs
    let attempted = -Infinity
    const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('banira.student.' + key) : null
    const remaining = () => Math.min(deadline - Date.now(), monotonic - performance.now())
    function expire(message = '登录已超时，请重新登录。') {
      if (!active) return
      notice.value = message
      // A different account may already own the cookie. Never send an unscoped logout on timeout.
      exit()
    }

    function tick() {
      window.clearTimeout(timer)
      const ms = remaining()
      if (ms <= 0) return expire()
      if (ms <= warningMs && !seconds.value) saveDraft()
      seconds.value = ms > warningMs ? 0 : Math.ceil(ms / 1000)
      timer = window.setTimeout(tick, ms > warningMs ? ms - warningMs : Math.min(ms, 1000))
    }

    function confirm(until: number) {
      deadline = until
      monotonic = performance.now() + until - Date.now()
      error.value = ''
      tick()
    }

    async function extend() {
      if (!active || pending.value) return
      if (remaining() <= 0) return expire()
      attempted = performance.now()
      const started = Date.now()
      pending.value = true
      try {
        const result = await api.change<StudentSession>('/auth/activity', 'POST', { key })
        if (!active) return
        if (result.key !== key) return expire('登录状态已变更，请重新登录。')
        // Count the network round trip against the deadline, never extend it optimistically.
        const until = started + result.remainingMs
        if (until > deadline) {
          confirm(until)
          channel?.postMessage(until)
        }
        if (seconds.value) error.value = '本次登录即将达到时限，请退出后重新登录。'
      } catch (failure) {
        if (!active) return
        if (failure instanceof ApiFailure && [401, 403, 409].includes(failure.status)) {
          return expire('登录已失效，请重新登录。')
        }
        error.value = '未能延长登录时间，请检查网络后重试。'
      } finally {
        if (active) pending.value = false
      }
    }

    function activity(event?: Event) {
      if (seconds.value || document.hidden || performance.now() - attempted < activityInterval) return
      if (event && (!event.isTrusted || (event.type === 'pointermove' && event instanceof MouseEvent
        && !event.movementX && !event.movementY))) return
      void extend()
    }

    if (channel) channel.onmessage = ({ data }) => {
      if (!active) return
      if (data === 'logout') expire('已在其他页面退出登录。')
      else if (Number.isSafeInteger(data) && data > deadline) confirm(data)
    }
    renew = extend
    notifyLogout = () => channel?.postMessage('logout')
    const inputs = ['keydown', 'pointerdown', 'pointermove', 'wheel', 'input', 'touchstart']
    for (const name of inputs) window.addEventListener(name, activity, { capture: true, passive: true })
    window.addEventListener('pageshow', tick)
    document.addEventListener('visibilitychange', tick)
    // A resource-origin HTML assignment does not bubble DOM events. Only the browser can set transient activation.
    const frames = window.setInterval(() => {
      if (document.activeElement instanceof HTMLIFrameElement && navigator.userActivation?.isActive) activity()
    }, 2000)
    cleanup(() => {
      active = false
      channel?.close()
      window.clearTimeout(timer)
      window.clearInterval(frames)
      for (const name of inputs) window.removeEventListener(name, activity, true)
      window.removeEventListener('pageshow', tick)
      document.removeEventListener('visibilitychange', tick)
      renew = async () => {}
      notifyLogout = () => {}
    })
    tick()
  }, { flush: 'sync' })

  return { seconds, pending, error, notice, renew: () => renew(), notifyLogout: () => notifyLogout() }
}
