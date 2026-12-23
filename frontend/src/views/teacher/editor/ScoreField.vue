<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import EditorField from './EditorField.vue'

const props = defineProps<{
  lite?: boolean
  disabled?: boolean
  optional?: boolean
  label: string
  field?: string
  modelValue: number | null
}>()
const emit = defineEmits<{ 'update:modelValue': [amount: number | null] }>()
const display = (amount: number | null) => amount == null ? '' : String(amount / 100)
const input = ref(display(props.modelValue))

// Keep the text while typing (including "0."). Never round a third decimal or
// let an invalid value leave the previous, valid score in the document.
function parse(raw: string) {
  const value = raw.normalize('NFKC').trim()
  if (!value && props.optional) return null
  if (!/^(?:\d+(?:\.\d{0,2})?|\.\d{1,2})$/.test(value)) return 0
  const [whole, fraction = ''] = value.split('.')
  const amount = Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
  return amount <= 1_000_000 ? amount : 0
}

const invalid = computed(() => parse(input.value) === 0)
watch(() => props.modelValue, value => {
  if (value !== parse(input.value)) input.value = display(value)
})
function change(raw: string) {
  input.value = raw
  emit('update:modelValue', parse(raw))
}
</script>

<template>
  <div>
    <EditorField :model-value="input" :field="field" :label="label" :lite="lite" inputmode="decimal"
      :disabled="disabled" @update:model-value="change" />
    <p v-if="invalid" role="alert">请填 0.01 至 10000 分，最多两位小数。</p>
  </div>
</template>
