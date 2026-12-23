<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import type { Question } from '../../app/models'
import ProgramTrial from './ProgramTrial.vue'

const AppCodeEditor = defineAsyncComponent(() => import('../../ui/components/AppCodeEditor.vue'))
const props = defineProps<{ question: Extract<Question, { type: 'programming_full' }>; lite?: boolean; readonly?: boolean }>()
const answer = defineModel<string | undefined>({ required: true })
const code = computed({ get: () => answer.value ?? (props.readonly ? '' : props.question.starterCode), set: value => { answer.value = value } })
</script>

<template>
  <div class="program stack">
    <label v-if="lite">Python 代码<br>
      <textarea v-model="code" :readonly="readonly" rows="9" cols="36" maxlength="20000" spellcheck="false" />
    </label>
    <AppCodeEditor v-else v-model="code" label="Python 代码" :readonly="readonly" />
    <ProgramTrial v-if="!readonly" :code="code" :samples="question.samples" :ignore-input-prompts="question.ignoreInputPrompts" :lite="lite" full />
  </div>
</template>
