import { defineStore } from 'pinia'
import { computed, nextTick, ref, watch } from 'vue'
import type { Appearance } from '../app/models'
import { startThemeTransition } from '../ui/motion/themeTransition'

const key = 'banira.device-appearance'
const defaults: Appearance = { uiEngine: 'md3e', colorMode: 'system', accent: 'violet', animations: true }

function readDevice(): Appearance {
  try {
    const stored: Partial<Appearance> | null = JSON.parse(localStorage.getItem(key) ?? 'null')
    if (!stored) return { ...defaults }
    return {
      uiEngine: stored.uiEngine === 'konsta' ? 'konsta' : 'md3e',
      colorMode: stored.colorMode === 'light' || stored.colorMode === 'dark' ? stored.colorMode : 'system',
      accent: stored.accent === 'teal' || stored.accent === 'blue' ? stored.accent : 'violet',
      animations: stored.animations !== false,
    }
  } catch {
    return { ...defaults }
  }
}

export const useAppearance = defineStore('appearance', () => {
  const device = ref(readDevice())
  const account = ref<Appearance | null>(null)
  const active = computed(() => account.value ?? device.value)

  watch(device, value => {
    try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* Private browser storage can be disabled. */ }
  })

  function setAccount(appearance: Partial<Appearance> | null) {
    // Accounts saved before engine switching existed have no engine: they start on MD3E.
    account.value = appearance ? { ...defaults, ...appearance, uiEngine: appearance.uiEngine === 'konsta' ? 'konsta' : 'md3e' } : null
  }

  function update(appearance: Appearance, signedIn: boolean) {
    const before = active.value
    const apply = () => {
      if (signedIn) setAccount(appearance)
      else device.value = { ...appearance }
    }
    // Colour changes morph in place. An engine change is animated by the root once its resources load.
    if (before.colorMode === appearance.colorMode && before.accent === appearance.accent) return apply()
    const reduced = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches
    void startThemeTransition(before.animations && appearance.animations && !reduced, async () => {
      apply()
      await nextTick()
    })
  }

  return { active, device, setAccount, update }
})
