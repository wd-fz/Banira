import { onScopeDispose, ref } from 'vue'

/** The current time, kept fresh while a page is open, for "time left" labels. */
export function useNow(every = 30_000) {
  const now = ref(Date.now())
  const timer = window.setInterval(() => { now.value = Date.now() }, every)
  onScopeDispose(() => window.clearInterval(timer))
  return now
}
