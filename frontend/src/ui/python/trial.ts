import { computed, ref, watch, type Ref, type WatchSource } from 'vue'

// The runners allow only one in-flight task. Invalidate synchronously, even
// when the user changes a value and then changes it back before completion.
export function useTrialOutput(running: Readonly<Ref<boolean>>, inputs: WatchSource[], cancel?: () => void) {
  const current = ref(false)
  watch(inputs, () => {
    current.value = false
    cancel?.()
  }, { flush: 'sync' })
  function begin() {
    if (!running.value) current.value = true
  }
  return { begin, visible: computed(() => current.value && !running.value) }
}
