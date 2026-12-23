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

function selectTab(index: number) {
  const option = props.options[index]
  if (option) model.value = option.value
}
</script>

<template>
  <div class="segmented-control">
    <MSegmentedButton v-if="engine.applied === 'md3e'" v-model="model" class="md3-segments"
      :options="md3Options" density="compact" :aria-label="label" />
    <component :is="engine.miuix.MiuixTabRow" v-else-if="engine.applied === 'miuix' && engine.miuix"
      :tabs="tabs" :model-value="selected" contour role="tablist" :aria-label="label" @update:model-value="selectTab" />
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
/* M3UI uses equal-width columns. Cap the intrinsic width at the available
   width: Banira imports M3 components without the upstream base stylesheet. */
.segmented-control :deep(.md3-segments) {
  width: max-content;
  max-width: 100%;
  min-width: 0;
}
.segmented-control :deep(.md3-segments button) {
  min-height: 40px;
  white-space: nowrap;
  padding-inline: clamp(.35rem, 1.75vw, .9rem);
}
@media (max-width: 420px) {
  /* Give longer labels a larger share instead of truncating all to equal cells. */
  .segmented-control :deep(.md3-segments) { grid-auto-columns: minmax(0, auto); }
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
