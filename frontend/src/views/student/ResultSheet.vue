<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { formatScore, outcome } from '../../app/format'
import type { AnswerReview } from '../../app/models'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppSegmented from '../../ui/components/AppSegmented.vue'
import RichContent from '../../ui/components/RichContent.vue'
import ScoreSummary from '../../ui/components/ScoreSummary.vue'
import QuestionReview from './QuestionReview.vue'

/** A marked paper: the score, the answer card with each question's result, and every question with its answer. */
const props = defineProps<{
  answers: AnswerReview[]
  /** Question numbers, when some of the paper is left out. */
  numbers?: number[]
  title: string
  label: string
  scoreUnits: number | null
  maxUnits: number
  judging?: boolean
  /** The score is still to be published, so the slot says when instead. */
  withheld?: boolean
}>()

const entries = computed(() => props.answers.map((entry, index) => ({
  entry, index, number: props.numbers?.[index] ?? index + 1, result: outcome(entry, props.judging),
})))
// What is worth reading again is mostly in the questions that lost points.
const lost = computed(() => entries.value.filter(({ result }) => ['partial', 'wrong', 'blank'].includes(result.state)))
const view = ref<'all' | 'lost'>('all')
const views = computed(() => [{ value: 'all', label: `全部 ${entries.value.length} 题` }, { value: 'lost', label: `失分 ${lost.value.length} 题` }] as const)
const shown = computed(() => view.value === 'lost' && lost.value.length ? lost.value : entries.value)
const list = ref<HTMLElement>()

async function open(index: number) {
  if (!shown.value.some(item => item.index === index)) view.value = 'all'
  await nextTick()
  const article = list.value?.querySelector<HTMLElement>(`[data-question="${index}"]`)
  article?.focus({ preventScroll: true })
  article?.scrollIntoView({ block: 'start' })
}
</script>

<template>
  <ScoreSummary :label="label" :score="withheld ? undefined : judging ? '—' : formatScore(scoreUnits)"
    :maximum="formatScore(maxUnits)" :results="entries" @select="open">
    <slot />
  </ScoreSummary>

  <section class="section-stack">
    <div class="section-heading">
      <h2>{{ title }}</h2>
      <AppSegmented v-if="lost.length && lost.length < entries.length" v-model="view" :options="views" label="显示哪些题目" />
    </div>
    <div v-if="!answers.length" class="surface-card"><AppEmpty title="暂无可查看的答题内容" /></div>
    <div ref="list" class="section-stack">
      <article v-for="{ entry, index, number } in shown" :key="index" class="surface-card result-question"
        :data-question="index" tabindex="-1" :aria-label="`第 ${number} 题`">
        <QuestionReview :entry="entry" :number="number" :judging="judging">
          <RichContent v-if="entry.question.contentFormat === 'markdown'" class="question-text" :value="entry.question.content" format="markdown" />
          <h3 v-else class="question-text">{{ entry.question.content }}</h3>
        </QuestionReview>
      </article>
    </div>
  </section>
</template>

<style scoped>
.result-question { scroll-margin-top: 72px; }
</style>
