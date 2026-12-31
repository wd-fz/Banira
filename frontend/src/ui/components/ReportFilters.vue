<script setup lang="ts">
import type { Option } from '../../app/models'
import { useUiEngine } from '../engines'
import MiuixDateRange from '../engines/miuix/DateRange.vue'
import AppSelect from './AppSelect.vue'
import AppTextField from './AppTextField.vue'

defineProps<{ label: string; group: string; classes: Option[]; from: string; to: string }>()
const emit = defineEmits<{ update: [value: { class?: string; from?: string; to?: string }] }>()
const engine = useUiEngine()
</script>

<template>
  <section v-if="engine.applied === 'md3e'" class="surface-card an-filters md-filters" :aria-label="label">
    <AppSelect label="班级" :model-value="group" :options="classes" placeholder="全部班级"
      @update:model-value="emit('update', { class: $event || undefined })" />
    <slot />
    <AppTextField label="发布日期从" type="date" :model-value="from" :max="to || undefined"
      @change="emit('update', { from: ($event.target as HTMLInputElement).value || undefined })" />
    <AppTextField label="到" type="date" :model-value="to" :min="from || undefined"
      @change="emit('update', { to: ($event.target as HTMLInputElement).value || undefined })" />
    <slot name="meta" />
  </section>
  <section v-else-if="engine.miuix" class="mx-filters" :aria-label="label">
    <component :is="engine.miuix.MiuixCard">
      <AppSelect label="班级" :model-value="group" :options="classes" placeholder="全部班级"
        @update:model-value="emit('update', { class: $event || undefined })" />
      <slot />
      <MiuixDateRange :from="from" :to="to" @apply="emit('update', $event)" />
    </component>
    <div v-if="$slots.meta" class="mx-filter-meta"><slot name="meta" /></div>
  </section>
</template>

<style scoped>
.md-filters { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1rem; align-items: end; }
.mx-filter-meta { margin: .5rem .9rem 0; }
@media (max-width: 1100px) {
  .md-filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .md-filters:has(.an-filter-meta) > :first-child, .md-filters :deep(.an-filter-meta) { grid-column: 1 / -1; }
}
@media (max-width: 540px) {
  .md-filters { grid-template-columns: minmax(0, 1fr); }
}
</style>
