<script setup lang="ts">
import { defineAsyncComponent, useId } from 'vue'
import type { Option } from '../../../app/models'

const StyledInput = defineAsyncComponent(() => import('../../../ui/components/AppTextField.vue'))
const StyledSelect = defineAsyncComponent(() => import('../../../ui/components/AppSelect.vue'))
const props = defineProps<{
  lite?: boolean
  label: string
  field?: string
  inputmode?: 'decimal'
  options?: Option[]
  type?: 'text' | 'number' | 'date' | 'datetime-local' | 'password'
  rows?: number
  disabled?: boolean
  maxlength?: number
}>()
const value = defineModel<string>({ required: true })
const id = useId()
function update(event: Event) {
  value.value = (event.target as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement).value
}
</script>

<template>
  <div :data-editor-field="field ?? label">
    <label v-if="props.lite" :for="id">
      {{ label }}
      <select v-if="options" :id="id" :value="value" :disabled="disabled" @change="update">
        <option v-for="option in options" :key="option.id" :value="option.id">{{ option.text }}</option>
      </select>
      <textarea v-else-if="rows" :id="id" :rows="rows" :value="value" :maxlength="maxlength" :disabled="disabled" @input="update" />
      <input v-else :id="id" :type="type ?? 'text'" :inputmode="inputmode" :value="value" :maxlength="maxlength" :disabled="disabled" @input="update" />
    </label>
    <StyledSelect v-else-if="options" v-model="value" :label="label" :options="options" :disabled="disabled" />
    <StyledInput v-else :inputmode="inputmode" v-model="value" :label="label" :type="type" :multiline="Boolean(rows)" :rows="rows"
      :maxlength="maxlength" :disabled="disabled" />
  </div>
</template>
