import { reactive, shallowRef, watch, type ShallowRef } from 'vue'
import { afterMotion } from '../motion/activity'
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
  _glass?: { stop: () => void; options: ShallowRef<GlassOptions | false | undefined> }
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
    const options = shallowRef(binding.value)
    const stop = watch([() => liquid.ready, options], ([ready, value], _, onCleanup) => {
      if (!ready || value === false) return
      let detach: (() => void) | undefined
      const cancel = afterMotion(() => {
        if (runtime && element.isConnected) detach = attach(element, runtime, value ?? {}).stop
      })
      onCleanup(() => { cancel(); detach?.() })
    }, { immediate: true, flush: 'post' })
    element._glass = { options, stop }
  },
  updated(element, { value }) {
    const state = element._glass
    if (!state) return
    const before = state.options.value
    if ((before === false) !== (value === false) || (before || {}).interactive !== (value || {}).interactive
      || (before || {}).variant !== (value || {}).variant) state.options.value = value
  },
  beforeUnmount(element) {
    element._glass?.stop()
    delete element._glass
  },
}
