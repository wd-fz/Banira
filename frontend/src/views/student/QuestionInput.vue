<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { blankLabel } from '../../app/format'
import type { Answer, Question } from '../../app/models'
import AppChoiceGroup from '../../ui/components/AppChoiceGroup.vue'
import AppTextField from '../../ui/components/AppTextField.vue'
import { fullWidthWarning } from '../../ui/python/trial'
import ProgramInput from './ProgramInput.vue'

const FullProgram = defineAsyncComponent(() => import('./FullProgram.vue'))

const props = defineProps<{ question: Question; value?: Answer; disabled?: boolean; labelId: string }>()
const emit = defineEmits<{ change: [value: Answer] }>()
const textValue = computed(() => typeof props.value === 'string' ? props.value : '')
const selected = computed(() => {
  const value = props.value
  if (Array.isArray(value)) return value
  return typeof value === 'string' || typeof value === 'boolean' ? [value] : []
})
const filled = computed(() => props.value && typeof props.value === 'object' && !Array.isArray(props.value) ? props.value : {})
const choices = computed(() => {
  const question = props.question
  if (question.type === 'true_false') return [{ value: true, label: '正确' }, { value: false, label: '错误' }]
  if (question.type === 'single_choice' || question.type === 'multiple_choice') {
    return question.options.map(option => ({ value: option.id, label: option.text, format: option.textFormat ?? question.contentFormat }))
  }
  return null
})

function choose(option: string | boolean, checked: boolean) {
  if (props.question.type !== 'multiple_choice') {
    emit('change', option)
  } else if (typeof option === 'string') {
    const options = Array.isArray(props.value) ? props.value : []
    emit('change', checked ? [...options, option] : options.filter(value => value !== option))
  }
}
</script>

<template>
  <fieldset :disabled="disabled" :aria-labelledby="labelId" class="answer-input">
    <AppChoiceGroup v-if="choices" :options="choices" :selected="selected" :multiple="question.type === 'multiple_choice'"
      :lettered="question.type !== 'true_false'" :disabled="disabled" :label-id="labelId" @select="choose" />
    <div v-else-if="question.type === 'fill_blank'" class="stack">
      <div v-for="(blank, index) in question.blanks" :key="blank.id">
        <AppTextField :label="blankLabel(blank.label, index)" :model-value="filled[blank.id] ?? ''" maxlength="20000"
          @update:model-value="emit('change', { ...filled, [blank.id]: $event })" />
        <p v-if="fullWidthWarning(filled[blank.id] ?? '')" class="run-warning" role="alert">{{ fullWidthWarning(filled[blank.id] ?? '') }}</p>
      </div>
    </div>
    <ProgramInput v-else-if="question.type === 'programming'" :code="question.code" :blanks="question.blanks"
      :samples="question.samples" :ignore-input-prompts="question.ignoreInputPrompts" :value="value" :label-id="labelId" @change="emit('change', $event)" />
    <FullProgram v-else-if="question.type === 'programming_full'" :question="question"
      :model-value="typeof value === 'string' ? value : undefined" @update:model-value="emit('change', $event ?? '')" />
    <!-- Short answers and essays remain only in versions imported before they were removed. -->
    <AppTextField v-else label="作答内容" :model-value="textValue" multiline
      :rows="question.type === 'essay' ? 8 : 4" maxlength="20000"
      placeholder="在这里填写答案" @update:model-value="emit('change', $event)" />
  </fieldset>
</template>
