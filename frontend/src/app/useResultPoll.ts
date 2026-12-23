import { watch } from 'vue'
import { useRoute } from 'vue-router'
import { useUiController } from './controller'
import type { AssignmentStatus } from './models'

export function useResultPoll(status: () => AssignmentStatus | undefined) {
  const controller = useUiController()
  const route = useRoute()
  watch(status, (state, _, cleanup) => {
    if (state !== 'PENDING_JUDGE') return
    const path = route.fullPath
    let fetching = false
    const timer = window.setInterval(async () => {
      if (fetching || path !== route.fullPath || !navigator.onLine) return
      fetching = true
      try {
        await controller.execute?.({ type: route.name === 'student-attempt' ? 'page:reload' : 'result:refresh', path })
      }
      finally { fetching = false }
    }, 2_000)
    cleanup(() => window.clearInterval(timer))
  }, { immediate: true })
}
