<script setup lang="ts">
import { shallowRef, watchPostEffect } from 'vue'
import { useAppearance } from '../../stores/appearance'
import { afterMotion } from '../motion/activity'
import { liquid } from '.'

const props = withDefaults(defineProps<{ control?: boolean; enabled?: boolean }>(), { enabled: true })
const appearance = useAppearance()
const surface = shallowRef<typeof liquid.glass>()

// LiquidUI measures and paints the glass on mount. Keep frost in place while
// Banira is moving the new page or dialog into position.
watchPostEffect(onCleanup => {
  const glass = props.enabled ? liquid.glass : undefined
  if (glass) onCleanup(afterMotion(() => { surface.value = glass }))
  else surface.value = undefined
})
</script>

<template>
  <component v-if="surface" :is="surface" :class="control ? 'liquid-control' : 'liquid-surface'"
    :interactive="control && appearance.motionEnabled" :aria-hidden="control ? undefined : 'true'">
    <slot />
  </component>
  <slot v-else />
</template>
