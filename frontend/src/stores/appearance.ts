import { defineStore } from 'pinia'
import { computed, onScopeDispose, ref, watch } from 'vue'
import type { Appearance, UiEngine } from '../app/models'

const key = 'banira.device-appearance'
const engines: readonly UiEngine[] = ['md3e', 'miuix', 'konsta']
const defaults: Appearance = { uiEngine: 'md3e', material: 'frost', colorMode: 'system', accent: 'violet', animations: true }

/** Fills what an older account or device record lacks: a missing or unknown engine is MD3E, a missing material frost. */
export function normalizeAppearance(stored: Partial<Appearance> | null | undefined): Appearance {
  if (!stored) return { ...defaults }
  return {
    uiEngine: engines.includes(stored.uiEngine as UiEngine) ? stored.uiEngine as UiEngine : 'md3e',
    material: stored.material === 'liquid' ? 'liquid' : 'frost',
    colorMode: stored.colorMode === 'light' || stored.colorMode === 'dark' ? stored.colorMode : 'system',
    accent: stored.accent === 'teal' || stored.accent === 'blue' ? stored.accent : 'violet',
    animations: stored.animations !== false,
  }
}

function readDevice(): Appearance {
  try {
    return normalizeAppearance(JSON.parse(localStorage.getItem(key) ?? 'null'))
  } catch {
    return { ...defaults }
  }
}

export const useAppearance = defineStore('appearance', () => {
  const device = ref(readDevice())
  const account = ref<Appearance | null>(null)
  const active = computed(() => account.value ?? device.value)
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)')
  const systemReduce = ref(reduce.matches)
  const motionEnabled = computed(() => active.value.animations && !systemReduce.value)
  const updateMotion = (event: MediaQueryListEvent) => { systemReduce.value = event.matches }
  reduce.addEventListener('change', updateMotion)
  onScopeDispose(() => reduce.removeEventListener('change', updateMotion))

  watch(device, value => {
    try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* Private browser storage can be disabled. */ }
  })

  function setAccount(appearance: Partial<Appearance> | null) {
    account.value = appearance ? normalizeAppearance(appearance) : null
  }

  function update(appearance: Appearance, signedIn: boolean) {
    if (signedIn) setAccount(appearance)
    else device.value = { ...appearance }
  }

  return { active, device, motionEnabled, setAccount, update }
})
