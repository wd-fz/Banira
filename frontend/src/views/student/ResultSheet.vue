<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { formatScore, outcome } from '../../app/format'
import type { AnswerCell, Outcome, OutcomeState } from '../../app/format'
import type { AnswerReview } from '../../app/models'
import AppEmpty from '../../ui/components/AppEmpty.vue'
import AppSegmented from '../../ui/components/AppSegmented.vue'
import AppVerdict from '../../ui/components/AppVerdict.vue'
import RichContent from '../../ui/components/RichContent.vue'
import AnswerCard from './AnswerCard.vue'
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
const cells = computed(() => entries.value.map(({ index, number, result }): AnswerCell => ({ index, number, state: result.state, label: `第 ${number} 题，${result.text}` })))
const order: OutcomeState[] = ['correct', 'partial', 'wrong', 'blank', 'pending', 'submitted']
const tally = computed(() => {
  const counts = new Map<string, Outcome & { count: number }>()
  for (const { result } of entries.value) counts.set(result.text, { ...result, count: (counts.get(result.text)?.count ?? 0) + 1 })
  return [...counts.values()].sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state))
    .map(({ state, text, count }) => ({ state, text: `${text} ${count}` }))
})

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
  <section class="surface-card score-card" :aria-label="label">
    <div class="score-main">
      <h2>{{ label }}</h2>
      <p v-if="!withheld" class="score-figure"><strong>{{ judging ? '—' : formatScore(scoreUnits) }}</strong> / {{ formatScore(maxUnits) }}</p>
      <slot />
    </div>
    <div v-if="entries.length" class="score-answers">
      <ul class="score-tally" aria-label="各题结果">
        <li v-for="item in tally" :key="item.text"><AppVerdict :result="item" /></li>
      </ul>
      <AnswerCard :cells="cells" label="按题号查看" @select="open" />
    </div>
  </section>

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
.score-card { display: grid; grid-template-columns: minmax(170px, auto) minmax(0, 1fr); gap: 1rem clamp(1.25rem, 4vw, 3rem); align-items: center; }
.score-card h2 { color: var(--app-muted); font-size: .92rem; font-weight: 600; }
.score-main { max-width: 24rem; color: var(--app-muted); font-size: .92rem; }
.score-figure { font-size: 1.25rem; font-variant-numeric: tabular-nums; }
.score-figure strong { color: var(--app-on-surface); font-size: clamp(2.5rem, 6vw, 3.25rem); font-weight: 740; line-height: 1.15; letter-spacing: -.03em; }
.score-answers { display: grid; grid-template-columns: minmax(0, 1fr); gap: .8rem; padding-inline-start: clamp(1.25rem, 4vw, 3rem); border-inline-start: 1px solid var(--app-border); }
.score-tally { display: flex; flex-wrap: wrap; gap: .4rem; margin: 0; padding: 0; list-style: none; }
.result-question { scroll-margin-top: 72px; }
@media (max-width: 640px) {
  .score-card { grid-template-columns: minmax(0, 1fr); }
  .score-answers { padding: .9rem 0 0; border-inline-start: 0; border-top: 1px solid var(--app-border); }
}
</style>
