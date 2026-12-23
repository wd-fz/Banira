<script setup lang="ts">
import { computed } from 'vue'
import { assemble, blankLabel } from '../app/format'
import type { Answer, Question } from '../app/models'
import ProgramTrial from '../views/student/ProgramTrial.vue'

const props = defineProps<{
  question: Extract<Question, { type: 'programming' }>
  value?: Answer
  editable?: boolean
  checks?: Record<string, boolean>
}>()
const emit = defineEmits<{ change: [value: Record<string, string>] }>()

const filled = computed(() => props.value && typeof props.value === 'object' && !Array.isArray(props.value) ? props.value : {})
const blanks = computed(() => props.question.blanks.map(({ id, label }, index) => ({
  id, label: blankLabel(label, index), number: '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'[index] ?? `[${index + 1}]`,
})))
const unfilled = computed(() => blanks.value.filter(({ id }) => !filled.value[id]?.trim()).length)
const preview = computed(() => assemble(props.question.code, Object.fromEntries(blanks.value.map(({ id, number }) => [id, filled.value[id] || number]))))

function edit(id: string, event: Event) {
  if ((event as InputEvent).isComposing) return
  const value = (event.target as HTMLInputElement).value
  emit('change', { ...filled.value, [id]: value })
}
</script>

<template>
  <p v-if="editable"><strong>请在代码下方的编号输入框中填空。</strong>填写后可以在代码里看到变化。</p>
  <p><label>Python 代码<br><textarea :value="preview" cols="25" rows="6" readonly spellcheck="false"></textarea></label></p>
  <template v-if="editable">
    <p v-for="blank in blanks" :key="blank.id">
      {{ blank.number }} <label>{{ blank.label }}<br>
        <input :value="filled[blank.id] ?? ''" placeholder="在这里填空" size="18" maxlength="2000" spellcheck="false" autocomplete="off" autocapitalize="off"
          @input="edit(blank.id, $event)" @compositionend="edit(blank.id, $event)">
      </label>
    </p>
  </template>
  <ul v-if="checks">
    <li v-for="blank in blanks" :key="blank.id">{{ blank.label }}：{{ checks[blank.id] ? '正确' : '未得分' }}</li>
  </ul>
  <ProgramTrial :code="assemble(question.code, filled)" :samples="question.samples" :ignore-input-prompts="question.ignoreInputPrompts" :unfilled="unfilled" :readonly="!editable" lite />
</template>
