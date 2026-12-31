<script setup lang="ts">
import { MCard } from '@m3ui-vue/m3ui-vue'
import { computed, ref } from 'vue'
import type { AnswerCell, Outcome, OutcomeState } from '../../app/format'
import { useUiEngine } from '../engines'
import MaterialCard from '../engines/md3e/AnswerCard.vue'
import MiuixList from '../engines/miuix/AnswerList.vue'
import AppDialog from './AppDialog.vue'
import AppVerdict from './AppVerdict.vue'

const props = defineProps<{
  label: string
  score?: string
  maximum: string
  results: { number: number; result: Outcome }[]
}>()
const emit = defineEmits<{ select: [index: number] }>()
const cells = computed(() => props.results.map(({ number, result }, index): AnswerCell => ({ index, number, state: result.state, label: `第 ${number} 题，${result.text}` })))
const order: OutcomeState[] = ['correct', 'partial', 'wrong', 'blank', 'pending', 'submitted']
const tally = computed(() => {
  const counts = new Map<string, Outcome & { count: number }>()
  for (const { result } of props.results) counts.set(result.text, { ...result, count: (counts.get(result.text)?.count ?? 0) + 1 })
  return [...counts.values()].sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state))
    .map(({ state, text, count }) => ({ state, text: `${text} ${count}` }))
})

const engine = useUiEngine()
const open = ref(false)
let selected: number | undefined

function showQuestion() {
  if (selected !== undefined) emit('select', selected)
  selected = undefined
}
</script>

<template>
  <section :aria-label="label" class="score-card">
    <MCard v-if="engine.applied === 'md3e'" class="md-score" variant="filled" shape="extra-large" container-color="surface-container-low">
      <div class="score-main">
        <h2>{{ label }}</h2>
        <p v-if="score !== undefined" class="score-figure"><strong>{{ score }}</strong> / {{ maximum }}</p>
        <slot />
      </div>
      <div v-if="cells.length" class="score-answers">
        <ul class="score-tally" aria-label="各题结果">
          <li v-for="item in tally" :key="item.text"><AppVerdict :result="item" /></li>
        </ul>
        <MaterialCard :cells="cells" label="按题号查看" @select="emit('select', $event)" />
      </div>
    </MCard>
    <template v-else-if="engine.miuix">
      <component :is="engine.miuix.MiuixCard" class="mx-score">
        <div class="score-main">
          <h2>{{ label }}</h2>
          <p v-if="score !== undefined" class="score-figure"><strong>{{ score }}</strong> / {{ maximum }}</p>
          <slot />
          <ul v-if="cells.length" class="score-tally" aria-label="各题结果">
            <li v-for="item in tally" :key="item.text"><AppVerdict :result="item" /></li>
          </ul>
        </div>
        <component :is="engine.miuix.MiuixArrowPreference" v-if="cells.length" class="mx-results"
          title="按题号查看" aria-haspopup="dialog" :hold-down="open" @click="open = true">
          <template #end>共 {{ cells.length }} 题</template>
        </component>
      </component>
      <AppDialog :open="open" title="按题号查看" presentation="sheet" @close="open = false" @closed="showQuestion">
        <MiuixList :cells="cells" label="各题结果" @select="selected = $event; open = false" />
      </AppDialog>
    </template>
  </section>
</template>

<style scoped>
.score-main { color: var(--app-muted); font-size: .92rem; overflow-wrap: anywhere; }
.score-main h2 { font-size: .95rem; font-weight: 570; }
.score-figure { font-size: 1.25rem; font-variant-numeric: tabular-nums; }
.score-figure strong { color: var(--app-on-surface); font-size: clamp(2.5rem, 6vw, 3.25rem); font-weight: 740; line-height: 1.15; letter-spacing: -.03em; }
.score-tally { display: flex; flex-wrap: wrap; gap: .4rem; margin: 0; padding: 0; list-style: none; }
.md-score { display: grid; grid-template-columns: minmax(170px, auto) minmax(0, 1fr); gap: 1rem clamp(1.25rem, 4vw, 3rem); padding: 1.2rem; align-items: center; }
.md-score .score-main { max-width: 24rem; }
.score-answers { display: grid; gap: .8rem; min-width: 0; padding-inline-start: 1.5rem; border-inline-start: 1px solid var(--app-border); }
.mx-score .score-main { text-align: center; padding: 1.2rem; }
.mx-score .score-figure strong { font-size: 3.15rem; font-weight: 490; line-height: 1.4; }
.mx-score .score-tally { justify-content: center; margin-top: .7rem; }
.mx-results { border-top: 1px solid var(--app-border); }
@media (max-width: 680px) {
  .md-score { grid-template-columns: minmax(0, 1fr); }
  .score-answers { padding: .9rem 0 0; border-inline-start: 0; border-top: 1px solid var(--app-border); }
}
</style>
