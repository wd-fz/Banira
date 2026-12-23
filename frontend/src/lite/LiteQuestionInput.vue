<script setup lang="ts">
import { optionLabel } from '../app/format'
import { fullWidthWarning } from '../ui/python/trial'
import { computed, defineAsyncComponent } from 'vue'
import { blankLabel } from '../app/format'
import type { Answer, Question } from '../app/models'
import LiteProgram from './LiteProgram.vue'

const FullProgram = defineAsyncComponent(() => import('../views/student/FullProgram.vue'))
const props = defineProps<{ question: Question; labelId: string; disabled?: boolean }>()
const value = defineModel<Answer>({ default: null })
const filled = computed(() => value.value && typeof value.value === 'object' && !Array.isArray(value.value) ? value.value : {})
const choices = computed(() => Array.isArray(value.value) ? value.value : [])
function choose(id: string, event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  value.value = props.question.type === 'single_choice' ? id : checked ? [...choices.value, id] : choices.value.filter(item => item !== id)
}
</script>

<template>
  <fieldset :disabled="disabled" :aria-labelledby="labelId">
    <template v-if="question.type === 'single_choice' || question.type === 'multiple_choice'">
      <p v-for="(option, optionIndex) in question.options" :key="option.id"><label>
        <input :type="question.type === 'multiple_choice' ? 'checkbox' : 'radio'" :name="question.id"
          :checked="value === option.id || choices.includes(option.id)" @change="choose(option.id, $event)">
        {{ optionLabel(optionIndex) }}. {{ option.text }}
      </label></p>
    </template>
    <template v-else-if="question.type === 'true_false'">
      <p v-for="choice in [true, false]" :key="String(choice)"><label>
        <input type="radio" :name="question.id" :checked="value === choice" @change="value = choice"> {{ choice ? '正确' : '错误' }}
      </label></p>
    </template>
    <template v-else-if="question.type === 'fill_blank'">
      <p v-for="(blank, index) in question.blanks" :key="blank.id"><label>{{ blankLabel(blank.label, index) }}
        <input :value="filled[blank.id] ?? ''" maxlength="20000" @input="value = { ...filled, [blank.id]: ($event.target as HTMLInputElement).value }">
      </label><span v-if="fullWidthWarning(filled[blank.id] ?? '')" role="alert">{{ fullWidthWarning(filled[blank.id] ?? '') }}</span></p>
    </template>
    <LiteProgram v-else-if="question.type === 'programming'" :question="question" :value="value" editable @change="value = $event" />
    <FullProgram v-else-if="question.type === 'programming_full'" :question="question" lite
      :model-value="typeof value === 'string' ? value : undefined" @update:model-value="value = $event ?? null" />
    <label v-else>作答内容
      <textarea :value="typeof value === 'string' ? value : ''" rows="3" maxlength="20000" @input="value = ($event.target as HTMLTextAreaElement).value" />
    </label>
  </fieldset>
</template>
