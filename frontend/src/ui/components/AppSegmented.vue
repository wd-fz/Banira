<script setup lang="ts" generic="T extends string">
import { MSegmentedButton } from '@m3ui-vue/m3ui-vue'
import { computed } from 'vue'
import { useUiEngine } from '../engines'

const props = defineProps<{ label: string; options: readonly { value: T; label: string }[] }>()
const model = defineModel<T>({ required: true })
const engine = useUiEngine()
// Callers may carry Vue icon components on their options. M3 interprets icons as glyph names.
const md3Options = computed(() => props.options.map(({ value, label }) => ({ value, label })))
const tabs = computed(() => props.options.map(option => option.label))
const selected = computed(() => props.options.findIndex(option => option.value === model.value))
// Miuix contour tabs divide the available width equally. Reserve their 62px
// minimum, a 5px gap between tabs and another 5px at each end.
const tabWidth = computed(() => {
  const letters = Math.max(0, ...tabs.value.map(label => [...label].reduce((sum, letter) => sum + (letter > '\u2e7f' ? 1 : .6), 0)))
  const tab = Math.max(62, Math.ceil(letters * 14 + 24))
  return `${tabs.value.length * (tab + 5) + 5}px`
})

// Miuix supplies focusable tab buttons and handles activation. Move focus
// without changing a URL-backed filter until Enter or Space is pressed.
function moveTab(event: KeyboardEvent) {
  if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return
  const row = event.currentTarget as HTMLElement
  const tabs = Array.from(row.querySelectorAll<HTMLElement>('[role="tab"]'))
  const current = tabs.indexOf(event.target as HTMLElement)
  if (current < 0) return
  const count = tabs.length
  let index: number
  switch (event.key) {
    case 'ArrowLeft': index = (current + count - 1) % count; break
    case 'ArrowRight': index = (current + 1) % count; break
    case 'Home': index = 0; break
    case 'End': index = count - 1; break
    default: return
  }
  event.preventDefault()
  tabs[index]?.focus()
}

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
      :tabs="tabs" :model-value="selected" contour role="tablist" :aria-label="label" :style="{ width: tabWidth, maxWidth: '100%' }"
      @keydown="moveTab" @update:model-value="selectTab" />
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
</style>
