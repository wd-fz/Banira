import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Ref } from 'vue'

const pattern = /^(-?\d+(?:\.\d+)?)(.*)$/s

/**
 * Counts a figure up from zero when it first appears, as ScreenBench's numeric micro-motions do.
 * The figure keeps its formatting (decimals and any suffix such as "%" or " 分"). Text that isn't
 * a figure, later updates and pages with animations off show the value straight away.
 */
export function useCountUp(source: () => number | string | null | undefined, element: Ref<HTMLElement | undefined>) {
  const shown = ref(format(source()))
  let frame = 0

  function format(value: number | string | null | undefined) {
    return value === null || value === undefined ? '' : String(value)
  }

  function animate(target: string) {
    cancelAnimationFrame(frame)
    const match = pattern.exec(target)
    const moving = element.value?.closest('[data-motion="full"]')
    if (!match || !moving) {
      shown.value = target
      return
    }
    const [, digits = '0', suffix = ''] = match
    const end = Number(digits)
    const decimals = digits.split('.')[1]?.length ?? 0
    const duration = 900
    const begin = performance.now()
    const step = (time: number) => {
      const progress = Math.min(1, (time - begin) / duration)
      const eased = 1 - Math.pow(2, -10 * progress)
      shown.value = progress >= 1 ? target : `${(end * eased).toFixed(decimals)}${suffix}`
      if (progress < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
  }

  onMounted(() => animate(format(source())))
  watch(source, value => {
    cancelAnimationFrame(frame)
    shown.value = format(value)
  })
  onBeforeUnmount(() => cancelAnimationFrame(frame))
  return shown
}
