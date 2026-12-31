<script setup lang="ts">
import { Check, Clock3, Contrast, Lock, Minus, RotateCcw, X } from '@lucide/vue'
import { onMounted, onUnmounted, ref, watch, type Component } from 'vue'
import type { AnswerCell } from '../../../app/format'
import type { AnswerList } from '../../answering'

/** The answer card: one cell per question with what is filled in, or how it was marked. */
const props = defineProps<AnswerList>()
const emit = defineEmits<{ select: [index: number] }>()
const grid = ref<HTMLElement>()
let resize: ResizeObserver | undefined

// Keep the current row in view when the card opens, reflows or advances.
// Scrolling the grid alone leaves the question, editor and keyboard focus in place.
function revealCurrent() {
  const panel = grid.value
  if (!panel?.clientHeight || panel.scrollHeight <= panel.clientHeight) return
  const cell = panel.querySelector<HTMLElement>('[aria-current]')
  if (!cell) return
  const start = cell.offsetTop - panel.scrollTop
  if (start < 2 || start + cell.offsetHeight > panel.clientHeight - 2) {
    panel.scrollTop = cell.offsetTop - (panel.clientHeight - cell.offsetHeight) / 2
  }
}

watch(() => props.current, revealCurrent, { flush: 'post' })
onMounted(() => {
  if (props.current === undefined || !grid.value) return
  resize = new ResizeObserver(revealCurrent)
  resize.observe(grid.value)
})
onUnmounted(() => resize?.disconnect())

const icons: Partial<Record<AnswerCell['state'], Component>> = {
  correct: Check, partial: Contrast, wrong: X, blank: Minus, pending: Clock3, submitted: Lock, retry: RotateCcw,
}
</script>

<template>
  <nav ref="grid" class="answer-card" :aria-label="label">
    <button v-for="cell in cells" :key="cell.index" type="button" class="answer-cell" :data-state="cell.state"
      :aria-current="cell.index === current ? 'step' : undefined" :disabled="disabled"
      @click="emit('select', cell.index)">
      <!-- Read the number and state as one phrase. The two visual lines
           are shorthand and can include an icon or a fractional count. -->
      <span class="sr-only">{{ cell.label }}</span>
      <span class="cell-number" aria-hidden="true">{{ cell.number ?? cell.index + 1 }}</span>
      <span class="cell-mark" aria-hidden="true">
        <component :is="icons[cell.state]" v-if="icons[cell.state]" :size="15" :stroke-width="2.8" aria-hidden="true" />
        <template v-else>{{ cell.mark }}</template>
      </span>
    </button>
  </nav>
</template>

<style scoped>
.answer-card { position: relative; display: grid; grid-template-columns: repeat(auto-fill, minmax(46px, 1fr)); gap: 6px; }
.answer-cell {
  display: grid; grid-template-rows: auto 1.15rem; justify-items: center; align-content: center; min-width: 0; min-height: 50px; padding: 3px;
  border: 1.5px solid var(--app-border); border-radius: calc(var(--app-radius-row) - 2px); background: var(--app-paper); color: var(--app-on-surface);
}
.answer-cell:hover:not(:disabled) { border-color: var(--app-outline); }
.answer-cell:disabled { cursor: default; opacity: .6; }
.cell-number { font-size: .84rem; font-weight: 640; line-height: 1.35; font-variant-numeric: tabular-nums; }
.cell-mark { display: grid; place-items: center; max-width: 100%; overflow: hidden; font-size: .74rem; font-weight: 700; line-height: 1.15rem; white-space: nowrap; }
/* A dash holds the place of an answer that is still missing. */
.answer-cell[data-state="empty"] .cell-mark::before { content: ''; width: 14px; height: 2px; border-radius: 2px; background: var(--app-outline); opacity: .55; }
.answer-cell:is([data-state="started"], [data-state="retry"]) { border-style: dashed; border-color: var(--app-primary); }
.answer-cell:is([data-state="started"], [data-state="retry"]) .cell-mark { color: var(--app-primary); }
.answer-cell[data-state="answered"] { border-color: transparent; background: var(--app-primary-container); color: var(--app-on-primary-container); }
.answer-cell:is([data-state="submitted"], [data-state="pending"]) { border-color: transparent; background: var(--app-surface-container); color: var(--app-muted); }
.answer-cell[data-state="correct"] { border-color: transparent; background: var(--app-mint); color: var(--app-on-mint); }
.answer-cell[data-state="partial"] { border-color: transparent; background: var(--app-gold); color: var(--app-on-gold); }
.answer-cell:is([data-state="wrong"], [data-state="blank"]) { border-color: transparent; background: var(--app-error-container); color: var(--app-on-error-container); }
/* The open question keeps its own state and gains a ring, so both can be read at once. */
.answer-cell[aria-current] { border-style: solid; border-color: var(--app-primary); box-shadow: 0 0 0 1px var(--app-primary); }
</style>
