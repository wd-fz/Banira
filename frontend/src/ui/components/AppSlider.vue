<script setup lang="ts">
import { MSlider } from '@m3ui-vue/m3ui-vue'
import { useUiEngine } from '../engines'

const props = defineProps<{ label: string; min: number; max: number; step: number; display: string }>()
const model = defineModel<number>({ required: true })
const engine = useUiEngine()

// Miuix 0.1.1 supports pointer input and slider ARIA but has no key handler.
function onKey(event: KeyboardEvent) {
  const { min, max, step } = props
  const changes: Record<string, number> = {
    ArrowLeft: -step, ArrowDown: -step, ArrowUp: step, ArrowRight: step,
    PageDown: -step * 5, PageUp: step * 5, Home: min - model.value, End: max - model.value,
  }
  const delta = changes[event.key]
  if (delta === undefined) return
  event.preventDefault()
  model.value = Math.min(max, Math.max(min, model.value + delta))
}
</script>

<template>
  <div class="app-slider">
    <div><span class="app-field-label">{{ label }}</span><span>{{ display }}</span></div>
    <component :is="engine.miuix.MiuixSlider" v-if="engine.applied === 'miuix' && engine.miuix"
      v-model="model" :min="min" :max="max" :step="step" :aria-label="label" :aria-valuetext="display" @keydown="onKey" />
    <MSlider v-else :model-value="model" :min="min" :max="max" :step="step" :aria-label="label"
      size="sm" @update:model-value="typeof $event === 'number' && (model = $event)" />
  </div>
</template>

<style scoped>
.app-slider {
  --color-primary: var(--app-primary);
  --color-secondary-container: var(--app-secondary-container);
  --m-color-slider-background: var(--app-surface-high);
  min-width: 0;
}
.app-slider > div:first-child {
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: var(--app-primary);
  font-size: .85rem;
  font-weight: 650;
}
</style>
