<script setup lang="ts">
import { computed, useId } from 'vue'
import type { Option } from '../../app/models'
import { useUiEngine } from '../engines'

defineOptions({ inheritAttrs: false })
defineProps<{ label: string; options: Option[]; placeholder?: string }>()
const model = defineModel<string>({ required: true })
const id = useId()
const engine = useUiEngine()
const konsta = computed(() => engine.applied === 'konsta' ? engine.konsta?.KonstaListInput : undefined)
</script>

<template>
  <div class="app-field" :class="{ 'konsta-field': konsta }">
    <label :for="id" class="app-field-label">{{ label }}</label>
    <component :is="konsta ?? 'select'"
      v-bind="{ ...$attrs, ...(konsta ? { component: 'div', class: 'konsta-select', type: 'select', inputId: id, dropdown: true } : { id }) }"
      :value="model" @change="(event: Event) => model = (event.target as HTMLSelectElement).value">
      <option v-if="placeholder" value="">{{ placeholder }}</option>
      <option v-for="option in options" :key="option.id" :value="option.id">{{ option.text }}</option>
    </component>
  </div>
</template>
