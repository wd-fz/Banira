<script setup lang="ts" generic="T extends string">
import { MSegmentedButton } from '@m3ui-vue/m3ui-vue'
import { computed } from 'vue'
import { useUiEngine } from '../engines'
import AppButton from './AppButton.vue'

const props = defineProps<{ label: string; options: readonly { value: T; label: string }[] }>()
const model = defineModel<T>({ required: true })
const engine = useUiEngine()
// Callers may carry Vue icon components on their options. M3 interprets icons as glyph names.
const md3Options = computed(() => props.options.map(({ value, label }) => ({ value, label })))
const tabs = computed(() => props.options.map(option => option.label))
const selected = computed(() => props.options.findIndex(option => option.value === model.value))
// Miuix divides the width it is given and never looks at the labels, so ask for enough to give each some air.
const tabWidth = computed(() => {
  const letters = Math.max(0, ...tabs.value.map(label => [...label].reduce((sum, letter) => sum + (letter > '\u2e7f' ? 1 : .6), 0)))
  return `${Math.ceil(tabs.value.length * (letters * 14 + 24))}px`
})

function selectTab(index: number) {
  const option = props.options[index]
  if (option) model.value = option.value
}
</script>

<template>
  <div class="segmented-control" :class="{ 'many-segments': options.length > 3 }">
    <MSegmentedButton v-if="engine.applied === 'md3e'" v-model="model" class="md3-segments"
      :options="md3Options" density="compact" :aria-label="label" />
    <component :is="engine.miuix.MiuixTabRow" v-else-if="engine.applied === 'miuix' && engine.miuix"
      :tabs="tabs" :model-value="selected" contour role="tablist" :aria-label="label" :style="{ width: tabWidth, maxWidth: '100%' }" @update:model-value="selectTab" />
    <div v-else-if="engine.applied === 'konsta'" class="konsta-segments" role="group" :aria-label="label">
      <AppButton v-for="option in options" :key="option.value" size="xs"
        :variant="model === option.value ? 'filled' : 'text'" :aria-pressed="model === option.value" @click="model = option.value">
        {{ option.label }}
      </AppButton>
    </div>
  </div>
</template>

<style scoped>
.segmented-control { min-width: 0; max-width: 100%; overflow-x: auto; }
/* Keep every label intact and let the outer control scroll on narrow screens. */
.segmented-control :deep(.md3-segments) {
  width: max-content;
  max-width: 100%;
  min-width: 0;
}
.many-segments :deep(.md3-segments) {
  min-width: max-content;
  max-width: none;
}
@media (max-width: 420px) {
  .segmented-control:not(.many-segments) :deep(.md3-segments) { grid-auto-columns: minmax(0, auto); }
}
.segmented-control :deep(.md3-segments button) {
  min-height: 40px;
  white-space: nowrap;
  padding-inline: clamp(.35rem, 1.75vw, .9rem);
}
.konsta-segments {
  display: inline-flex;
  gap: .25rem;
  padding: .25rem;
  border-radius: 999px;
  background: var(--app-surface-container);
}
.konsta-segments :deep(button) { white-space: nowrap; }
.konsta-segments :deep(button[aria-pressed="false"]) { color: var(--app-on-surface); }
</style>
