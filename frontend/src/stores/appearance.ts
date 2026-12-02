import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import type { Appearance } from '../app/models'

const key = 'banira.device-appearance'
const defaults: Appearance = { colorMode: 'system', accent: 'violet', animations: true }

function readDevice(): Appearance {
  try {
    const stored: Partial<Appearance> | null = JSON.parse(localStorage.getItem(key) ?? 'null')
    if (!stored) return { ...defaults }
    return {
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

  function setAccount(appearance: Appearance | null) {
    account.value = appearance ? { ...appearance } : null
  }

  function update(appearance: Appearance, signedIn: boolean) {
    if (signedIn) setAccount(appearance)
    else device.value = { ...appearance }
  }

  return { active, device, setAccount, update }
})
