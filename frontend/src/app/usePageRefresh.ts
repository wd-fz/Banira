import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useUiController } from './controller'
import { online } from './offline'

export function usePageRefresh(active: () => boolean, fast = () => false) {
  const route = useRoute()
  const { execute } = useUiController()
  const path = route.path
  const disconnected = ref(false)
  let timer = 0
  let running = false
  let disposed = false

  function schedule() {
    clearTimeout(timer)
    if (disposed || !active() || route.path !== path) return
    const wait = document.hidden || disconnected.value ? 4_000 : fast() ? 900 : 2_200
    timer = window.setTimeout(refresh, wait + Math.random() * 500)
  }

  async function refresh() {
    if (running || disposed || route.path !== path) return
    if (!online.value) {
      disconnected.value = true
      schedule()
      return
    }
    running = true
    try {
      const response = await execute?.({ type: 'page:refresh', path: route.fullPath })
      disconnected.value = response?.ok === false
    } finally {
      running = false
      schedule()
    }
  }

  watch(active, schedule, { immediate: true })
  onMounted(() => {
    window.addEventListener('online', refresh)
    document.addEventListener('visibilitychange', refresh)
  })
  onUnmounted(() => {
    disposed = true
    clearTimeout(timer)
    window.removeEventListener('online', refresh)
    document.removeEventListener('visibilitychange', refresh)
  })
  return { disconnected, refresh }
}
