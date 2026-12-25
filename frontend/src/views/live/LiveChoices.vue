<script lang="ts">
import { defineAsyncComponent } from 'vue'

const AppVerdict = defineAsyncComponent(() => import('../../ui/components/AppVerdict.vue'))
const RichContent = defineAsyncComponent(() => import('../../ui/components/RichContent.vue'))
</script>

<script setup lang="ts">
import { computed } from 'vue'
import { optionLabel } from '../../app/format'
import type { ChoiceCount } from '../../app/live'
import type { Answer, ContentFormat, Question } from '../../app/models'

/** The options of a round. Once it is revealed, each row also carries how many people chose it. */
const props = defineProps<{
  question: Question
  lite?: boolean
  distribution?: ChoiceCount[] | null
  responses?: number
  solution?: Answer
  /** What the reader chose. */
  mine?: Answer
}>()
interface Row { id: string; text: string; letter?: string; format?: ContentFormat; correct?: boolean; mine?: boolean; count?: number }
const has = (value: Answer | undefined, id: string | boolean) => Array.isArray(value) ? value.includes(String(id)) : value === id
const choices = computed((): Row[] => {
  const { question: q, distribution, solution, mine } = props
  if ('options' in q) {
    return q.options.map((option, index) => ({
      id: option.id, letter: optionLabel(index), text: option.text, format: option.textFormat ?? q.contentFormat,
      correct: has(solution, option.id), mine: has(mine, option.id), count: distribution?.find(item => item.id === option.id)?.count,
    }))
  }
  if (q.type === 'true_false') {
    return [true, false].map((value, index) => ({
      id: String(value), letter: '', text: value ? '正确' : '错误', correct: solution === value, mine: mine === value,
      count: distribution?.[index]?.count,
    }))
  }
  return (distribution ?? []).map(({ id, label, count }) => ({ id, text: label, count }))
})
const tone = (row: Row) => row.correct ? 'correct' : !row.mine ? undefined : props.solution == null ? 'mine' : 'wrong'
</script>

<template>
  <ul v-if="choices.length" class="choice-list live-choices" :data-many="choices.length > 4 || undefined" :aria-label="distribution ? '选项分布' : '本题选项'">
    <li v-for="item in choices" :key="item.id" class="choice" :data-tone="tone(item)">
      <template v-if="lite">
        <strong v-if="item.letter">{{ item.letter }}.</strong>
        <span>{{ item.text }}</span>
        <strong v-if="item.correct">✓ 正确选项</strong>
      </template>
      <template v-else>
        <b v-if="item.letter != null" class="answer-bubble" :data-multiple="question.type === 'multiple_choice' || undefined"
          :data-filled="item.mine || undefined">{{ item.letter }}</b><span v-if="item.letter" class="sr-only">.</span>
        <RichContent class="choice-text" :value="item.text" :format="item.format" inline no-links />
        <span v-if="item.mine || item.correct" class="choice-notes">
          <span v-if="item.mine" class="verdict picked">我选的</span>
          <AppVerdict v-if="item.correct" :result="{ state: 'correct', text: '正确选项' }" />
        </span>
      </template>
      <span v-if="item.count != null" class="live-bar">
        <progress :value="item.count" :max="responses || 1" :aria-label="(item.letter ? item.letter + '.' : item.text) + ' 的作答人数'" />
        <strong>{{ item.count }} 人</strong>
      </span>
    </li>
  </ul>
  <p v-if="distribution === null" class="muted">作答人数不足 5 人，暂不显示分布。</p>
  <p v-else-if="distribution?.length && question.type === 'multiple_choice'" class="muted">多选题按每个选项分别统计人数。</p>
</template>
