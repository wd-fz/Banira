import { defineStore } from 'pinia'
import { computed, onScopeDispose, ref, watch } from 'vue'
import { normalizeAppearance, readDeviceAppearance, saveDeviceAppearance } from '../app/interfaceMode'
import type { Appearance } from '../app/models'

export const useAppearance = defineStore('appearance', () => {
  const device = ref(readDeviceAppearance())
  const account = ref<Appearance | null>(null)
  const active = computed(() => account.value ?? device.value)
  const darkMedia = window.matchMedia('(prefers-color-scheme: dark)')
  const systemDark = ref(darkMedia.matches)
  const colorMode = computed(() => active.value.colorMode === 'system'
    ? (systemDark.value ? 'dark' : 'light') : active.value.colorMode)
  const updateMode = (event: MediaQueryListEvent) => { systemDark.value = event.matches }
  darkMedia.addEventListener('change', updateMode)
  onScopeDispose(() => darkMedia.removeEventListener('change', updateMode))

  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)')
  const systemReduce = ref(reduce.matches)
  const motionEnabled = computed(() => active.value.uiEngine !== 'html' && active.value.animations && !systemReduce.value)
  const updateMotion = (event: MediaQueryListEvent) => { systemReduce.value = event.matches }
  reduce.addEventListener('change', updateMotion)
  onScopeDispose(() => reduce.removeEventListener('change', updateMotion))

  watch(device, saveDeviceAppearance, { flush: 'sync' })

  function setAccount(appearance: Partial<Appearance> | null) {
    account.value = appearance ? normalizeAppearance(appearance) : null
  }

  function update(appearance: Appearance, signedIn: boolean) {
    if (signedIn) setAccount(appearance)
    else device.value = normalizeAppearance(appearance)
  }

  return { active, device, colorMode, motionEnabled, setAccount, update }
})
