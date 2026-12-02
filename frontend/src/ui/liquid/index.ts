import { reactive, watch } from 'vue'
import type { Directive } from 'vue'
import { useAppearance } from '../../stores/appearance'

type Runtime = typeof import('./runtime')

/**
 * The iOS engine's Liquid Glass, LiquidUI's material ported to Vue. Frost is
 * the default; Liquid Glass is an upgrade chosen in settings. Its code (the
 * lens, optics and rim painting) is fetched the first time it's turned on,
 * and the glass switches over only once it has loaded.
 */
export const liquid = reactive({ wanted: false, ready: false, loading: false, error: '' })

let runtime: Runtime | null = null

export async function useLiquidGlass(on: boolean) {
  liquid.wanted = on
  if (!on) {
    liquid.ready = false
    return
  }
  if (!runtime) {
    liquid.loading = true
    try {
      runtime = await import('./runtime')
      liquid.error = ''
    } catch {
      liquid.error = 'Liquid Glass 资源加载失败，已保留毛玻璃。请检查网络后重试。'
    } finally {
      liquid.loading = false
    }
  }
  liquid.ready = liquid.wanted && runtime !== null
}

export interface GlassOptions {
  /** Apple's regular glass frosts what's behind it; clear barely softens it. */
  variant?: 'regular' | 'clear'
  /** Answers a press as a control's glass does: lights up, grows, follows a drag. */
  interactive?: boolean
}

interface Glassy extends HTMLElement {
  _glass?: { stopWatch: () => void; stop?: () => void; refit?: () => void; options?: GlassOptions | false }
}

function attach(element: Glassy, runtime: Runtime, options: GlassOptions) {
  element.classList.add('lg-glass')
  element.dataset.variant = options.variant ?? 'regular'
  element.toggleAttribute('data-interactive', Boolean(options.interactive))
  const refraction = runtime.attachRefraction(element)
  const appearance = useAppearance()
  const release = options.interactive ? watch(() => appearance.motionEnabled, (enabled, _, onCleanup) => {
    if (enabled) onCleanup(runtime.attachPress(element))
  }, { immediate: true }) : undefined
  return {
    refit: refraction.refit,
    stop() {
      release?.()
      refraction.stop()
      element.classList.remove('lg-glass')
      for (const name of ['variant', 'interactive', 'pressed', 'within', 'rim', 'drawn']) delete element.dataset[name]
      element.style.removeProperty('scale')
      element.style.removeProperty('translate')
      for (const name of ['--lg-filter', '--lg-rim', '--lg-x', '--lg-y']) element.style.removeProperty(name)
    },
  }
}

/** `v-glass` (or `v-glass="{ interactive: true }"`): Liquid Glass on this element while the upgrade is on. */
export const vGlass: Directive<Glassy, GlassOptions | false | undefined> = {
  mounted(element, binding) {
    const state: NonNullable<Glassy['_glass']> = { stopWatch: () => {}, options: binding.value }
    element._glass = state
    state.stopWatch = watch(() => liquid.ready, ready => {
      state.stop?.()
      state.stop = state.refit = undefined
      if (!ready || !runtime || state.options === false || !element.isConnected) return
      const glass = attach(element, runtime, state.options ?? {})
      state.stop = glass.stop
      state.refit = glass.refit
    }, { immediate: true, flush: 'post' })
  },
  updated(element, binding) {
    const state = element._glass
    if (!state) return
    const before = JSON.stringify(state.options ?? {})
    state.options = binding.value
    if (JSON.stringify(binding.value ?? {}) !== before && liquid.ready && runtime) {
      state.stop?.()
      state.stop = state.refit = undefined
      if (binding.value !== false) Object.assign(state, attach(element, runtime, binding.value ?? {}))
    } else state.refit?.()
  },
  beforeUnmount(element) {
    const state = element._glass
    state?.stopWatch()
    state?.stop?.()
    delete element._glass
  },
}
