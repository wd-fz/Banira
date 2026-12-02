<script setup lang="ts">
import { ChevronDown } from '@lucide/vue'
import { useId } from 'vue'
import type { Option } from '../../app/models'

defineOptions({ inheritAttrs: false })
defineProps<{ label: string; options: Option[]; placeholder?: string }>()
const model = defineModel<string>({ required: true })
const id = useId()
</script>

<template>
  <div class="app-field">
    <label :for="id" class="app-field-label">{{ label }}</label>
    <div class="app-input-wrap">
      <select v-bind="$attrs" :id="id" v-model="model">
        <option v-if="placeholder" value="">{{ placeholder }}</option>
        <option v-for="option in options" :key="option.id" :value="option.id">{{ option.text }}</option>
      </select>
      <ChevronDown class="select-arrow" :size="18" aria-hidden="true" />
    </div>
  </div>
</template>
