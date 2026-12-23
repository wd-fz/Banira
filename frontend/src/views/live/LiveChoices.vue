<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { optionLabel } from '../../app/format'
import type { ChoiceCount } from '../../app/live'
import type { Answer, Question } from '../../app/models'

const props = defineProps<{
  question: Question
  lite?: boolean
  distribution?: ChoiceCount[] | null
  responses?: number
  solution?: Answer
}>()
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
const choices = computed(() => {
  const q = props.question
  const answer = props.solution
  if ('options' in q) {
    const selected = Array.isArray(answer) ? answer : [answer]
    return q.options.map((option, index) => ({
      id: option.id, prefix: optionLabel(index) + '.', text: option.text, format: option.textFormat ?? q.contentFormat,
      correct: selected.includes(option.id), count: props.distribution?.find(item => item.id === option.id)?.count,
    }))
  }
  if (q.type === 'true_false') {
    return [true, false].map((value, index) => ({
      id: String(value), prefix: '', text: value ? '正确' : '错误', format: undefined, correct: answer === value,
      count: props.distribution?.[index]?.count,
    }))
  }
  return (props.distribution ?? []).map(item => ({
    id: item.id, prefix: '', text: item.label, format: undefined, correct: false, count: item.count,
  }))
})
</script>

<template>
  <ul v-if="choices.length" class="live-choices" :aria-label="distribution ? '选项分布' : '本题选项'">
    <li v-for="item in choices" :key="item.id" :data-correct="item.correct || undefined">
      <strong v-if="item.prefix">{{ item.prefix }}</strong>
      <span v-if="lite">{{ item.text }}</span>
      <RichContent v-else :value="item.text" :format="item.format" no-links />
      <strong v-if="item.correct" class="live-correct">✓ 正确选项</strong>
      <template v-if="item.count != null">
        <progress :value="item.count" :max="responses || 1" :aria-label="(item.prefix || item.text) + ' 的作答人数'" />
        <strong class="live-count">{{ item.count }} 人</strong>
      </template>
    </li>
  </ul>
  <p v-if="distribution === null">作答人数不足 5 人，暂不显示分布。</p>
  <p v-else-if="distribution?.length && question.type === 'multiple_choice'">多选题按每个选项分别统计人数。</p>
</template>
