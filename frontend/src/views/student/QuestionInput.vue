<script setup lang="ts">
import { computed, useId } from 'vue'
import type { Answer, Question } from '../../app/models'
import AppTextField from '../../ui/components/AppTextField.vue'
import ProgramInput from './ProgramInput.vue'

const props = defineProps<{ question: Question; value?: Answer; disabled?: boolean; labelId: string }>()
const emit = defineEmits<{ change: [value: Answer] }>()
const groupId = useId()
const textValue = computed(() => typeof props.value === 'string' ? props.value : '')
const selected = computed(() => Array.isArray(props.value) ? props.value : [])
const filled = computed(() => props.value && typeof props.value === 'object' && !Array.isArray(props.value) ? props.value : {})

function toggle(option: string, checked: boolean) {
  emit('change', checked ? [...selected.value, option] : selected.value.filter(value => value !== option))
}
</script>

<template>
  <fieldset :disabled="disabled" :aria-labelledby="labelId" class="answer-input">
    <div v-if="question.type === 'single_choice' || question.type === 'multiple_choice'" class="choice-list">
      <label v-for="option in question.options" :key="option.id" class="choice">
        <input v-if="question.type === 'single_choice'" type="radio" :name="groupId" :checked="value === option.id" @change="emit('change', option.id)" />
        <input v-else type="checkbox" :checked="selected.includes(option.id)" @change="toggle(option.id, ($event.target as HTMLInputElement).checked)" />
        <span>{{ option.text }}</span>
      </label>
    </div>
    <div v-else-if="question.type === 'true_false'" class="choice-list">
      <label v-for="option in [true, false]" :key="String(option)" class="choice">
        <input type="radio" :name="groupId" :checked="value === option" @change="emit('change', option)" />
        <span>{{ option ? '正确' : '错误' }}</span>
      </label>
    </div>
    <div v-else-if="question.type === 'fill_blank'" class="stack">
      <AppTextField v-for="(blank, index) in question.blanks" :key="blank.id"
        :label="blank.label ?? `第 ${index + 1} 空`" :model-value="filled[blank.id] ?? ''" maxlength="20000"
        @update:model-value="emit('change', { ...filled, [blank.id]: $event })" />
    </div>
    <ProgramInput v-else-if="question.type === 'programming'" :code="question.code" :blanks="question.blanks"
      :samples="question.samples" :value="value" :label-id="labelId" @change="emit('change', $event)" />
    <!-- Short answers and essays remain only in versions imported before they were removed. -->
    <AppTextField v-else label="作答内容" :model-value="textValue" multiline
      :rows="question.type === 'essay' ? 8 : 4" maxlength="20000"
      placeholder="在这里填写答案" @update:model-value="emit('change', $event)" />
  </fieldset>
</template>

<style scoped>
.choice-list { display: grid; gap: .7rem; }
.choice {
  display: flex; align-items: center; gap: .78rem; min-height: 55px; padding: .69rem .88rem; border: 1px solid var(--app-border);
  border-radius: 15px; background: var(--app-surface-low); cursor: pointer; overflow-wrap: anywhere;
}
.choice:has(input:checked) { border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container); }
.choice:has(input:focus-visible) { outline: 2px solid var(--app-focus-ring); outline-offset: 2px; }
.choice:has(input:disabled) { cursor: default; }
.choice input { width: 19px; height: 19px; margin: 0; flex: 0 0 auto; accent-color: var(--app-primary); }
</style>
