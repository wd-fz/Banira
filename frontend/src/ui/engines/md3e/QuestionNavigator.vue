<script setup lang="ts">
import { MCard } from '@m3ui-vue/m3ui-vue'
import { ChevronDown, CircleAlert, CircleCheck } from '@lucide/vue'
import { ref, watch } from 'vue'
import type { PaperNavigation, PaperEvents } from '../../answering'
import AppProgress from '../../components/AppProgress.vue'
import AppButton from '../../components/AppButton.vue'
import AnswerCard from './AnswerCard.vue'

const props = defineProps<PaperNavigation>()
const emit = defineEmits<PaperEvents>()
const expanded = ref(false)
watch(() => props.current, () => { expanded.value = false })
function jump(index: number) {
  expanded.value = false
  emit('select', index)
}
</script>

<template>
  <aside class="md-answer-panel" aria-label="答题卡">
    <MCard variant="filled" shape="large" class="md-panel" container-color="surface-container">
      <div class="panel-summary"><h2>答题卡</h2><span>已答 {{ answered }} / {{ cells.length }}</span></div>
      <button v-if="navigable" type="button" class="panel-toggle" :aria-expanded="expanded" @click="expanded = !expanded">
        <strong>已答 {{ answered }}/{{ cells.length }}</strong>
        <span><span class="toggle-action">{{ expanded ? '收起' : '展开' }}</span>答题卡<ChevronDown :size="15" aria-hidden="true" /></span>
      </button>
      <AppProgress :value="answered" :max="cells.length" :label="progressLabel" />
      <AnswerCard v-if="navigable" :cells="cells" :current="current" label="题号导航" :disabled="pending" @select="jump" />
      <p v-if="draft" class="draft-state" role="status" :data-failed="draft.failed || undefined">
        <CircleCheck v-if="draft.saved" :size="16" aria-hidden="true" />
        <CircleAlert v-else-if="draft.failed" :size="16" aria-hidden="true" />
        {{ draft.label }}
      </p>
      <div v-if="submit || save" class="panel-actions">
        <AppButton v-if="save" variant="outlined" :disabled="save.disabled" :loading="save.loading" @click="emit('save')">{{ save.label }}</AppButton>
        <AppButton v-if="submit" :disabled="submit.disabled" @click="emit('submit')">{{ submit.label }}</AppButton>
      </div>
    </MCard>
  </aside>
</template>

<style scoped>
.md-answer-panel { position: sticky; top: 72px; min-width: 0; }
.md-panel { display: grid; grid-template-columns: minmax(0, 1fr); gap: .85rem; padding: 1rem; }
.panel-summary { display: flex; align-items: baseline; justify-content: space-between; gap: .5rem; }
.panel-summary h2 { font-size: 1.1rem; font-weight: 700; }
.panel-summary > span { color: var(--app-muted); font-size: .92rem; font-variant-numeric: tabular-nums; }
.panel-toggle { display: none; }
.draft-state { display: flex; align-items: center; gap: .35rem; color: var(--app-muted); font-size: .86rem; }
.draft-state svg { flex: none; color: var(--app-on-mint); }
.draft-state[data-failed], .draft-state[data-failed] svg { color: var(--app-error); }
.panel-actions { display: flex; gap: .5rem; }
.panel-actions .app-button { flex: 1; min-width: 0; padding-inline: .6rem; white-space: nowrap; }
.answer-card { padding: 2px; max-height: max(9rem, calc(100dvh - 20rem)); overflow-y: auto; }
@media (max-width: 910px) {
  .md-answer-panel { z-index: 3; grid-row: 1; top: 60px; }
  .md-panel { grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: .35rem .6rem; padding: .5rem .75rem .6rem; max-height: 60dvh; overflow: auto; }
  .panel-summary:has(+ .panel-toggle) { display: none; }
  .panel-toggle { display: flex; flex-wrap: wrap; align-items: baseline; align-content: center; gap: 0 .5rem; min-height: 44px; color: inherit; text-align: start; }
  .panel-toggle > span { color: var(--app-primary); font-size: .84rem; white-space: nowrap; }
  .panel-toggle svg { display: inline-block; vertical-align: -.2em; }
  .panel-toggle[aria-expanded="true"] svg { transform: rotate(180deg); }
  :is(.panel-summary, .panel-toggle, .panel-actions) { grid-row: 1; }
  .panel-actions { grid-column: 2; gap: .35rem; }
  .md-panel > :is(.answer-card, .draft-state, [role="progressbar"]) { grid-column: 1 / -1; }
  .panel-toggle[aria-expanded="false"] ~ .answer-card { display: none; }
  .draft-state { font-size: .8rem; line-height: 1.3; }
}
@media (max-width: 720px) {
  .md-answer-panel { top: 6px; }
}
@media (max-width: 390px) {
  .md-panel { padding-inline: .55rem; gap: .3rem .35rem; }
  .panel-toggle { font-size: .82rem; flex-direction: column; justify-content: center; }
  .panel-toggle > span { font-size: .78rem; }
  .toggle-action { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .panel-actions .app-button { font-size: .8rem; padding-inline: .4rem; }
  .panel-actions :deep(.ui-button-spinner) { display: none; }
}
</style>
