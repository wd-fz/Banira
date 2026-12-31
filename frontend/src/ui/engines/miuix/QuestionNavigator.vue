<script setup lang="ts">
import { ChevronDown } from '@lucide/vue'
import { ref } from 'vue'
import type { PaperNavigation, PaperEvents } from '../../answering'
import AppDialog from '../../components/AppDialog.vue'
import AppProgress from '../../components/AppProgress.vue'
import AppButton from '../../components/AppButton.vue'
import AnswerList from './AnswerList.vue'

defineProps<PaperNavigation>()
const emit = defineEmits<PaperEvents>()
const open = ref(false)
let selected: number | undefined
function choose(index: number) {
  selected = index
  open.value = false
}
function afterClose() {
  // Wait for the modal to restore focus before moving it to the new question.
  if (selected !== undefined) emit('select', selected)
  selected = undefined
}
</script>

<template>
  <aside class="mx-progress" aria-label="答题进度">
    <button v-if="navigable" type="button" class="mx-questions" aria-haspopup="dialog" :aria-expanded="open"
      :disabled="pending" @click="open = true">
      <strong>答题卡</strong>
      <span>已答 {{ answered }}/{{ cells.length }}</span>
      <ChevronDown :size="16" aria-hidden="true" />
    </button>
    <strong v-else>已答 {{ answered }}/{{ cells.length }}</strong>
    <div class="mx-actions">
      <AppButton v-if="save" variant="text" :loading="save.loading" :disabled="save.disabled" @click="emit('save')">{{ save.label }}</AppButton>
      <AppButton v-if="submit" :disabled="submit.disabled" @click="emit('submit')">{{ submit.label }}</AppButton>
    </div>
    <AppProgress :value="answered" :max="cells.length" :label="progressLabel" />
    <p v-if="draft" role="status" class="draft-state" :data-failed="draft.failed || undefined">{{ draft.label }}</p>

    <AppDialog :open="open" title="答题卡" presentation="sheet" @close="open = false" @closed="afterClose">
      <AnswerList :cells="cells" :current="current" label="题号导航" :disabled="pending" @select="choose" />
      <AppButton variant="tonal" @click="open = false">继续作答</AppButton>
    </AppDialog>
  </aside>
</template>

<style scoped>
.mx-progress {
  position: sticky; z-index: 3; top: 55px; grid-row: 1; display: grid; grid-template-columns: minmax(0, 1fr) auto;
  align-items: center; gap: .42rem; padding: .4rem .4rem .65rem; background: var(--app-surface);
}
.mx-questions { display: flex; flex-wrap: wrap; align-items: center; gap: 0 .45rem; width: fit-content; text-align: start; min-height: 44px; }
.mx-questions span { color: var(--app-muted); font-size: .9rem; font-variant-numeric: tabular-nums; }
.mx-actions { display: flex; gap: .35rem; }
.mx-progress .mx-actions .app-button[data-size] { min-width: 0; white-space: nowrap; padding: .5rem .9rem; }
.mx-progress [role="progressbar"], .draft-state { grid-column: 1 / -1; }
.draft-state { font-size: .85rem; color: var(--app-muted); }
.draft-state[data-failed] { color: var(--app-error); }
@media (max-width: 820px) {
  .mx-progress { top: 0; }
  .mx-progress .mx-actions .app-button[data-size] { font-size: .89rem; padding-inline: .7rem; }
  .draft-state { font-size: .8rem; line-height: 1.25; }
}
@media (max-width: 460px) {
  .mx-questions { display: grid; grid-template-columns: auto auto; column-gap: .3rem; }
  .mx-questions span { grid-area: 2 / 1 / 3 / -1; font-size: .8rem; }
}
@media (max-width: 390px) {
  .mx-progress { padding-inline: 0; gap: .3rem; }
  .mx-questions { font-size: .85rem; white-space: nowrap; }
  .mx-questions span { font-size: .75rem; white-space: normal; }
  .mx-progress .mx-actions .app-button[data-size] { padding-inline: .42rem; font-size: .82rem; }
  .mx-actions :deep(.ui-button-spinner) { display: none; }
}
</style>
