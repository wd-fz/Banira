<script setup lang="ts">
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
    <select :id="id" v-model="model" v-bind="$attrs">
      <option v-if="placeholder" value="">{{ placeholder }}</option>
      <option v-for="option in options" :key="option.id" :value="option.id">{{ option.text }}</option>
    </select>
  </div>
</template>
